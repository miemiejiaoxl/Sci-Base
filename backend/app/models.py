from sqlalchemy import (
    Column, Integer, BigInteger, SmallInteger, String, Text, Boolean,
    Date, DateTime, ForeignKey, func,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Batch(Base):
    __tablename__ = "batches"

    id = Column(Integer, primary_key=True)
    name = Column(String(255))
    tag = Column(String(100))
    status = Column(String(20), default="pending")
    priority = Column(SmallInteger, default=2)
    source_type = Column(String(20), default="upload")
    source_path = Column(String(500))
    total_files = Column(Integer, default=0)
    processed_files = Column(Integer, default=0)
    skipped_files = Column(Integer, default=0)
    failed_files = Column(Integer, default=0)
    last_processed_chunk = Column(Integer, default=0)
    created_by = Column(String(50))
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    files = relationship("BatchFile", back_populates="batch", cascade="all, delete-orphan")


class LiteratureMetadata(Base):
    __tablename__ = "literature_metadata"

    id = Column(BigInteger, primary_key=True)
    name = Column(String(255))
    file_bucket = Column(String(100))
    original_file_format = Column(String(50))
    original_file_oss_url = Column(String(500))
    original_file_local_url = Column(String(500))
    original_file_hash = Column(String(128), unique=True)
    publication_url = Column(String(500))
    identifier_doi = Column(String(100), index=True)
    text_md_url = Column(String(500))
    zip_archive_url = Column(String(500))
    vector_db_url = Column(String(500))
    knowledge_graph_url = Column(String(500))
    es_index_url = Column(String(500))
    sensitivity_level = Column(SmallInteger)
    importance_tag = Column(SmallInteger)
    processing_stage = Column(String(50))
    data_hash = Column(String(128))
    created_time = Column(DateTime, nullable=False, server_default=func.now())
    created_user = Column(String(50))
    updated_time = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    updated_user = Column(String(50))
    access_count = Column(Integer)

    detail = relationship("LiteratureDetail", back_populates="literature", uselist=False, cascade="all, delete-orphan")
    images = relationship("Image", back_populates="literature", cascade="all, delete-orphan")


class LiteratureDetail(Base):
    __tablename__ = "literature_detail"

    id = Column(BigInteger, primary_key=True)
    file_id = Column(BigInteger, ForeignKey("literature_metadata.id", ondelete="CASCADE"), unique=True)
    general_representation = Column(Text)
    literature_type = Column(String(200), default="journal_article")
    identifier_isbn = Column(String(20))
    identifier_patent = Column(String(50))
    title = Column(String(2000))
    author = Column(String(2000))
    year = Column(String(10))
    month = Column(String(10))
    day = Column(String(10))
    volume = Column(String(45))
    issue = Column(String(95))
    first_page = Column(String(45))
    last_page = Column(String(45))
    journal = Column(String(500))
    issn_print = Column(String(11))
    issn_electronic = Column(String(10))
    source_file_md5 = Column(String(32))
    source_file_size = Column(Integer)
    abstract_url = Column(String(500))
    parse_source = Column(String(10))
    page_count = Column(Integer)
    images_dir_local_path = Column(String(500))
    source_db_id = Column(Integer)
    source_db_table = Column(String(50))

    literature = relationship("LiteratureMetadata", back_populates="detail")


class BatchFile(Base):
    __tablename__ = "batch_files"

    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("batches.id", ondelete="CASCADE"))
    file_id = Column(BigInteger, ForeignKey("literature_metadata.id", ondelete="SET NULL"), nullable=True)
    filename = Column(String(255))
    status = Column(String(20))
    error_message = Column(Text)
    created_at = Column(DateTime, server_default=func.now())

    batch = relationship("Batch", back_populates="files")


class Image(Base):
    __tablename__ = "images"

    id = Column(Integer, primary_key=True)
    file_id = Column(BigInteger, ForeignKey("literature_metadata.id", ondelete="CASCADE"))
    image_name = Column(String(255))
    image_object_name = Column(String(512))
    local_path = Column(String(500))
    extracted_text = Column(Text)
    created_at = Column(DateTime, server_default=func.now())

    literature = relationship("LiteratureMetadata", back_populates="images")


class QuotaRecord(Base):
    __tablename__ = "quota_records"

    id = Column(Integer, primary_key=True)
    date = Column(Date, unique=True)
    pages_used = Column(Integer, default=0)
    pages_limit = Column(Integer, default=1000)
    exhausted = Column(Boolean, default=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
