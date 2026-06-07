import asyncio
import json
import logging
import uuid
from pathlib import Path

from sqlalchemy import select

from app.config import get_config
from app.database import get_session_factory
from app.models import Batch, BatchFile, LiteratureMetadata
from app.source_db import get_pool
from app.services import minio_service, queue_service
from app.services.hash_service import compute_sha256

logger = logging.getLogger(__name__)


async def start_feeder():
    cfg = get_config()["source_db"]
    batch_size = cfg.get("batch_size", 100)
    sleep_interval = cfg.get("sleep_interval", 60)
    extra_where = cfg.get("extra_where", "")

    while True:
        try:
            await _feed_one_batch(batch_size, extra_where)
        except asyncio.CancelledError:
            logger.info("DB Feeder cancelled")
            break
        except Exception as e:
            logger.error("DB Feeder error: %s", e, exc_info=True)
        await asyncio.sleep(sleep_interval)


async def _feed_one_batch(batch_size: int, extra_where: str):
    pool = await get_pool()
    factory = get_session_factory()
    cfg = get_config()

    where_clause = "fi.LocalStatus = 1 AND (fi.Arg1 = '' OR fi.Arg1 IS NULL)"
    if extra_where:
        where_clause += f" AND {extra_where}"

    query = f"""
        SELECT fi.ID, fi.DOI, fi.MinIO_URL,
               sm.Title, sm.Author, sm.Year, sm.Month, sm.Day,
               sm.Volume, sm.Issue, sm.First_page, sm.Last_page,
               sm.Journal, sm.ISSNP, sm.ISSNE, sm.MD5, sm.Filesize, sm.AbstractURL
        FROM scimag_file_index fi
        LEFT JOIN scimag_mechanics sm ON fi.DOI = sm.DOI
        WHERE {where_clause}
        LIMIT {batch_size}
    """

    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(query)
            rows = await cur.fetchall()

    if not rows:
        return

    batches_dir = Path(cfg["storage"]["batches_dir"])

    async with factory() as db:
        batch = Batch(
            name=f"db_feed_{rows[0][0]}_{rows[-1][0]}",
            source_type="db_feed",
            priority=0,
            total_files=len(rows),
            created_by="system",
        )
        db.add(batch)
        await db.flush()

        batch_dir = batches_dir / str(batch.id)
        batch_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir = batch_dir / "tmp"
        tmp_dir.mkdir(exist_ok=True)

        to_process = []
        for row in rows:
            src_id, doi, minio_url = row[0], row[1], row[2]
            meta_fields = row[3:]

            if not minio_url:
                await _mark_mysql(pool, src_id, "failed")
                continue

            bucket, object_name = minio_service.parse_s3_url(minio_url)
            local_path = tmp_dir / f"{uuid.uuid4()}.pdf"

            try:
                await asyncio.to_thread(
                    minio_service.download_file, bucket, object_name, local_path
                )
            except Exception as e:
                logger.warning("Download failed for ID=%d: %s", src_id, e)
                await _mark_mysql(pool, src_id, "failed")
                continue

            file_hash = await asyncio.to_thread(compute_sha256, local_path)

            existing = (await db.execute(
                select(LiteratureMetadata).where(LiteratureMetadata.original_file_hash == file_hash)
            )).scalar_one_or_none()

            if existing:
                db.add(BatchFile(
                    batch_id=batch.id, file_id=existing.id,
                    filename=doi, status="skipped",
                    error_message="duplicate",
                ))
                batch.skipped_files = (batch.skipped_files or 0) + 1
                await _mark_mysql(pool, src_id, "skipped")
                local_path.unlink(missing_ok=True)
                continue

            to_process.append({
                "src_id": src_id, "doi": doi, "minio_url": minio_url,
                "local_path": local_path, "file_hash": file_hash,
                "meta": meta_fields,
            })

        for item in to_process:
            db.add(BatchFile(
                batch_id=batch.id,
                filename=item["local_path"].name,
                status="pending",
            ))
            meta_file = tmp_dir / f"{item['local_path'].stem}.meta.json"
            meta_file.write_text(json.dumps({
                "src_id": item["src_id"],
                "doi": item["doi"],
                "minio_url": item["minio_url"],
                "title": item["meta"][0],
                "author": item["meta"][1],
                "year": item["meta"][2],
                "month": item["meta"][3],
                "day": item["meta"][4],
                "volume": item["meta"][5],
                "issue": item["meta"][6],
                "first_page": item["meta"][7],
                "last_page": item["meta"][8],
                "journal": item["meta"][9],
                "issn_print": item["meta"][10],
                "issn_electronic": item["meta"][11],
                "source_md5": item["meta"][12],
                "source_size": item["meta"][13],
                "abstract_url": item["meta"][14],
            }, ensure_ascii=False), encoding="utf-8")

        await db.commit()

    if not to_process:
        return

    await queue_service.publish(
        {"batch_id": batch.id},
        priority=0,
    )


async def _mark_mysql(pool, src_id: int, status: str):
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "UPDATE scimag_file_index SET Arg1 = %s WHERE ID = %s",
                (status, src_id),
            )
