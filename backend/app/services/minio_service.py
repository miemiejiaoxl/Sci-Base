from datetime import timedelta
from io import BytesIO
from pathlib import Path

from minio import Minio

from app.config import get_config

_client: Minio | None = None


def get_minio_client() -> Minio:
    global _client
    if _client is None:
        cfg = get_config()["minio"]
        _client = Minio(
            cfg["endpoint"],
            access_key=cfg["access_key"],
            secret_key=cfg["secret_key"],
            secure=cfg.get("secure", False),
        )
    return _client


def get_bucket(name: str) -> str:
    cfg = get_config()["minio"]["buckets"]
    return cfg[name]


def upload_file(bucket: str, object_name: str, file_path: Path) -> str:
    client = get_minio_client()
    client.fput_object(bucket, object_name, str(file_path))
    return f"s3://{bucket}/{object_name}"


def upload_bytes(bucket: str, object_name: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    client = get_minio_client()
    client.put_object(bucket, object_name, BytesIO(data), len(data), content_type=content_type)
    return f"s3://{bucket}/{object_name}"


def upload_text(bucket: str, object_name: str, text: str) -> str:
    data = text.encode("utf-8")
    return upload_bytes(bucket, object_name, data, "text/plain; charset=utf-8")


def download_file(bucket: str, object_name: str, file_path: Path):
    client = get_minio_client()
    client.fget_object(bucket, object_name, str(file_path))


def get_signed_url(bucket: str, object_name: str) -> str:
    cfg = get_config()["minio"]
    client = get_minio_client()
    expiry = timedelta(days=cfg.get("sign_expiry_days", 7))
    return client.presigned_get_object(bucket, object_name, expires=expiry)


def get_public_url(object_name: str) -> str:
    cfg = get_config()["minio"]
    bucket = cfg["buckets"]["parsed_images"]
    return f"http://{cfg['endpoint']}/{bucket}/{object_name}"


def parse_s3_url(url: str) -> tuple[str, str]:
    stripped = url.removeprefix("s3://")
    bucket, _, object_name = stripped.partition("/")
    return bucket, object_name


def ensure_buckets():
    client = get_minio_client()
    cfg = get_config()["minio"]["buckets"]
    for key, bucket_name in cfg.items():
        if not client.bucket_exists(bucket_name):
            client.make_bucket(bucket_name)
