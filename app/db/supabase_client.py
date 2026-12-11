import httpx
from typing import Dict, List, Any, Optional
from app.core.config import settings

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
        
        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(f"{self.base_url}/{table}", headers=self.headers, params=query_params, timeout=10.0)
                if resp.status_code == 200:
                    return resp.json()
                return []
            except Exception:
                return []

    async def get_by_id(self, table: str, id_field: str, id_value: str) -> Optional[Dict[str, Any]]:
        params = {id_field: f"eq.{id_value}", "select": "*"}
        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(f"{self.base_url}/{table}", headers=self.headers, params=params, timeout=10.0)
                if resp.status_code == 200:
                    items = resp.json()
                    return items[0] if items else None
                return None
            except Exception:
                return None

    async def insert(self, table: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        async with httpx.AsyncClient() as client:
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
        async with httpx.AsyncClient() as client:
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
        async with httpx.AsyncClient() as client:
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
        async with httpx.AsyncClient(timeout=20.0) as client:
            while True:
                try:
                    resp = await client.get(
                        f"{self.base_url}/{table}",
                        headers={**self._headers(None), "Range-Unit": "items", "Range": f"{offset}-{offset + self.PAGE_SIZE - 1}"},
                        params={"select": select},
                    )
                except httpx.HTTPError as e:
                    raise SupabaseError(f"Supabase read of '{table}' failed: {e}") from e
                page = self._check(resp, f"read of '{table}'")
                rows.extend(page)
                if len(page) < self.PAGE_SIZE:
                    return rows
                offset += self.PAGE_SIZE

    async def insert_async(self, table: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                resp = await client.post(f"{self.base_url}/{table}", headers=self._headers(), json=data)
            except httpx.HTTPError as e:
                raise SupabaseError(f"Supabase insert into '{table}' failed: {e}") from e
            return self._check(resp, f"insert into '{table}'")

    # ---- sync (used by admin endpoints, which run in FastAPI's thread pool) ----
    def _request(self, method: str, table: str, params: Optional[Dict[str, str]] = None,
                 json: Optional[Dict[str, Any]] = None, action: str = "") -> List[Dict[str, Any]]:
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.request(method, f"{self.base_url}/{table}", headers=self._headers(), params=params, json=json)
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
