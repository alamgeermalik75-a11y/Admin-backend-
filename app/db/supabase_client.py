import asyncio
import contextlib
import logging
import threading
import weakref
import httpx
from typing import Dict, List, Any, Optional
from app.core.config import settings

logger = logging.getLogger("speecheasy.supabase")

# Keep connections to Supabase open between calls: a new HTTPS connection costs a TLS handshake
# (about half a second per call), which made every Supabase read/write noticeably slower.
_KEEPALIVE = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30.0)

# Event loops that live as long as the process (the server loop and the background write loop).
# One AsyncClient is kept per such loop; an AsyncClient can only be used on the loop that created it.
_long_lived_clients: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = weakref.WeakKeyDictionary()
_clients_lock = threading.Lock()


def register_current_loop() -> None:
    """Marks the running event loop as long-lived, so Supabase calls made on it reuse their connections."""
    loop = asyncio.get_running_loop()
    with _clients_lock:
        if loop not in _long_lived_clients:
            _long_lived_clients[loop] = httpx.AsyncClient(limits=_KEEPALIVE)


@contextlib.asynccontextmanager
async def _async_client(timeout: float):
    """The running loop's shared client if it is long-lived; otherwise a short-lived client, as before."""
    with _clients_lock:
        shared = _long_lived_clients.get(asyncio.get_running_loop())
    if shared is not None and not shared.is_closed:
        yield shared
    else:
        async with httpx.AsyncClient(timeout=timeout) as client:
            yield client


class _BackgroundWrites:
    """Runs best-effort Supabase writes on one background thread, in the order they were submitted,
    so an admin request does not wait for a write whose result it does not use."""

    def __init__(self):
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._order: Optional[asyncio.Lock] = None
        self._lock = threading.Lock()

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                ready = threading.Event()

                def _run():
                    asyncio.set_event_loop(loop)
                    loop.call_soon(ready.set)
                    loop.run_forever()

                threading.Thread(target=_run, name="supabase-background-writes", daemon=True).start()
                ready.wait()
                asyncio.run_coroutine_threadsafe(self._setup(), loop).result()
                self._loop = loop
            return self._loop

    async def _setup(self) -> None:
        register_current_loop()
        self._order = asyncio.Lock()  # asyncio.Lock wakes waiters first-in, first-out

    async def _in_order(self, coro):
        async with self._order:
            return await coro

    def submit(self, coro) -> None:
        future = asyncio.run_coroutine_threadsafe(self._in_order(coro), self._ensure_loop())

        def _report(f):
            if not f.cancelled() and f.exception() is not None:
                logger.warning(f"Background Supabase write failed: {f.exception()}")

        future.add_done_callback(_report)


background_writes = _BackgroundWrites()

class SupabaseClient:
    """
    Direct Supabase REST client using the Service Role Key.
    Provides CRUD operations directly on Supabase PostgreSQL tables.
    """
    def __init__(self):
        self.base_url = f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1"
        self.headers = {
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "Content-Type": "application/json",
            "Prefer": "return=representation"
        }

    async def get_all(self, table: str, params: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        query_params = {"select": "*"}
        if params:
            query_params.update(params)
        
        async with _async_client(10.0) as client:
            try:
                resp = await client.get(f"{self.base_url}/{table}", headers=self.headers, params=query_params, timeout=10.0)
                if resp.status_code == 200:
                    return resp.json()
                return []
            except Exception:
                return []

    async def get_by_id(self, table: str, id_field: str, id_value: str) -> Optional[Dict[str, Any]]:
        params = {id_field: f"eq.{id_value}", "select": "*"}
        async with _async_client(10.0) as client:
            try:
                resp = await client.get(f"{self.base_url}/{table}", headers=self.headers, params=params, timeout=10.0)
                if resp.status_code == 200:
                    items = resp.json()
                    return items[0] if items else None
                return None
            except Exception:
                return None

    async def insert(self, table: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        async with _async_client(10.0) as client:
            try:
                resp = await client.post(f"{self.base_url}/{table}", headers=self.headers, json=data, timeout=10.0)
                if resp.status_code in (200, 201):
                    res = resp.json()
                    return res[0] if isinstance(res, list) and res else res
                return None
            except Exception:
                return None

    async def update(self, table: str, id_field: str, id_value: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        params = {id_field: f"eq.{id_value}"}
        async with _async_client(10.0) as client:
            try:
                resp = await client.patch(f"{self.base_url}/{table}", headers=self.headers, params=params, json=updates, timeout=10.0)
                if resp.status_code == 200:
                    res = resp.json()
                    return res[0] if isinstance(res, list) and res else res
                return None
            except Exception:
                return None

    async def delete(self, table: str, id_field: str, id_value: str) -> bool:
        params = {id_field: f"eq.{id_value}"}
        async with _async_client(10.0) as client:
            try:
                resp = await client.delete(f"{self.base_url}/{table}", headers=self.headers, params=params, timeout=10.0)
                return resp.status_code in (200, 204)
            except Exception:
                return False

supabase = SupabaseClient()


class SupabaseError(Exception):
    """Raised when a strict Supabase REST call fails (network error or non-2xx response)."""


class SupabaseStrictClient:
    """
    Strict Supabase REST access used by the live-sync loop and by admin write paths
    that must not silently lose changes. Every failure raises SupabaseError.
    """
    PAGE_SIZE = 1000

    def __init__(self):
        self.base_url = f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1"
        self._client: Optional[httpx.Client] = None
        self._client_lock = threading.Lock()

    def _sync_client(self) -> httpx.Client:
        """One connection pool shared by all admin requests (httpx.Client is safe to use from several threads)."""
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = httpx.Client(timeout=15.0, limits=_KEEPALIVE)
        return self._client

    def _headers(self, prefer: Optional[str] = "return=representation") -> Dict[str, str]:
        headers = {
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    @staticmethod
    def _check(resp: httpx.Response, action: str) -> Any:
        if resp.status_code >= 300:
            raise SupabaseError(f"Supabase {action} failed (HTTP {resp.status_code}): {resp.text[:200]}")
        if not resp.content:
            return []
        return resp.json()

    # ---- async (used by the background live-sync loop) ----
    async def fetch_all(self, table: str, select: str = "*") -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        offset = 0
        async with _async_client(20.0) as client:
            while True:
                try:
                    resp = await client.get(
                        f"{self.base_url}/{table}",
                        headers={**self._headers(None), "Range-Unit": "items", "Range": f"{offset}-{offset + self.PAGE_SIZE - 1}"},
                        params={"select": select},
                        timeout=20.0,
                    )
                except httpx.HTTPError as e:
                    raise SupabaseError(f"Supabase read of '{table}' failed: {e}") from e
                page = self._check(resp, f"read of '{table}'")
                rows.extend(page)
                if len(page) < self.PAGE_SIZE:
                    return rows
                offset += self.PAGE_SIZE

    async def insert_async(self, table: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        async with _async_client(15.0) as client:
            try:
                resp = await client.post(f"{self.base_url}/{table}", headers=self._headers(), json=data, timeout=15.0)
            except httpx.HTTPError as e:
                raise SupabaseError(f"Supabase insert into '{table}' failed: {e}") from e
            return self._check(resp, f"insert into '{table}'")

    # ---- sync (used by admin endpoints, which run in FastAPI's thread pool) ----
    def _request(self, method: str, table: str, params: Optional[Dict[str, str]] = None,
                 json: Optional[Dict[str, Any]] = None, action: str = "") -> List[Dict[str, Any]]:
        try:
            resp = self._sync_client().request(method, f"{self.base_url}/{table}", headers=self._headers(), params=params, json=json)
        except httpx.HTTPError as e:
            raise SupabaseError(f"Supabase {action or method} on '{table}' failed: {e}") from e
        return self._check(resp, f"{action or method} on '{table}'")

    def select(self, table: str, filters: Dict[str, str], select: str = "*") -> List[Dict[str, Any]]:
        return self._request("GET", table, params={"select": select, **filters}, action="read")

    def insert(self, table: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        return self._request("POST", table, json=data, action="insert")

    def update(self, table: str, filters: Dict[str, str], updates: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not filters:
            raise SupabaseError("Refusing to update without a filter.")
        return self._request("PATCH", table, params=filters, json=updates, action="update")

    def delete(self, table: str, filters: Dict[str, str]) -> List[Dict[str, Any]]:
        if not filters:
            raise SupabaseError("Refusing to delete without a filter.")
        return self._request("DELETE", table, params=filters, action="delete")


supabase_strict = SupabaseStrictClient()
