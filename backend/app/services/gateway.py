import logging
from datetime import date, timezone, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_config
from app.models import QuotaRecord
from app.services.local_client import LocalClient
from app.services.cloud_client import CloudClient
from app.services.parse_result import ParseResult

logger = logging.getLogger(__name__)

BJT = timezone(timedelta(hours=8))

_local_client: LocalClient | None = None
_cloud_client: CloudClient | None = None


def get_local_client() -> LocalClient:
    global _local_client
    if _local_client is None:
        _local_client = LocalClient()
    return _local_client


def get_cloud_client() -> CloudClient:
    global _cloud_client
    if _cloud_client is None:
        _cloud_client = CloudClient()
    return _cloud_client


async def _get_today_quota(db: AsyncSession) -> QuotaRecord:
    from datetime import datetime
    today = datetime.now(BJT).date()
    result = await db.execute(select(QuotaRecord).where(QuotaRecord.date == today))
    record = result.scalar_one_or_none()
    if record is None:
        cfg = get_config().get("mineru_cloud", {})
        record = QuotaRecord(
            date=today,
            pages_used=0,
            pages_limit=cfg.get("daily_page_limit", 1000),
            exhausted=False,
        )
        db.add(record)
        await db.flush()
    return record


async def parse_file(file_path: Path, page_count: int, db: AsyncSession) -> ParseResult:
    cloud = get_cloud_client()
    local = get_local_client()

    file_size = file_path.stat().st_size

    if cloud.can_handle(file_size, page_count):
        quota = await _get_today_quota(db)
        if not quota.exhausted and (quota.pages_used + page_count) <= quota.pages_limit:
            result = await cloud.parse(file_path, page_count)
            if result.success:
                quota.pages_used += page_count
                if quota.pages_used >= quota.pages_limit:
                    quota.exhausted = True
                await db.commit()
                return result
            # Cloud failed with quota error → fallback to local
            if result.error and "-60018" in result.error:
                quota.exhausted = True
                await db.commit()
                logger.info("Cloud quota exhausted, falling back to local")

    result = await local.parse(file_path, page_count)
    return result


async def close_clients():
    if _local_client:
        await _local_client.close()
    # cloud_client has no persistent connection to close
