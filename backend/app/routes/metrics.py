from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Batch, BatchFile, QuotaRecord
from app.services.metrics import metrics

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


@router.get("")
async def get_metrics(db: AsyncSession = Depends(get_db)):
    total_batches = (await db.execute(
        select(func.count()).select_from(Batch)
    )).scalar()

    active_batches = (await db.execute(
        select(func.count()).select_from(Batch).where(Batch.status == "processing")
    )).scalar()

    total_files = (await db.execute(
        select(func.count()).select_from(BatchFile)
    )).scalar()

    pending_files = (await db.execute(
        select(func.count()).select_from(BatchFile).where(BatchFile.status == "pending")
    )).scalar()

    return {
        "total_batches": total_batches,
        "active_batches": active_batches,
        "total_files": total_files,
        "pending_files": pending_files,
        "processed": metrics.total_processed,
        "failed": metrics.total_failed,
        "rate_per_minute": round(metrics.rate_per_minute, 2),
        "eta_seconds": metrics.eta_seconds(pending_files) if pending_files else None,
    }


@router.get("/quota")
async def get_quota(db: AsyncSession = Depends(get_db)):
    today = date.today()
    record = (await db.execute(
        select(QuotaRecord).where(QuotaRecord.date == today)
    )).scalar_one_or_none()

    if not record:
        return {"date": str(today), "pages_used": 0, "pages_limit": 1000, "exhausted": False}

    return {
        "date": str(record.date),
        "pages_used": record.pages_used,
        "pages_limit": record.pages_limit,
        "exhausted": record.exhausted,
    }
