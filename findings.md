# 研究发现

## 输入源数据库结构

### 关键发现：数据库类型是 MySQL（非 PostgreSQL）

- **服务器**: `192.168.199.115:3306`
- **数据库名**: `doc`
- **引擎**: MySQL 8.0.46
- **存储引擎**: MyISAM

### 表 1: `scimag_file_index`

| 字段 | 类型 | 说明 |
|------|------|------|
| `ID` | int UNSIGNED AUTO_INCREMENT | 主键 |
| `DOI` | varchar(200) | 唯一索引 |
| `Title` | varchar(2000) | 论文标题 |
| `Author` | varchar(2000) | 作者 |
| `LocalStatus` | tinyint UNSIGNED, default 0 | **状态字段**（用于 parse_status 筛选） |
| `MinIO_URL` | varchar(1000) | **MinIO 文件地址**（PDF 下载来源） |
| `Arg1` | varchar(500) | 备用字段 |
| `Arg2` | varchar(500) | 备用字段 |
| `Arg3` | varchar(500) | 备用字段 |

- 当前记录数约 8200 万（AUTO_INCREMENT = 81997666）
- **`LocalStatus` 含义已确认**: 1 = PDF 已成功存入 MinIO
- 当前记录数约 8200 万（AUTO_INCREMENT = 81997666）

### 表 2: `scimag_mechanics`

详细元数据表，含 DOI、Title、Author、Year、Journal、ISSN、MD5、Filesize 等完整文献信息。
- 当前记录数约 8200 万
- 与 `scimag_file_index` 通过 DOI 关联
- 需要 JOIN 获取元数据写入本地 FileMetadata

### DB Feeder 设计要点（已确认 2026-06-05）

- 使用 `aiomysql` 连接
- **MinIO_URL 格式**: `s3://raw-data/scimag_file_index/.../DOI.pdf`
  - Bucket: `raw-data`
  - Object: 去掉 `s3://raw-data/` 前缀
- **筛选条件**: `WHERE LocalStatus = 1 AND (Arg1 = '' OR Arg1 IS NULL)`
  - LocalStatus=1 表示 PDF 在 MinIO 中可用
  - Arg1 为空表示未被解析工具处理过
- **处理完更新**: `Arg1 = 'done'`（成功）或 `Arg1 = 'failed'`（失败）
- **元数据**: JOIN scimag_mechanics ON DOI 获取 Title/Author/Year/Journal 等
- **规模策略**: 先小批量试跑，LIMIT 可配置

---

## MinIO 桶设计（已确认 2026-06-05 第二轮）

**4 个桶，职责分离**：

| # | 桶名 | 用途 | 访问策略 |
|---|---|---|---|
| ① | `raw-data` | 源 PDF（MySQL 保持原路径 / 实时上传 UUID 重命名） | 私有 |
| ② | `parsed-zip` | 解析后的原始 ZIP 包 | 私有 |
| ③ | `parsed-images` | 图片（从 ZIP 提取后上传） | **公开** |
| ④ | `parsed-markdown` | 经图片 URL 重写后的 Markdown | 私有 |

**流转过程（修正：先 MinIO 后 DB）**:
```
PDF 来源 → ① raw-data（MySQL 保持原路径 / 实时上传 UUID 重命名）
         → MinerU 解析 → ZIP
         → ② parsed-zip（原始 ZIP 存档）→ 得到 zip_archive_url
         → 解压 → 提取图片 → ③ parsed-images（公开）→ 得到图片 URLs
         → MD 重写图片 URL → ④ parsed-markdown（最终 MD）→ 得到 text_md_url
         → 所有 URL 就绪 → 写入 PostgreSQL
```

**⚠️ content_list 不单独存储** — ZIP 中已包含

---

## 输入源设计（已确认 2026-06-05 第二轮）

### 输入方式（修正）

| 方式 | 触发 | 数量级 | 优先级 | 特殊处理 |
|------|------|--------|--------|----------|
| 网页上传 | 用户手动 | < 50 个 | 3 (最高) | 上传到 raw-data 桶 |
| 路径输入 | 用户手动（≥50 时） | 不限 | 2 | 服务器本地路径 |
| MySQL Feeder | 自动后台 | 每批 100 | 0 (最低) | 从 raw-data 桶下载 + 获取元数据写入本地 PG |

### MySQL Feeder 详细流程

```
1. SELECT 100 条（LocalStatus=1, Arg1=''）
2. JOIN scimag_mechanics 获取元数据（Title, Author, Year, Journal...）
3. 从 MinIO raw-data 桶下载 PDF 到临时目录
4. 计算 SHA-256 去重
5. 未重复 → 投入 RabbitMQ (priority=0)
6. 已重复 → 标记 Arg1='skipped'
7. 处理完成 → Arg1='done', 元数据写入本地 PG FileMetadata
8. 处理失败 → Arg1='failed'
```

### 实时任务流程

```
网页上传:
1. 接收文件（<50个）
2. 上传到 MinIO raw-data 桶（与 MySQL 源共用桶）
3. 计算 SHA-256 去重
4. 投入 RabbitMQ (priority=3)

路径输入:
1. 扫描服务器路径
2. 计算 SHA-256 去重
3. 投入 RabbitMQ (priority=2)
（路径输入的文件已在服务器上，不需要上传 MinIO）
```

### 去重策略

- **全局去重**: 无论来源（MySQL/上传/路径），都基于 SHA-256
- `FileMetadata.original_file_hash` 唯一约束
- 已存在 → 跳过，返回已有记录
- MySQL Feeder: 标记 `Arg1='skipped'`
- 实时任务: 返回 "文件已存在" 提示

---

## Sci-MKG 路由/队列架构

### queue_service.py
- `aio_pika.connect_robust` + 全局连接复用
- `publish(body, priority)` → JSON 消息 + PERSISTENT 模式
- 队列声明：`durable=True, arguments={"x-max-priority": 3}`

### batches.py API 模式
- `POST /api/batches` — 创建批次（upload / server_path）
- `GET /api/batches` — 分页列表（支持 status 筛选）
- `GET /api/batches/{id}` — 详情 + 文件列表
- `DELETE /api/batches/{id}` — 删除（级联清理 MinIO + 本地）
- `POST /api/batches/{id}/retry` — 重试失败文件
- `POST /api/batches/{id}/finalize` — 清除失败项，标记完成

### main.py lifespan 模式
- Worker 作为 `asyncio.create_task` 启动
- `_task_done_callback` 自动重启崩溃的 worker
- 关闭时 cancel worker + 关闭队列连接

### 前端结构
- `api/client.ts` — HTTP 客户端
- `pages/`: BatchesPage, BatchDetailPage, FileDetailPage, LibraryPage, etc.
- `components/`: Layout, ErrorBoundary
- 无 zustand store 文件（可能内联在 pages 中）

---

## Sci-MKG 可继承模块分析

### 可直接移植（无需改动）

| 模块 | 文件 | 行数 | 说明 |
|------|------|------|------|
| MinIO 服务 | `minio_service.py` | 79 | upload_file, upload_text, get_public_url, get_signed_url |
| 图片处理 | `image_service.py` | 109 | 图片上传+MD URL重写+content_list处理 |
| WebSocket | `ws_manager.py` | 53 | batch/project 双通道推送 |
| SHA-256 去重 | `hash_service.py` | 13 | compute_sha256 |
| 配置系统 | `config.py` | 78 | YAML + env 变量插值 |
| 数据库连接 | `database.py` | 35 | async SQLAlchemy engine + session factory |

### 需要适配

| 模块 | 改动点 |
|------|--------|
| `mineru_service.py` | 拆分为 `local_client.py`，增加 ZIP 下载重试 |
| `worker.py` | 去掉图谱部分，增加网关分流逻辑 |
| `models.py` | 去掉 GraphProject/ProjectSource，增加 QuotaRecord |
| `ws_manager.py` | 去掉 project 通道，增加全局 metrics 广播 |

### 不需要的模块（图谱相关）

- `build_service.py`
- `rag_instance_manager.py`
- `graph_service.py`
- `query_service.py`

---

## Sci-MKG Worker 架构要点

1. **单进程模式**: Worker 是 FastAPI lifespan 内的 asyncio.Task
2. **并发控制**: submit_semaphore（限制 MinerU 并发提交）
3. **慢启动**: ramp_schedule = [(2, 0), (4, 30), (num_workers, 60)]
4. **健康看门狗**: 每 15s 检查 GPU 健康，不健康时暂停提交
5. **后处理并发**: post_semaphore=4，解压+图片处理并行
6. **断点恢复**: 启动时恢复 status=processing 的批次
7. **去重**: SHA-256 哈希 → LiteratureMetadata.original_file_hash unique

---

## MinerU Router API（本地）

- `POST /tasks` — multipart 上传，返回 `{task_id}`
- `GET /tasks/{task_id}` — 轮询状态 `{status: "completed"|"failed"}`
- `GET /tasks/{task_id}/result` — 下载 ZIP
- `GET /health` — 返回 `{servers: [{healthy: true}], max_concurrent_requests: N}`

ZIP 结构: `{filename}/hybrid_auto/{filename}.md + images/ + {filename}_content_list.json`

---

## MinerU 官方云 API（待确认）

- 基于任务计划中的描述：
  - 使用 `file-urls/batch` 接口
  - 获取预签名 URL → PUT 上传文件 → 轮询批次状态 → 下载 full_zip_url
  - `model_version=vlm`
  - 错误码：-60018(额度用完), -60009(队列满), -60010(解析失败), -10001(服务错误)
  
ZIP 结构: `full.md + *_content_list.json + images/`（与本地不同，需适配层）

---

## 技术选型确认

| 项 | 选择 | 原因 |
|----|------|------|
| 输入源DB驱动 | `aiomysql` | 输入源是 MySQL 8.0 |
| 本地DB | PostgreSQL + asyncpg | 继承 Sci-MKG |
| 消息队列 | RabbitMQ + aio-pika | 继承 Sci-MKG，天然优先级 |
| HTTP客户端 | httpx (async) | 继承 Sci-MKG |
| PDF页数 | pypdf | 轻量 |
| 前端 | React + Vite + Tailwind v4 + zustand | 继承 Sci-MKG 前端栈 |
