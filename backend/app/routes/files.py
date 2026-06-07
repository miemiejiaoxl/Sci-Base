import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import LiteratureMetadata, LiteratureDetail, Image
from app.services import minio_service

router = APIRouter(prefix="/api/files", tags=["files"])


@router.get("/{file_id}")
async def get_file_detail(file_id: int, db: AsyncSession = Depends(get_db)):
    lit = (await db.execute(
        select(LiteratureMetadata).where(LiteratureMetadata.id == file_id)
    )).scalar_one_or_none()
    if not lit:
        raise HTTPException(404, "File not found")

    detail = (await db.execute(
        select(LiteratureDetail).where(LiteratureDetail.file_id == file_id)
    )).scalar_one_or_none()

    images = (await db.execute(
        select(Image).where(Image.file_id == file_id)
    )).scalars().all()

    return {
        "id": lit.id,
        "name": lit.name,
        "format": lit.original_file_format,
        "hash": lit.original_file_hash,
        "processing_stage": lit.processing_stage,
        "original_url": lit.original_file_oss_url,
        "text_md_url": lit.text_md_url,
        "zip_url": lit.zip_archive_url,
        "detail": _detail_dict(detail) if detail else None,
        "images": [{"id": i.id, "name": i.image_name, "url": minio_service.get_public_url(i.image_object_name)} for i in images],
    }


@router.get("/{file_id}/markdown")
async def get_markdown_content(file_id: int, db: AsyncSession = Depends(get_db)):
    lit = (await db.execute(
        select(LiteratureMetadata).where(LiteratureMetadata.id == file_id)
    )).scalar_one_or_none()
    if not lit or not lit.text_md_url:
        raise HTTPException(404, "Markdown not available")

    bucket, obj = minio_service.parse_s3_url(lit.text_md_url)

    def _read_md():
        client = minio_service.get_minio_client()
        response = client.get_object(bucket, obj)
        content = response.read().decode("utf-8")
        response.close()
        response.release_conn()
        return content

    content = await asyncio.to_thread(_read_md)
    return {"content": content}


@router.get("/{file_id}/download-url")
async def get_download_url(file_id: int, db: AsyncSession = Depends(get_db)):
    lit = (await db.execute(
        select(LiteratureMetadata).where(LiteratureMetadata.id == file_id)
    )).scalar_one_or_none()
    if not lit:
        raise HTTPException(404, "File not found")

    urls = {}
    if lit.original_file_oss_url:
        b, o = minio_service.parse_s3_url(lit.original_file_oss_url)
        urls["original"] = minio_service.get_signed_url(b, o)
    if lit.zip_archive_url:
        b, o = minio_service.parse_s3_url(lit.zip_archive_url)
        urls["zip"] = minio_service.get_signed_url(b, o)
    if lit.text_md_url:
        b, o = minio_service.parse_s3_url(lit.text_md_url)
        urls["markdown"] = minio_service.get_signed_url(b, o)
    return urls


def _detail_dict(d: LiteratureDetail) -> dict:
    return {
        "title": d.title,
        "author": d.author,
        "year": d.year,
        "journal": d.journal,
        "doi": None,
        "volume": d.volume,
        "issue": d.issue,
        "first_page": d.first_page,
        "last_page": d.last_page,
    }
