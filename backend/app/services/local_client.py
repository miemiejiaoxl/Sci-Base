import asyncio
import io
import logging
import zipfile
from pathlib import Path

import httpx

from app.config import get_config
from app.services.parse_result import ParseResult

logger = logging.getLogger(__name__)


class LocalClient:
    def __init__(self):
        cfg = get_config().get("mineru", {})
        self.url = cfg.get("router_url", "").rstrip("/")
        self.timeout = cfg.get("timeout", 600)
        self.poll_interval = cfg.get("poll_interval", 3)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(connect=30, read=self.timeout, write=60, pool=30),
                limits=httpx.Limits(max_connections=30, max_keepalive_connections=10),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> dict:
        client = await self._get_client()
        resp = await client.get(f"{self.url}/health", timeout=15.0)
        resp.raise_for_status()
        return resp.json()

    async def get_healthy_count(self) -> tuple[int, int]:
        try:
            health = await self.health_check()
            servers = health.get("servers", [])
            total = len(servers)
            healthy = sum(1 for s in servers if s.get("healthy"))
            return healthy, total
        except Exception:
            return 0, 0

    async def get_max_concurrent(self) -> int:
        try:
            health = await self.health_check()
            return health.get("max_concurrent_requests", 24)
        except Exception:
            return 24

    async def wait_until_ready(self, timeout: float = 120):
        elapsed = 0.0
        interval = 5.0
        while elapsed < timeout:
            try:
                healthy, total = await self.get_healthy_count()
                if healthy == total and total > 0:
                    logger.info("MinerU ready: %d/%d GPUs healthy", healthy, total)
                    return
                logger.info("MinerU warming up: %d/%d healthy", healthy, total)
            except Exception as e:
                logger.info("MinerU not reachable: %s", e)
            await asyncio.sleep(interval)
            elapsed += interval
        logger.warning("MinerU warm-up timeout after %.0fs, proceeding anyway", timeout)

    async def submit_task(self, file_path: Path) -> str:
        max_retries = 10
        base_delay = 15.0
        client = await self._get_client()

        for attempt in range(max_retries):
            with open(file_path, "rb") as fh:
                try:
                    resp = await client.post(
                        f"{self.url}/tasks",
                        files=[("files", (file_path.name, fh, "application/octet-stream"))],
                        data={
                            "return_md": "true",
                            "return_images": "true",
                            "return_content_list": "true",
                            "response_format_zip": "true",
                        },
                    )
                    if resp.status_code in (502, 503):
                        delay = base_delay * (attempt + 1)
                        logger.warning("MinerU %d, retry %d/%d in %.0fs", resp.status_code, attempt + 1, max_retries, delay)
                        await asyncio.sleep(delay)
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    logger.info("MinerU submit OK: task_id=%s file=%s", data.get("task_id"), file_path.name)
                    return data["task_id"]
                except httpx.TimeoutException:
                    delay = base_delay * (attempt + 1)
                    logger.warning("MinerU submit timeout, retry %d/%d in %.0fs", attempt + 1, max_retries, delay)
                    await asyncio.sleep(delay)
                except (httpx.ConnectError, httpx.RemoteProtocolError) as e:
                    delay = base_delay * (attempt + 1)
                    logger.warning("MinerU connect error: %s, retry %d/%d", e, attempt + 1, max_retries)
                    await asyncio.sleep(delay)

        raise RuntimeError(f"MinerU busy after {max_retries} retries")

    async def poll_until_done(self, task_id: str) -> dict:
        max_wait = self.timeout
        elapsed = 0.0
        transient_errors = 0
        client = await self._get_client()
        while elapsed < max_wait:
            try:
                resp = await client.get(f"{self.url}/tasks/{task_id}", timeout=30.0)
                if resp.status_code in (502, 503):
                    transient_errors += 1
                    if transient_errors > 20:
                        return {"status": "failed", "error": "Too many transient errors"}
                    await asyncio.sleep(self.poll_interval * 2)
                    elapsed += self.poll_interval * 2
                    continue
                resp.raise_for_status()
                transient_errors = 0
                status = resp.json()
                if status["status"] in ("completed", "failed"):
                    return status
            except httpx.HTTPStatusError:
                raise
            except Exception:
                transient_errors += 1
                if transient_errors > 20:
                    return {"status": "failed", "error": "Too many connection errors"}
            await asyncio.sleep(self.poll_interval)
            elapsed += self.poll_interval
        return {"status": "failed", "error": f"Polling timeout after {max_wait}s"}

    async def download_result_zip(self, task_id: str) -> bytes:
        client = await self._get_client()
        max_retries = 3
        for attempt in range(max_retries):
            try:
                resp = await client.get(f"{self.url}/tasks/{task_id}/result")
                resp.raise_for_status()
                return resp.content
            except Exception as e:
                if attempt == max_retries - 1:
                    raise
                logger.warning("ZIP download failed (attempt %d): %s", attempt + 1, e)
                await asyncio.sleep(5)
        raise RuntimeError("Unreachable")

    async def parse(self, file_path: Path, page_count: int = 0) -> ParseResult:
        try:
            task_id = await self.submit_task(file_path)
            status = await self.poll_until_done(task_id)
            if status["status"] == "failed":
                return ParseResult(
                    success=False, zip_bytes=None, source="local",
                    pages_consumed=0, error=status.get("error", "MinerU task failed"),
                )
            zip_bytes = await self.download_result_zip(task_id)
            return ParseResult(
                success=True, zip_bytes=zip_bytes, source="local",
                pages_consumed=page_count, error=None,
            )
        except Exception as e:
            return ParseResult(
                success=False, zip_bytes=None, source="local",
                pages_consumed=0, error=str(e),
            )

    @staticmethod
    def extract_zip(zip_bytes: bytes, raw_dir: Path):
        raw_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            for member in zf.namelist():
                target = (raw_dir / member).resolve()
                if not target.is_relative_to(raw_dir.resolve()):
                    raise ValueError(f"Zip entry escapes target dir: {member}")
            zf.extractall(raw_dir)

        for child in raw_dir.iterdir():
            if not child.is_dir():
                continue
            hybrid_dir = child / "hybrid_auto"
            if not hybrid_dir.is_dir():
                continue
            import shutil
            for item in hybrid_dir.iterdir():
                dest = child / item.name
                if not dest.exists():
                    item.rename(dest)
                elif item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                    shutil.rmtree(item)
            if hybrid_dir.exists() and not any(hybrid_dir.iterdir()):
                hybrid_dir.rmdir()
