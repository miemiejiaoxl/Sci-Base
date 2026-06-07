import asyncio
import logging
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Image
from app.services import minio_service

logger = logging.getLogger(__name__)


async def process_file_output(
    file_id: int,
    raw_dir: Path,
    batch_dir: Path,
    db: AsyncSession,
) -> dict:
    md_file = _find_md_file(raw_dir)
    md_content = md_file.read_text(encoding="utf-8") if md_file else ""

    images_dir = _find_images_dir(raw_dir)

    images_bucket = minio_service.get_bucket("parsed_images")
    if images_dir and images_dir.exists():
        for img_path in images_dir.iterdir():
            if not img_path.is_file():
                continue
            object_name = f"{uuid.uuid4()}{img_path.suffix}"
            await asyncio.to_thread(
                minio_service.upload_file, images_bucket, object_name, img_path
            )
            public_url = minio_service.get_public_url(object_name)

            md_content = md_content.replace(f"images/{img_path.name}", public_url)
            md_content = md_content.replace(f"./images/{img_path.name}", public_url)

            db.add(Image(
                file_id=file_id,
                image_name=img_path.name,
                image_object_name=object_name,
                local_path=str(img_path.absolute()),
            ))

    md_bucket = minio_service.get_bucket("parsed_markdown")
    md_object_name = f"{uuid.uuid4()}.md"
    text_md_url = await asyncio.to_thread(
        minio_service.upload_text, md_bucket, md_object_name, md_content
    )

    return {
        "text_md_url": text_md_url,
        "images_dir_local_path": str(images_dir.absolute()) if images_dir else None,
    }


def _find_md_file(raw_dir: Path) -> Path | None:
    md_files = list(raw_dir.rglob("*.md"))
    if md_files:
        return md_files[0]
    return None


def _find_images_dir(raw_dir: Path) -> Path | None:
    for d in raw_dir.rglob("images"):
        if d.is_dir():
            return d
    direct = raw_dir / "images"
    if direct.is_dir():
        return direct
    return None
