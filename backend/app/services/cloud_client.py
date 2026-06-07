import logging
from pathlib import Path

from app.config import get_config
from app.services.parse_result import ParseResult

logger = logging.getLogger(__name__)


class CloudClient:
    """MinerU Cloud API client — placeholder for future implementation."""

    def __init__(self):
        cfg = get_config().get("mineru_cloud", {})
        self.enabled = cfg.get("enabled", False)
        self.api_url = cfg.get("api_url", "").rstrip("/")
        self.token = cfg.get("token", "")
        self.max_file_size_mb = cfg.get("max_file_size_mb", 200)
        self.max_pages = cfg.get("max_pages", 200)
        self.daily_page_limit = cfg.get("daily_page_limit", 1000)

    async def parse(self, file_path: Path, page_count: int = 0) -> ParseResult:
        if not self.enabled:
            return ParseResult(
                success=False, zip_bytes=None, source="cloud",
                pages_consumed=0, error="Cloud API not enabled",
            )
        # TODO: Implement when API token/docs are available
        # 1. POST /file-urls/batch → batch_id
        # 2. Poll GET /file-urls/batch/{batch_id} → full_zip_url
        # 3. Download ZIP
        return ParseResult(
            success=False, zip_bytes=None, source="cloud",
            pages_consumed=0, error="Cloud API not yet implemented",
        )

    def can_handle(self, file_size_bytes: int, page_count: int) -> bool:
        if not self.enabled:
            return False
        if file_size_bytes > self.max_file_size_mb * 1024 * 1024:
            return False
        if page_count > self.max_pages:
            return False
        return True
