import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile

from ..auth import current_user
from ..config import get_settings
from ..db import BUCKET, get_db
from ..services.pdf_ingest import ingest_document, upload_original

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("")
def list_documents(user_id: str = Depends(current_user)):
    return (
        get_db().table("documents")
        .select("id,title,filename,size_bytes,page_count,pages_processed,chunk_count,status,error,created_at")
        .eq("user_id", user_id).order("created_at", desc=True).execute().data
    )


@router.post("", status_code=202)
def upload_document(bg: BackgroundTasks, file: UploadFile = File(...), user_id: str = Depends(current_user)):
    s = get_settings()
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")
    data = file.file.read()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {s.max_upload_mb} MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "File is not a valid PDF")

    doc_id = str(uuid.uuid4())
    title = file.filename.rsplit(".", 1)[0].replace("_", " ")
    path = upload_original(user_id, doc_id, file.filename, data)
    row = get_db().table("documents").insert({
        "id": doc_id, "user_id": user_id, "title": title, "filename": file.filename,
        "storage_path": path, "size_bytes": len(data), "status": "processing",
    }).execute().data[0]
    bg.add_task(ingest_document, doc_id, user_id, title, data)
    return row


def _own_doc(doc_id: str, user_id: str) -> dict:
    rows = get_db().table("documents").select("*").eq("id", doc_id).eq("user_id", user_id).execute().data
    if not rows:
        raise HTTPException(404, "Document not found")
    return rows[0]


@router.get("/{doc_id}/url")
def signed_url(doc_id: str, page: int = 1, user_id: str = Depends(current_user)):
    """Short-lived link to the original PDF, opened at the cited page."""
    doc = _own_doc(doc_id, user_id)
    res = get_db().storage.from_(BUCKET).create_signed_url(doc["storage_path"], 600)
    url = res.get("signedURL") or res.get("signedUrl") or res.get("signed_url")
    return {"url": f"{url}#page={page}"}


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: str, user_id: str = Depends(current_user)):
    doc = _own_doc(doc_id, user_id)
    get_db().storage.from_(BUCKET).remove([doc["storage_path"]])
    get_db().table("documents").delete().eq("id", doc_id).execute()  # chunks cascade
