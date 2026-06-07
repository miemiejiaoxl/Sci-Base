# 任务计划：MinerU 批量处理工具

## 项目概述

开发 MinerU 批量处理工具，专注 PDF 批量解析（不含图谱），通过解析网关同时利用本地 Router 和官方云 API，支持三种输入方式和优先级调度。

**项目根目录**: `f:\lfl\myCode\Sci-Base-MinerU\`

**目录结构**:
- `backend/` — 新工具后端代码
- `web/` — 新工具前端代码
- `project/` — 参考代码（Sci-MKG、MinerU 源码、SQL 文件）
- `task_plan.md`、`findings.md`、`progress.md` — 规划文件

## 修正记录

| 原计划 | 修正 | 原因 |
|--------|------|------|
| 输入源 PostgreSQL | **MySQL 8.0** | 实际 SQL 结构确认 |
| `parse_status` 字段 | **`LocalStatus` (tinyint)** | scimag_file_index 表结构 |
| asyncpg 驱动 | **aiomysql** | MySQL 数据库 |

## 阶段规划

### 阶段 1: 项目骨架 ✅

**目标**: 目录结构、配置、依赖、DB 模型

**任务**:
- [x] 创建 `backend/` 目录结构
- [x] 移植 `config.py` + `database.py`，扩展配置项
- [x] 创建 `config.yaml` + `.env`
- [x] 设计 DB 模型（6 张表）
- [x] 创建 `requirements.txt`
- [x] 初始化 Alembic
- [x] 创建 `main.py` 骨架（FastAPI + lifespan）

**关键文件**:
```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── source_db.py      # MySQL 输入源
│   ├── models.py
│   ├── routes/__init__.py
│   └── services/__init__.py
├── config.yaml
├── .env.example
├── requirements.txt
└── alembic/
```

### 阶段 2: MinerU 客户端层 ✅

**目标**: local_client + cloud_client 统一接口

**任务**:
- [x] 定义 `ParseResult` 数据类（统一返回格式）
- [x] 实现 `local_client.py`（基于 Sci-MKG mineru_service，增加 ZIP 下载 3 次重试）
- [x] 实现 `cloud_client.py`（占位，后续接入）
- [x] 两个客户端实现相同的 `async def parse(file_path) -> ParseResult` 接口

**接口定义**:
```python
@dataclass
class ParseResult:
    success: bool
    zip_bytes: bytes | None
    source: Literal["local", "cloud"]
    pages_consumed: int
    error: str | None
```

### 阶段 3: 解析网关 ✅

**目标**: 分流 + 额度管理 + 结果适配

**任务**:
- [x] 实现 `gateway.py`（分流逻辑：≤200MB ∧ ≤200页 ∧ 额度未用完 → 云）
- [x] 额度管理：QuotaRecord 持久化，北京时间 00:00 重置
- [x] 错误码处理（-60018 切本地）
- [x] 结果适配层：统一本地/云 ZIP 结构差异

**分流规则**:
```
file_size ≤ 200MB AND page_count ≤ 200 AND daily_quota_remaining > 0
  → cloud_client.parse()
else
  → local_client.parse()
```

### 阶段 4: 存储+后处理层 ✅

**目标**: MinIO 多桶存储 + 图片处理

**MinIO 桶设计**:
| # | 桶名 | 用途 | 策略 |
|---|------|------|------|
| ① | `raw-data` | 源 PDF（MySQL 原始 + 实时任务上传） | 私有 |
| ② | `parsed-zip` | 解析后原始 ZIP 存档 | 私有 |
| ③ | `parsed-images` | 提取的图片 | 公开 |
| ④ | `parsed-markdown` | 图片 URL 重写后的 Markdown | 私有 |

**任务**:
- [x] 实现 `minio_service.py`，适配多桶配置
- [x] 实现 `image_service.py`（图片上传到 parsed-images 桶）
- [x] 实现 `hash_service.py`
- [x] 实现 `extract_zip`：zip-slip 防护 + hybrid_auto 扁平化
- [x] 后处理流水线：上传ZIP→解压→图片提取→MD重写→上传MD→写DB

**后处理流程（修正：先 MinIO 后 DB）**:
```
解析完成 → ZIP bytes
  → ② 上传 ZIP 到 parsed-zip 桶 → 得到 zip_archive_url
  → 解压到本地 raw/
  → 扁平化 hybrid_auto/
  → 图片提取 → ③ 上传 parsed-images（公开） → 得到图片 URLs
  → MD 重写图片 URL → 本地 markdown/
  → ④ 上传 MD 到 parsed-markdown 桶 → 得到 text_md_url
  → 所有 URL 就绪 → 写入 PostgreSQL（literature_metadata + literature_detail）
  → WebSocket 通知
```

### 阶段 5: 输入与调度 ✅

**目标**: 三种输入 + RabbitMQ 优先级 + DB Feeder

**任务**:
- [x] 实现 `source_db.py`（aiomysql 连接 MySQL 输入源）
- [x] 实现 `db_feeder.py`（每批 100 条，priority=0）
- [x] 实现 RabbitMQ 优先级队列（x-max-priority=3）
- [x] 网页上传入队（priority=3）
- [x] 路径输入入队（priority=2）

**DB Feeder 逻辑（修正）**:
```python
while True:
    rows = SELECT fi.*, sm.Title, sm.Author, sm.Year, sm.Journal...
           FROM scimag_file_index fi
           LEFT JOIN scimag_mechanics sm ON fi.DOI = sm.DOI
           WHERE fi.LocalStatus = 1 AND (fi.Arg1 = '' OR fi.Arg1 IS NULL)
           LIMIT 100
    if not rows:
        sleep(60); continue
    for row in rows:
        # 解析 MinIO_URL → bucket + object
        # 下载 PDF 到临时目录
        # SHA-256 去重 → 重复则 Arg1='skipped', continue
        # 写入元数据到本地 PG FileMetadata（DOI, Title, Author...）
    # 打包为批次，投入 RabbitMQ (priority=0)
    # 等待批次完成
    # 更新 Arg1 = 'done' / 'failed'
    # 让步：检查队列深度，有高优先级则等待
```

**实时任务逻辑**:
```python
# 网页上传 (priority=3):
async def handle_upload(files):
    for file in files:  # < 50 个
        # 上传到 MinIO raw-data 桶
        # SHA-256 去重
    # 创建批次 → 入队 priority=3

# 路径输入 (priority=2):
async def handle_path_input(path):
    files = scan_directory(path)  # ≥ 50 个
    for file in files:
        # SHA-256 去重（不上传 MinIO，文件已在服务器）
    # 创建批次 → 入队 priority=2
```

### 阶段 6: Worker + 指标 ✅

**目标**: 处理流水线 + 速率/ETA

**任务**:
- [x] 实现 `worker.py`（RabbitMQ 消费 + 网关分流 + 后处理）
- [x] 实现 `metrics.py`（处理速率、ETA 估算）
- [x] Worker 自动重启（lifespan + done_callback）

### 阶段 7: API + WebSocket ✅

**目标**: 批次 CRUD、进度、额度

**任务**:
- [x] `routes/batches.py` — 批次列表/详情 + 上传 + 路径输入
- [x] `routes/files.py` — 文件详情/MD预览/下载(PDF+ZIP+MD)
- [x] `routes/metrics.py` — 指标 + 额度查询
- [x] WebSocket 端点（所有状态变化均推送）

### 阶段 8: Web UI ✅

**目标**: 上传、路径输入、批次管理、指标仪表盘、MD预览/下载、全局动态刷新

**核心体验要求**:
- 所有数据状态变化通过 WebSocket 实时推送，前端自动更新，**用户无需手动刷新**
- 批次状态、文件处理进度、指标数据均为动态刷新
- MD 预览 + 原始文件下载功能保留

**任务**:
- [x] 初始化 Vite + React 19 + Tailwind v4
- [x] `UploadPage` — 文件上传 + 路径输入（双模式切换）
- [x] `BatchesPage` — 批次列表 + 状态(中文)，WS 动态刷新
- [x] `BatchDetailPage` — 文件列表 + MD预览 + 下载，WS 动态刷新
- [x] `DashboardPage` — 速率/ETA/额度，WS 动态刷新
- [x] WebSocket hook（useWebSocket）自动重连 + 状态驱动刷新

**WebSocket 推送事件类型**:
```typescript
// 后端推送的事件
type WSEvent =
  | { type: "batch_status"; batch_id: number; status: string; counts: {...} }
  | { type: "file_status"; batch_id: number; file_id: number; status: string }
  | { type: "metrics"; rate: number; queue_depth: number; eta: number }
  | { type: "quota"; pages_used: number; pages_limit: number }
```

**下载/预览端点**:
| Method | Path | 说明 |
|--------|------|------|
| GET | `/api/files/{id}/preview` | 返回 MD 内容（从 parsed-markdown 桶读取） |
| GET | `/api/files/{id}/download/pdf` | 下载原始 PDF（raw-data 桶签名URL） |
| GET | `/api/files/{id}/download/zip` | 下载原始 ZIP（parsed-zip 桶签名URL） |
| GET | `/api/files/{id}/download/md` | 下载 Markdown 文件 |

### 阶段 9: 集成测试 ✅

**目标**: 端到端验证

**任务**:
- [x] 后端所有模块导入验证通过
- [x] FastAPI 应用加载（17 个路由）
- [x] 前端 Vite build 成功
- [x] 代码审查 + 修复 6 个问题（见下方修复记录）

**最终检查修复记录（2026-06-08）**:

| # | 问题 | 修复 |
|---|------|------|
| 1 | `gateway.parse_file(path, page_count, db)` 需要3参数，worker 只传了1个 | worker 中添加 pypdf 读取页数 + 传入 db session |
| 2 | `extract_zip` 是 `LocalClient` 静态方法，worker 直接按模块函数导入 | 改为 `LocalClient.extract_zip` |
| 3 | `db_feeder` 未为待处理文件创建 `BatchFile` 记录 | 补上 pending BatchFile 创建 |
| 4 | `Batch.status` 默认 `"queued"` 但 worker 检查 `"pending"` | 统一改为 `"pending"` |
| 5 | `LiteratureMetadata.file_bucket` 设为 `nullable=False` 但创建时未传值 | 改为可空 |
| 6 | `.env` 中 MySQL 密码含 `@#` 特殊字符导致 URL 解析失败 | URL encode 密码 + `source_db.py` 添加 `unquote` |
| 7 | `useWebSocket` 组件卸载时触发 onclose 重连导致内存泄漏 | 添加 `closedRef` flag 阻止卸载后重连 |

---

## 项目结构（最终）

```
f:\lfl\myCode\Sci-Base-MinerU\
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI + lifespan
│   │   ├── config.py            # YAML + env 配置
│   │   ├── database.py          # 本地 PostgreSQL async
│   │   ├── source_db.py         # MySQL 输入源 (aiomysql)
│   │   ├── models.py            # Batch, BatchFile, FileMetadata, Image, QuotaRecord
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── batches.py
│   │   │   ├── upload.py
│   │   │   ├── path_input.py
│   │   │   ├── files.py
│   │   │   └── metrics.py
│   │   └── services/
│   │       ├── __init__.py
│   │       ├── gateway.py       # 解析网关（分流+额度）
│   │       ├── local_client.py  # 本地 Router 客户端
│   │       ├── cloud_client.py  # 官方云 API（占位，后续接入）
│   │       ├── minio_service.py # MinIO 操作 (继承)
│   │       ├── image_service.py # 图片处理 + URL 重写 (继承)
│   │       ├── hash_service.py  # SHA-256 去重 (继承)
│   │       ├── worker.py        # 处理流水线
│   │       ├── db_feeder.py     # 数据库持续消费
│   │       ├── metrics.py       # 速率/队列深度/ETA
│   │       ├── queue_service.py # RabbitMQ 发布 (继承)
│   │       └── ws_manager.py    # WebSocket (继承)
│   ├── config.yaml
│   ├── .env.example
│   ├── requirements.txt
│   └── alembic/
├── web/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── pages/
│   │   │   ├── UploadPage.tsx
│   │   │   ├── BatchesPage.tsx
│   │   │   ├── BatchDetailPage.tsx
│   │   │   └── DashboardPage.tsx
│   │   ├── components/
│   │   │   ├── FileUploader.tsx
│   │   │   ├── PathInput.tsx
│   │   │   ├── BatchCard.tsx
│   │   │   ├── ProgressBar.tsx
│   │   │   ├── MetricsPanel.tsx
│   │   │   └── QuotaDisplay.tsx
│   │   ├── stores/
│   │   │   ├── batchStore.ts
│   │   │   └── metricsStore.ts
│   │   └── lib/
│   │       ├── api.ts
│   │       └── ws.ts
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts
│   └── tailwind.config.ts
├── project/                     # 参考代码（不修改）
│   ├── Sci-MKG/
│   ├── MinerU/
│   ├── scimag_file_index.sql
│   └── scimag_mechanics.sql
├── task_plan.md
├── findings.md
└── progress.md
```

---

## 决策记录

| 日期 | 决策 | 理由 |
|------|------|------|
| 2026-06-01 | 输入源使用 aiomysql | 实际数据库是 MySQL 8.0 |
| 2026-06-01 | LocalStatus 字段映射 0/1/2 | scimag_file_index 表结构 |
| 2026-06-01 | 去掉所有图谱模块 | 本项目只做 PDF 解析 |
| 2026-06-01 | 保留 LiteratureMetadata 改名 FileMetadata | 更贴切 |
| 2026-06-05 | LocalStatus=1 且 Arg1 为空 → 待解析 | 用户确认 LocalStatus=1 表示 PDF 已在 MinIO |
| 2026-06-05 | Arg1 只存 done/failed | 简洁标记，不存时间戳和错误详情 |
| 2026-06-05 | JOIN scimag_mechanics 获取元数据 | 写入本地 FileMetadata 表 |
| 2026-06-05 | 先小批量试跑 | extra_where 可配置筛选条件 |
| 2026-06-05 | 同一 MinIO 实例不同桶 | raw-data / parsed-zip / parsed-images / parsed-markdown |
| 2026-06-05 | 实时任务 PDF 也上传到 raw-data 桶 | 与 MySQL 源共用，统一管理 |
| 2026-06-05 | ZIP 原始存档到 parsed-zip 桶 | 保留解析原始输出，便于重跑后处理 |
| 2026-06-05 | 全局 SHA-256 去重 | 实时和 MySQL 都去重，MySQL 重复标记 Arg1='skipped' |
| 2026-06-05 | SHA-256 去重（下载后计算） | 与 Sci-MKG 一致，最可靠 |
| 2026-06-05 | 先本地 + 异步同步 MinIO | ~~已废弃~~ → 改为同步上传 MinIO 后写 DB |
| 2026-06-05 | 云 API 先占位，后续接入 | 目前无 token/文档 |
| 2026-06-05 | 异步同步后保留本地文件 | 不自动清理，保留备份 |
| 2026-06-05 | 项目直接在 Sci-Base-MinerU/ 根下开发 | 参考代码移至 project/ |
| 2026-06-05 | ~~新增 minio_sync.py~~ | 已废弃：改为同步上传 |
| 2026-06-05 | 新增 queue_service.py | 从 Sci-MKG 继承 |
| 2026-06-05 | 使用现有 literature_metadata 表结构 | 用户指定，空库独享 |
| 2026-06-05 | 新建 literature_detail 表 | 存放详细元数据+解析信息，1:1关联 |
| 2026-06-05 | 本地PG: all_doc_metadata (localhost:5433) | 用户已有库 |
| 2026-06-08 | **后处理：先上传 MinIO 再写 DB** | DB 存 URL，必须先有 URL 才能写 |
| 2026-06-08 | 实时上传 PDF 用 UUID 重命名 | 防止用户文件名冲突 |
| 2026-06-08 | 去除 content_list 单独存储 | ZIP 中已包含，不重复存储 |
| 2026-06-08 | 去除 minio_sync.py | 上传改为同步，不再需要异步同步组件 |
| 2026-06-08 | 后端端口 9500，前端端口 5200 | 用户指定 |
| 2026-06-08 | Batch.status 默认 "pending" | 与 worker 状态机一致 |
| 2026-06-08 | 前端使用 JSX（非 TypeScript） | 快速实现，后续可迁移 |

---

## 详细实现规格

### DB 模型设计

```python
# models.py — 本地 PostgreSQL (all_doc_metadata, localhost:5433)
# 空库，新工具独享

class Batch(Base):
    """批次管理"""
    __tablename__ = "batches"
    id = Column(Integer, primary_key=True)
    name = Column(String(255))
    tag = Column(String(100))
    status = Column(String(20), default="queued")  # queued/processing/completed/partial/failed
    priority = Column(SmallInteger, default=2)      # 0-3
    source_type = Column(String(20), default="upload")  # upload/server_path/db_feed
    source_path = Column(String(500))
    total_files = Column(Integer, default=0)
    processed_files = Column(Integer, default=0)
    skipped_files = Column(Integer, default=0)
    failed_files = Column(Integer, default=0)
    last_processed_chunk = Column(Integer, default=0)
    created_by = Column(String(50))
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

class LiteratureMetadata(Base):
    """文件存储形式表（基于现有 literature_metadata.sql 扩展）"""
    __tablename__ = "literature_metadata"
    id = Column(BigInteger, primary_key=True)
    name = Column(String(255))                          # 原始文件名
    file_bucket = Column(String(100), nullable=False)   # 原始文件所在桶 (raw-data)
    original_file_format = Column(String(50))           # pdf
    original_file_oss_url = Column(String(500))         # raw-data 桶完整路径
    original_file_local_url = Column(String(500))       # 本地原始文件路径
    original_file_hash = Column(String(128), unique=True)  # SHA-256 去重
    publication_url = Column(String(500))               # 论文原始链接
    identifier_doi = Column(String(100), index=True)    # DOI
    # 解析结果存储 URL（各桶的对象路径）
    text_md_url = Column(String(500))                   # parsed-markdown 桶: 重写后MD
    zip_archive_url = Column(String(500))               # parsed-zip 桶: 原始 ZIP 存档
    vector_db_url = Column(String(500))                 # 向量库索引（预留）
    knowledge_graph_url = Column(String(500))           # 图谱引用（预留）
    es_index_url = Column(String(500))                  # ES 索引（预留）
    # 状态与标签
    sensitivity_level = Column(SmallInteger)
    importance_tag = Column(SmallInteger)
    processing_stage = Column(String(50))               # pending/parsing/parsed/failed
    data_hash = Column(String(128))                     # 本条记录所有字段的哈希（行级完整性校验）
    # 审计
    created_time = Column(DateTime, nullable=False, server_default=func.now())
    created_user = Column(String(50))
    updated_time = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    updated_user = Column(String(50))
    access_count = Column(Integer)

class LiteratureDetail(Base):
    """文件详细信息表（来自 MySQL 源元数据 + 解析信息）"""
    __tablename__ = "literature_detail"
    id = Column(BigInteger, primary_key=True)
    file_id = Column(BigInteger, ForeignKey("literature_metadata.id", ondelete="CASCADE"), unique=True)
    # 从 metadata 迁移过来的描述字段
    general_representation = Column(Text)        # 文献简要描述
    literature_type = Column(String(200), default="journal_article")  # 文献类型
    identifier_isbn = Column(String(20))         # ISBN（书籍类）
    identifier_patent = Column(String(50))       # 专利号（专利类）
    # 来自 scimag_mechanics 的元数据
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
    source_file_md5 = Column(String(32))        # MySQL 源的 MD5
    source_file_size = Column(Integer)           # MySQL 源的 Filesize
    abstract_url = Column(String(500))           # 论文摘要链接
    # 解析相关信息
    parse_source = Column(String(10))            # "local" | "cloud"
    page_count = Column(Integer)
    images_dir_local_path = Column(String(500))  # 本地图片目录
    # 来源追踪
    source_db_id = Column(Integer)               # MySQL scimag_file_index.ID
    source_db_table = Column(String(50))         # "scimag_file_index"

class BatchFile(Base):
    """批次-文件关联"""
    __tablename__ = "batch_files"
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("batches.id", ondelete="CASCADE"))
    file_id = Column(BigInteger, ForeignKey("literature_metadata.id", ondelete="SET NULL"), nullable=True)
    filename = Column(String(255))
    status = Column(String(20))                  # processed/failed/skipped
    error_message = Column(Text)
    created_at = Column(DateTime, server_default=func.now())

class Image(Base):
    """图片记录"""
    __tablename__ = "images"
    id = Column(Integer, primary_key=True)
    file_id = Column(BigInteger, ForeignKey("literature_metadata.id", ondelete="CASCADE"))
    image_name = Column(String(255))
    image_object_name = Column(String(512))      # parsed-images 桶中的路径
    local_path = Column(String(500))
    extracted_text = Column(Text)                 # 图片文字识别结果（预留，暂不使用）
    created_at = Column(DateTime, server_default=func.now())

class QuotaRecord(Base):
    """云 API 额度记录"""
    __tablename__ = "quota_records"
    id = Column(Integer, primary_key=True)
    date = Column(Date, unique=True)
    pages_used = Column(Integer, default=0)
    pages_limit = Column(Integer, default=1000)
    exhausted = Column(Boolean, default=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
```

### 表关系

```
batches ──1:N──> batch_files ──N:1──> literature_metadata ──1:1──> literature_detail
                                              │
                                              └──1:N──> images
```

### DB Feeder SQL（已确认）

```sql
-- 筛选待解析记录
SELECT fi.ID, fi.DOI, fi.MinIO_URL, fi.Arg1,
       sm.Title, sm.Author, sm.Year, sm.Journal,
       sm.ISSNP, sm.ISSNE, sm.MD5, sm.Filesize
FROM scimag_file_index fi
LEFT JOIN scimag_mechanics sm ON fi.DOI = sm.DOI
WHERE fi.LocalStatus = 1
  AND (fi.Arg1 = '' OR fi.Arg1 IS NULL)
LIMIT 100;

-- 解析成功
UPDATE scimag_file_index SET Arg1 = 'done' WHERE ID = ?;

-- 解析失败
UPDATE scimag_file_index SET Arg1 = 'failed' WHERE ID = ?;

-- 重复跳过
UPDATE scimag_file_index SET Arg1 = 'skipped' WHERE ID = ?;
```

### config.yaml 新增配置

```yaml
# ===== 本地 PostgreSQL =====
database:
  url: "${POSTGRESQL_URL}"  # postgresql+asyncpg://postgres:root@localhost:5433/doc_plus
  pool_size: 10

# ===== MinIO 多桶配置 =====
minio:
  endpoint: "192.168.199.115:9001"
  access_key: "minioadmin"
  secret_key: "${MINIO_SECRET_KEY}"   # minioadmin123
  secure: false
  buckets:
    raw_data: "raw-data"              # ① 源 PDF (MySQL原始 + 实时上传)
    parsed_zip: "parsed-zip"          # ② 解析后原始 ZIP 存档
    parsed_images: "parsed-images"    # ③ 图片（公开）
    parsed_markdown: "parsed-markdown" # ④ 图片URL重写后的 MD
  sign_expiry_days: 7

# ===== MinerU 本地 Router =====
mineru:
  router_url: "http://192.168.199.73:9602"
  timeout: 600
  poll_interval: 3

# ===== MinerU 云 API（占位） =====
mineru_cloud:
  enabled: false                  # 后续接入时改为 true
  api_url: "https://mineru.net/api/v4"
  token: "${MINERU_CLOUD_TOKEN}"
  model_version: "vlm"
  max_concurrent: 10
  max_file_size_mb: 200
  max_pages: 200
  daily_page_limit: 1000

# ===== 输入源数据库 (MySQL) =====
source_db:
  url: "${SOURCE_DB_URL}"  # mysql+aiomysql://usera:pw123!@#@192.168.199.115:3306/doc
  pool_size: 5
  index_table: "scimag_file_index"
  meta_table: "scimag_mechanics"
  filter_field: "LocalStatus"
  filter_value: 1
  result_field: "Arg1"          # done / failed / skipped
  result_done: "done"
  result_failed: "failed"
  result_skipped: "skipped"
  batch_size: 100
  sleep_interval: 60
  extra_where: ""               # 小批量试跑: "sm.Year = '2020'"

# ===== RabbitMQ =====
rabbitmq:
  url: "amqp://user:root@localhost:5672/"
  queue_name: "mineru_parse_tasks"
  max_priority: 3

# ===== Worker =====
worker:
  post_concurrency: 4
```

### API 端点一览

| Method | Path | 说明 |
|--------|------|------|
| POST | `/api/batches` | 创建批次（upload/server_path） |
| GET | `/api/batches` | 批次列表（分页+状态筛选） |
| GET | `/api/batches/{id}` | 批次详情+文件列表 |
| DELETE | `/api/batches/{id}` | 删除批次 |
| POST | `/api/batches/{id}/retry` | 重试失败文件 |
| POST | `/api/batches/{id}/clear-failed` | 清除失败项 |
| POST | `/api/upload` | 网页上传（<50个，priority=3） |
| POST | `/api/path-input` | 路径输入（priority=2） |
| GET | `/api/files/{id}` | 文件详情 |
| GET | `/api/files/{id}/preview` | Markdown 预览 |
| GET | `/api/files/{id}/download` | 下载原始文件 |
| GET | `/api/metrics` | 速率/ETA/队列深度 |
| GET | `/api/metrics/quota` | 额度状态 |
| GET | `/health` | 健康检查 |
| WS | `/ws/batches/{id}` | 批次实时进度 |
| WS | `/ws/metrics` | 全局指标推送 |

### 云 API 客户端流程

```
1. POST /file-urls/batch
   Body: {file_urls: [{url, is_ocr, data_id}], ...options}
   → 返回 batch_id

2. GET /file-urls/batch/{batch_id}
   → 轮询状态, extract_result[].full_zip_url

3. GET full_zip_url → 下载 ZIP
```

### MinIO_URL 解析（已确认）

格式: `s3://raw-data/scimag_file_index/06300000/libgen.scimag06363000-06363999/10.1007/bf01170170.pdf`

```python
def parse_minio_url(url: str) -> tuple[str, str]:
    """解析 s3:// URL 为 (bucket, object_name)"""
    # s3://raw-data/path/to/file.pdf → ("raw-data", "path/to/file.pdf")
    stripped = url.removeprefix("s3://")
    bucket, _, object_name = stripped.partition("/")
    return bucket, object_name
```

DB Feeder 下载流程:
1. 解析 MinIO_URL → bucket + object_name
2. 使用同一 MinIO 实例的 `raw-data` 桶下载 PDF 到临时目录
3. 下载后计算 SHA-256 去重
4. 提交解析 → 写结果 → 更新 Arg1

### 存储策略（修正：先上传 MinIO，再写数据库）

**顺序: 上传 MinIO → 拿到 URL → 写入数据库**

```
解析完成 (ZIP bytes)
  → 同步上传 MinIO 各桶（必须先完成）
  → 拿到所有 s3:// URL 后写入 PostgreSQL
  → WebSocket 广播
```

- 同一 MinIO 实例，4 个桶：
  - `raw-data` — 源 PDF（MySQL 保持原路径 / 实时上传用 UUID 重命名）
  - `parsed-zip` — 解析后原始 ZIP 存档
  - `parsed-images` — 公开桶，提取的图片（UUID 命名）
  - `parsed-markdown` — 图片 URL 重写后的 Markdown

**MinIO URL 命名规则**:
```
MySQL 源 PDF（已存在，不改动）:
  s3://raw-data/scimag_file_index/06300000/libgen.scimag06363000-06363999/DOI.pdf

实时上传 PDF（UUID 重命名，防止命名冲突）:
  s3://raw-data/uploads/{uuid}.pdf

ZIP 存档:
  s3://parsed-zip/{batch_id}/{uuid}.zip

图片:
  s3://parsed-images/{uuid}.png

重写后 Markdown:
  s3://parsed-markdown/{batch_id}/{uuid}.md
```

**⚠️ content_list 不单独存储** — ZIP 中已包含，需要时从 ZIP 解压获取

- 本地路径: `data/batches/{batch_id}/`（保留不删除，作为缓存）
