import asyncio
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Batch, BatchFile, LiteratureMetadata
from app.services import minio_service, queue_service
from app.services.hash_service import compute_sha256
from app.config import get_config

router = APIRouter(prefix="/api/batches", tags=["batches"])


@router.get("")
async def list_batches(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Batch).order_by(Batch.created_at.desc()).limit(100)
    )
    batches = result.scalars().all()
    return [_batch_dict(b) for b in batches]


@router.get("/{batch_id}")
async def get_batch(batch_id: int, db: AsyncSession = Depends(get_db)):
    batch = (await db.execute(
        select(Batch).where(Batch.id == batch_id)
    )).scalar_one_or_none()
    if not batch:
        raise HTTPException(404, "Batch not found")
    return _batch_dict(batch)


@router.get("/{batch_id}/files")
async def get_batch_files(batch_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(BatchFile).where(BatchFile.batch_id == batch_id)
        .order_by(BatchFile.created_at.desc())
    )
    files = result.scalars().all()
    return [_file_dict(f) for f in files]


@router.post("/upload")
async def upload_files(
    files: list[UploadFile] = File(...),
    tag: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_config()
    batch_dir = Path(cfg["storage"]["batches_dir"])

    batch = Batch(
        name=f"upload_{len(files)}files",
        source_type="upload",
        priority=3,
        total_files=len(files),
        tag=tag or None,
        created_by=cfg["app"]["default_user"],
    )
    db.add(batch)
    await db.flush()

    tmp_dir = batch_dir / str(batch.id) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    for uploaded in files:
        filename = uploaded.filename or f"{uuid.uuid4()}.pdf"
        local_path = tmp_dir / filename
        content = await uploaded.read()
        local_path.write_bytes(content)

        file_hash = await asyncio.to_thread(compute_sha256, local_path)
        existing = (await db.execute(
            select(LiteratureMetadata).where(
                LiteratureMetadata.original_file_hash == file_hash
            )
        )).scalar_one_or_none()

        if existing:
            db.add(BatchFile(
                batch_id=batch.id, file_id=existing.id,
                filename=filename, status="skipped",
                error_message="duplicate",
            ))
            batch.skipped_files = (batch.skipped_files or 0) + 1
            local_path.unlink(missing_ok=True)
        else:
            db.add(BatchFile(
                batch_id=batch.id, filename=filename, status="pending",
            ))

    await db.commit()

    pending = (await db.execute(
        select(func.count()).select_from(BatchFile).where(
            BatchFile.batch_id == batch.id,
            BatchFile.status == "pending",
        )
    )).scalar()

    if pending > 0:
        await queue_service.publish(
            {"batch_id": batch.id},
            priority=3,
        )

    return {"batch_id": batch.id, "total": len(files), "pending": pending}


@router.post("/path-input")
async def path_input(
    path: str = Form(...),
    tag: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    cfg = get_config()
    source = Path(path)
    if not source.exists():
        raise HTTPException(400, "Path does not exist")

    pdf_files = list(source.glob("**/*.pdf")) if source.is_dir() else [source]
    if not pdf_files:
        raise HTTPException(400, "No PDF files found")

    batch = Batch(
        name=f"path_{source.name}",
        source_type="path_input",
        priority=2,
        total_files=len(pdf_files),
        source_path=str(source),
        tag=tag or None,
        created_by=cfg["app"]["default_user"],
    )
    db.add(batch)
    await db.flush()

    batch_dir = Path(cfg["storage"]["batches_dir"]) / str(batch.id) / "tmp"
    batch_dir.mkdir(parents=True, exist_ok=True)

    for pdf in pdf_files:
        dest = batch_dir / pdf.name
        shutil.copy2(pdf, dest)

        file_hash = await asyncio.to_thread(compute_sha256, dest)
        existing = (await db.execute(
            select(LiteratureMetadata).where(
                LiteratureMetadata.original_file_hash == file_hash
            )
        )).scalar_one_or_none()

        if existing:
            db.add(BatchFile(
                batch_id=batch.id, file_id=existing.id,
                filename=pdf.name, status="skipped",
                error_message="duplicate",
            ))
            batch.skipped_files = (batch.skipped_files or 0) + 1
            dest.unlink(missing_ok=True)
        else:
            db.add(BatchFile(
                batch_id=batch.id, filename=pdf.name, status="pending",
            ))

    await db.commit()

    pending = (await db.execute(
        select(func.count()).select_from(BatchFile).where(
            BatchFile.batch_id == batch.id,
            BatchFile.status == "pending",
        )
    )).scalar()

    if pending > 0:
        await queue_service.publish({"batch_id": batch.id}, priority=2)

    return {"batch_id": batch.id, "total": len(pdf_files), "pending": pending}


def _batch_dict(b: Batch) -> dict:
    return {
        "id": b.id,
        "name": b.name,
        "tag": b.tag,
        "status": b.status,
        "priority": b.priority,
        "source_type": b.source_type,
        "total_files": b.total_files,
        "processed_files": b.processed_files or 0,
        "skipped_files": b.skipped_files or 0,
        "failed_files": b.failed_files or 0,
        "created_at": b.created_at.isoformat() if b.created_at else None,
    }


def _file_dict(f: BatchFile) -> dict:
    return {
        "id": f.id,
        "filename": f.filename,
        "status": f.status,
        "file_id": f.file_id,
        "error_message": f.error_message,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }
