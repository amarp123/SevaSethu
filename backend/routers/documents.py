"""
SetuAI v2 — Documents Router
File upload + Extraction Agent trigger.
"""

import os
import shutil
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User, UserDocument
from backend.config import settings

router = APIRouter(prefix="/api/documents", tags=["documents"])

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}
MAX_FILE_SIZE_MB = 10


@router.post("/upload")
async def upload_document(
    user_id: int = Form(...),
    doc_type: str = Form("other"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Upload a document image and run the Extraction Agent on it.
    
    Returns the extraction result immediately (includes fields, confidence scores, flags).
    """
    # Validate user
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Validate file type
    suffix = Path(file.filename or "file.jpg").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"File type '{suffix}' not allowed. Use: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    # Save file to disk
    upload_dir = Path(settings.UPLOAD_DIR) / str(user_id)
    upload_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"{doc_type}_{timestamp}{suffix}"
    file_path = upload_dir / filename

    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size: {MAX_FILE_SIZE_MB}MB",
        )

    with open(file_path, "wb") as f:
        f.write(contents)

    # Run Extraction Agent
    from backend.agents import extraction_agent
    extraction_result = extraction_agent.run(str(file_path), user_id=user_id)

    # Store in DB
    doc_record = UserDocument(
        user_id=user_id,
        doc_type=doc_type,
        file_path=str(file_path),
        extraction_result=extraction_result,
        extracted_at=datetime.utcnow(),
    )
    db.add(doc_record)

    # Auto-merge extracted non-null fields into user's profile_json
    current_profile = dict(user.profile_json or {})
    extracted_fields = extraction_result.get("fields", {}) if extraction_result else {}
    for key, val in extracted_fields.items():
        if val is not None:
            current_profile[key] = val
    user.profile_json = current_profile

    db.commit()
    db.refresh(doc_record)

    return {
        "document_id": doc_record.id,
        "doc_type": doc_type,
        "filename": filename,
        "extraction_result": extraction_result,
    }


@router.get("/users/{user_id}/documents")
def list_user_documents(user_id: int, db: Session = Depends(get_db)):
    """List all uploaded documents for a user."""
    docs = (
        db.query(UserDocument)
        .filter(UserDocument.user_id == user_id)
        .order_by(UserDocument.uploaded_at.desc())
        .all()
    )
    res = []
    for d in docs:
        fields = d.extraction_result.get("fields", {}) if d.extraction_result else {}
        fields_found = sum(1 for v in fields.values() if v is not None)
        res.append({
            "id": d.id,
            "doc_type": d.doc_type,
            "file_path": d.file_path,
            "uploaded_at": d.uploaded_at.isoformat(),
            "has_extraction": d.extraction_result is not None,
            "fields_found": fields_found,
            "extraction_result": d.extraction_result,
            "extraction_flags": d.extraction_result.get("flags", []) if d.extraction_result else [],
        })
    return res


@router.get("/{document_id}/file")
def get_document_file(document_id: int, user_id: int, db: Session = Depends(get_db)):
    """Serve the uploaded document file for viewing/previewing."""
    doc = (
        db.query(UserDocument)
        .filter(UserDocument.id == document_id)
        .filter(UserDocument.user_id == user_id)
        .first()
    )
    if not doc or not doc.file_path or not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Document file not found")
    
    return FileResponse(doc.file_path)


@router.get("/users/{user_id}/latest-extraction")
def get_latest_extraction(user_id: int, db: Session = Depends(get_db)):
    """Get the most recent extraction result for a user."""
    doc = (
        db.query(UserDocument)
        .filter(UserDocument.user_id == user_id)
        .filter(UserDocument.extraction_result.isnot(None))
        .order_by(UserDocument.uploaded_at.desc())
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="No documents found for this user")
    return {"extraction_result": doc.extraction_result, "uploaded_at": doc.uploaded_at.isoformat()}


@router.delete("/{document_id}")
def delete_document(document_id: int, user_id: int, db: Session = Depends(get_db)):
    """
    Delete an uploaded document for a user.
    Removes the file from disk and database, and recalculates profile fields.
    """
    doc = (
        db.query(UserDocument)
        .filter(UserDocument.id == document_id)
        .filter(UserDocument.user_id == user_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Try removing file from disk
    if doc.file_path and os.path.exists(doc.file_path):
        try:
            os.remove(doc.file_path)
        except Exception:
            pass

    db.delete(doc)
    db.commit()

    # Re-evaluate user profile from remaining documents
    user = db.query(User).filter(User.id == user_id).first()
    if user:
        remaining_docs = (
            db.query(UserDocument)
            .filter(UserDocument.user_id == user_id)
            .order_by(UserDocument.uploaded_at.asc())
            .all()
        )
        new_profile = {}
        for d in remaining_docs:
            if d.extraction_result and "fields" in d.extraction_result:
                for k, v in d.extraction_result["fields"].items():
                    if v is not None:
                        new_profile[k] = v
        user.profile_json = new_profile
        db.commit()

    return {"success": True, "message": "Document deleted successfully", "document_id": document_id}

