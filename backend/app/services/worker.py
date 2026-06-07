import asyncio
import json
import logging
import uuid
from pathlib import Path

import aio_pika
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_config
from app.database import get_session_factory
from app.models import (
    Batch, BatchFile, LiteratureMetadata, LiteratureDetail,
)
from app.services import minio_service
from app.services.gateway import parse_file
from app.services.hash_service import compute_sha256
from app.services.image_service import process_file_output
from app.services.local_client import LocalClient
from app.services.ws_manager import manager

logger = logging.getLogger(__name__)


async def start_worker():
    cfg = get_config()
    rmq_cfg = cfg["rabbitmq"]
    connection = await aio_pika.connect_robust(rmq_cfg["url"])
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=1)

    queue = await channel.declare_queue(
        rmq_cfg["queue_name"],
        durable=True,
        arguments={"x-max-priority": rmq_cfg.get("max_priority", 3)},
    )

    logger.info("Worker started, consuming from %s", rmq_cfg["queue_name"])

    async with queue.iterator() as iter_:
        async for message in iter_:
            async with message.process():
                try:
                    payload = json.loads(message.body)
                    await _handle_message(payload, cfg)
                except Exception as e:
                    logger.error("Worker message error: %s", e, exc_info=True)


async def _handle_message(payload: dict, cfg: dict):
    batch_id = payload["batch_id"]
    factory = get_session_factory()

    async with factory() as db:
        batch = (await db.execute(
            select(Batch).where(Batch.id == batch_id)
        )).scalar_one_or_none()

        if not batch:
            logger.warning("Batch %d not found", batch_id)
            return

        if batch.status == "pending":
            batch.status = "processing"
            await db.commit()
            await _notify_global(batch)

    batch_dir = Path(cfg["storage"]["batches_dir"]) / str(batch_id)
    batch_dir.mkdir(parents=True, exist_ok=True)

    async with factory() as db:
        batch_files = (await db.execute(
            select(BatchFile).where(
                BatchFile.batch_id == batch_id,
                BatchFile.status == "pending",
            )
        )).scalars().all()

    for bf in batch_files:
        await _process_one_file(bf.id, batch_id, batch_dir, cfg)

    async with factory() as db:
        batch = (await db.execute(
            select(Batch).where(Batch.id == batch_id)
        )).scalar_one()

        pending_count = (await db.execute(
            select(BatchFile).where(
                BatchFile.batch_id == batch_id,
                BatchFile.status == "pending",
            )
        )).scalars().all()

        if not pending_count:
            failed = batch.failed_files or 0
            batch.status = "failed" if failed == batch.total_files else "completed"
            await db.commit()
            await _notify_global(batch)


async def _process_one_file(bf_id: int, batch_id: int, batch_dir: Path, cfg: dict):
    factory = get_session_factory()

    async with factory() as db:
        bf = (await db.execute(
            select(BatchFile).where(BatchFile.id == bf_id)
        )).scalar_one()
        bf.status = "processing"
        filename = bf.filename
        await db.commit()
        await _notify_batch(batch_id, bf)

    source_path = batch_dir / "tmp" / filename if (batch_dir / "tmp" / filename).exists() else None
    if not source_path or not source_path.exists():
        tmp_files = list((batch_dir / "tmp").glob("*"))
        source_path = next((f for f in tmp_files if f.stem in filename or filename in f.name), None)

    if not source_path or not source_path.exists():
        await _fail_file(bf_id, batch_id, "Source file not found")
        return

    try:
        from pypdf import PdfReader
        try:
            reader = PdfReader(source_path)
            page_count = len(reader.pages)
        except Exception:
            page_count = 0

        async with factory() as db:
            result = await parse_file(source_path, page_count, db)
    except Exception as e:
        await _fail_file(bf_id, batch_id, str(e))
        return

    if not result.success:
        await _fail_file(bf_id, batch_id, result.error or "Parse failed")
        return

    try:
        await _post_process(bf_id, batch_id, batch_dir, source_path, result, cfg)
    except Exception as e:
        logger.error("Post-process error for bf=%d: %s", bf_id, e, exc_info=True)
        await _fail_file(bf_id, batch_id, f"Post-process: {e}")


async def _post_process(bf_id, batch_id, batch_dir, source_path, result, cfg):
    factory = get_session_factory()

    file_hash = await asyncio.to_thread(compute_sha256, source_path)
    raw_bucket = minio_service.get_bucket("raw_data")
    zip_bucket = minio_service.get_bucket("parsed_zip")

    raw_object = f"uploads/{uuid.uuid4()}.pdf"
    raw_url = await asyncio.to_thread(
        minio_service.upload_file, raw_bucket, raw_object, source_path
    )

    zip_object = f"{uuid.uuid4()}.zip"
    zip_url = await asyncio.to_thread(
        minio_service.upload_bytes, zip_bucket, zip_object,
        result.zip_bytes, "application/zip"
    )

    extract_dir = batch_dir / "extracted" / str(bf_id)
    extract_dir.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(LocalClient.extract_zip, result.zip_bytes, extract_dir)

    async with factory() as db:
        lit = LiteratureMetadata(
            name=source_path.stem,
            file_bucket=raw_bucket,
            original_file_format="pdf",
            original_file_oss_url=raw_url,
            original_file_hash=file_hash,
            zip_archive_url=zip_url,
            processing_stage="parsed",
        )
        db.add(lit)
        await db.flush()

        img_result = await process_file_output(
            file_id=lit.id, raw_dir=extract_dir, batch_dir=batch_dir, db=db
        )
        lit.text_md_url = img_result["text_md_url"]

        detail = LiteratureDetail(file_id=lit.id)
        meta_json = batch_dir / "tmp" / f"{source_path.stem}.meta.json"
        if meta_json.exists():
            import json as _json
            meta = _json.loads(meta_json.read_text(encoding="utf-8"))
            detail.title = meta.get("title")
            detail.author = meta.get("author")
            detail.year = meta.get("year")
            detail.month = meta.get("month")
            detail.day = meta.get("day")
            detail.volume = meta.get("volume")
            detail.issue = meta.get("issue")
            detail.first_page = meta.get("first_page")
            detail.last_page = meta.get("last_page")
            detail.journal = meta.get("journal")
            detail.issn_print = meta.get("issn_print")
            detail.issn_electronic = meta.get("issn_electronic")
            detail.source_file_md5 = meta.get("source_md5")
            detail.source_file_size = meta.get("source_size")
            detail.abstract_url = meta.get("abstract_url")
            detail.source_db_id = meta.get("src_id")
            detail.source_db_table = "scimag_file_index"
            lit.identifier_doi = meta.get("doi")
            lit.original_file_local_url = meta.get("minio_url")
        db.add(detail)

        bf = (await db.execute(
            select(BatchFile).where(BatchFile.id == bf_id)
        )).scalar_one()
        bf.file_id = lit.id
        bf.status = "completed"

        batch = (await db.execute(
            select(Batch).where(Batch.id == batch_id)
        )).scalar_one()
        batch.processed_files = (batch.processed_files or 0) + 1

        await db.commit()
        await _notify_batch(batch_id, bf)
        await _notify_global(batch)


async def _fail_file(bf_id: int, batch_id: int, error: str):
    factory = get_session_factory()
    async with factory() as db:
        bf = (await db.execute(
            select(BatchFile).where(BatchFile.id == bf_id)
        )).scalar_one()
        bf.status = "failed"
        bf.error_message = error[:500]

        batch = (await db.execute(
            select(Batch).where(Batch.id == batch_id)
        )).scalar_one()
        batch.failed_files = (batch.failed_files or 0) + 1

        await db.commit()
        await _notify_batch(batch_id, bf)
        await _notify_global(batch)


async def _notify_batch(batch_id: int, bf: BatchFile):
    await manager.send_to_batch(batch_id, {
        "type": "file_update",
        "file_id": bf.id,
        "filename": bf.filename,
        "status": bf.status,
        "error": bf.error_message,
    })


async def _notify_global(batch: Batch):
    await manager.send_to_global({
        "type": "batch_update",
        "batch_id": batch.id,
        "name": batch.name,
        "status": batch.status,
        "processed": batch.processed_files,
        "total": batch.total_files,
        "failed": batch.failed_files,
        "skipped": batch.skipped_files,
    })
