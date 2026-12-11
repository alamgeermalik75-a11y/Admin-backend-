from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from typing import Any, Dict, List
from app.core.dependencies import get_current_admin
from app.services.firebase_alphabet_service import firebase_alphabet_service

router = APIRouter(prefix="/alphabets", tags=["Admin Exercise Content (Firebase + Supabase)"])


class WordsPayload(BaseModel):
    initial: List[str] = []
    middle: List[str] = []
    final: List[str] = []


class FillBlankPayload(BaseModel):
    question: str
    options: List[str]
    answer: str


class AlphabetContentUpdateRequest(BaseModel):
    alphabet: str
    words: WordsPayload = WordsPayload()
    sentences: List[str] = []
    fillBlanks: List[FillBlankPayload] = []
    poem: str = ""
    story: str = ""


@router.get("", summary="List All Alphabet Exercise Documents (Firebase + Supabase Sync Status)")
def list_alphabets(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    items = firebase_alphabet_service.list_all()
    return {"items": items, "total": len(items)}


@router.get("/{doc_id}", summary="Get Alphabet Exercise Document")
def get_alphabet(doc_id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return firebase_alphabet_service.get_one(doc_id)


@router.put("/{doc_id}", summary="Save Alphabet Exercise Document (Dual-DB: Firebase + Supabase)")
def save_alphabet(
    doc_id: str,
    body: AlphabetContentUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin),
):
    ip = request.client.host if request.client else None
    return firebase_alphabet_service.save_document(
        doc_id=doc_id,
        payload=body.model_dump(),
        current_admin=current_admin,
        ip_address=ip,
    )


@router.post("/{doc_id}/sync-retry", summary="Retry Supabase Sync for Alphabet Document")
def retry_sync(
    doc_id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin),
):
    ip = request.client.host if request.client else None
    return firebase_alphabet_service.retry_supabase_sync(doc_id, current_admin, ip_address=ip)
