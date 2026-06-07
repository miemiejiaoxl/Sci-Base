# 进度日志

## 会话 1 — 2026-06-01

### 完成的工作

1. **研究阶段** ✅
   - 读取并分析了两个 SQL 文件（scimag_file_index, scimag_mechanics）
   - 确认输入源是 MySQL 8.0（非 PostgreSQL），修正技术选型
   - 读取 Sci-MKG 全部核心代码：worker.py, config.py, mineru_service.py, minio_service.py, image_service.py, ws_manager.py, hash_service.py, models.py, database.py
   - 研究 MinerU 开源仓库，确认云 API 不在开源代码中
   - 确认本地 Router API 端点和请求格式

2. **规划文件创建** ✅
   - `findings.md` — 研究发现（DB 结构、可继承模块、API 格式）
   - `task_plan.md` — 9 阶段任务计划 + 项目结构
   - `progress.md` — 本文件

### 关键发现

- 输入源 DB: MySQL 8.0 @ 192.168.199.115:3306, 数据库名 `doc`
- `scimag_file_index.LocalStatus`: 0=pending, 1=done, 2=failed
- `scimag_file_index.MinIO_URL`: PDF 文件的 MinIO 地址
- 两表通过 DOI 关联，约 8200 万条记录
- MinerU 云 API 是独立商业产品，需参考官方文档实现 cloud_client

### 下一步

- 开始阶段 1：创建项目骨架
- 需要确认：MinIO_URL 的具体格式（bucket/object 还是完整 URL）
- 需要确认：MinerU 云 API 的具体端点和认证方式

---

## 会话 2 — 2026-06-05

### 完成的工作

1. **深入研究 Sci-MKG 代码** ✅
   - 读取 `config.yaml` — 配置结构、YAML + env 插值模式
   - 读取 `main.py` — lifespan 模式、worker 自动重启、WebSocket 端点
   - 读取 `routes/batches.py` — 完整的批次 CRUD + retry + finalize API
   - 读取 `queue_service.py` — aio_pika 全局连接复用模式
   - 读取 `.env.example` — 环境变量配置模板
   - 查看前端文件结构

2. **更新规划文件** ✅
   - `findings.md` 增加路由/队列架构细节
   - `task_plan.md` 增加详细实现规格：
     - DB 模型定义（新增 QuotaRecord、parse_source、page_count）
     - config.yaml 新增配置项（云API、输入源DB、Worker）
     - 完整 API 端点一览表
     - 云 API 客户端流程
     - MinIO_URL 格式处理策略

### 规划完成度

- ✅ 研究：Sci-MKG 全部核心代码已读取分析
- ✅ 研究：输入源 DB 结构已确认
- ✅ 研究：MinerU 本地 Router API 已确认
- ⚠️ 待确认：MinerU 云 API 具体文档（商业产品，需用户提供）
- ⚠️ 待确认：MinIO_URL 字段的实际格式
- ✅ 规划：9 阶段完整计划 + 详细实现规格

### 可以开始实现

规划已足够详细，可以开始阶段 1（项目骨架）的实现。云 API 的具体细节可以在阶段 2 实现时再确认——先用接口占位，后续填充实际逻辑。

### 数据库设计讨论结果（同一会话续）

**已确认的关键决策**:

| 问题 | 决策 |
|------|------|
| Feeder 筛选条件 | `LocalStatus=1 AND (Arg1='' OR Arg1 IS NULL)` |
| 处理结果标记 | `Arg1 = 'done'` 或 `'failed'`，不存详情 |
| 元数据 | JOIN scimag_mechanics，写入本地 FileMetadata |
| MinIO 拓扑 | 同一实例：raw-data(源) / mineru-parsed / mineru-images |
| 去重 | 下载后 SHA-256（与 Sci-MKG 一致） |
| 存储策略 | **先写本地 → 异步推 MinIO**（非写穿） |
| 试跑 | 先小批量，配置 extra_where 筛选 |

**这改变了原始计划中"写穿双存储"的设计**——改为异步模式，主流程更快但需要额外的同步 worker 和清理机制。

### 最终确认的其他决策

| 问题 | 决策 |
|------|------|
| MinerU 云 API | 先占位（接口+配置），后续有 token/文档时接入 |
| 异步同步后本地文件 | **保留不删除** |
| 项目路径 | 直接在 `Sci-Base-MinerU/` 根下开发，参考代码移入 `project/` |
| 新增组件 | `minio_sync.py`（异步同步 worker）、`queue_service.py`（继承） |

### 规划状态：完成

所有数据库设计、存储策略、项目结构已确认，可以开始阶段 1 实现。

---

## 开始实现前需执行

1. 将 `Sci-MKG/`、`MinerU/`、`*.sql` 移入 `project/` 目录
2. 创建 `backend/` 和 `web/` 目录结构
3. 开始阶段 1：项目骨架

---

## 会话 2 续 — 2026-06-05（第二轮需求细化）

### 用户补充的需求

1. **MinIO 桶设计明确为 4 个**:
   - `raw-data`: 源 PDF（MySQL 和实时任务共用）
   - `parsed-zip`: 解析后原始 ZIP 存档
   - `parsed-images`: 图片（公开策略）
   - `parsed-markdown`: 图片 URL 重写后的 MD

2. **实时任务的 PDF 也上传到 raw-data 桶**（与 MySQL 源统一管理）

3. **去重是全局的**（实时 + MySQL 都走 SHA-256）

4. **解析通道**：先做本地 Router，云 API 后续接入

### 规划文件更新

- `task_plan.md` — 阶段 4/5 重写、config.yaml 多桶配置、FileMetadata 增加 zip_object_name 和 sync_status
- `findings.md` — 新增 MinIO 桶设计表和输入源详细流程
- 决策记录新增 4 条

### 最终规划状态：✅ 完成，可以开始实现

---

## 会话 3 — 2026-06-08

### 用户修正三处设计问题

1. **后处理顺序修正**: 原"先本地 + 异步同步 MinIO" → 改为"先上传 MinIO → 拿到 URL → 写 DB"
   - 原因：数据库字段需要存 MinIO URL，必须先上传才有 URL
   - 影响：删除 `minio_sync.py`，删除 `sync_status` 字段，上传变为同步操作

2. **实时上传 PDF 用 UUID 重命名**: 防止用户文件名冲突
   - MySQL 源 PDF 保持原路径不变
   - 实时上传的存为 `s3://raw-data/uploads/{uuid}.pdf`

3. **去除 content_list 单独存储**: ZIP 中已包含，不再需要额外字段/桶存储

### 修正的文件

- `task_plan.md` — 存储策略、后处理流程、项目结构、决策记录全部更新
- `findings.md` — MinIO 桶设计表和流转过程更新
- `progress.md` — 本文件

### 规划状态：✅ 修正完成，可以开始阶段 1 实现

---

## 会话 4 — 2026-06-08（全部实现完成）

### 完成的工作

**全部 9 个阶段已实现完毕。**

1. **阶段 1-3**（上一个 context 窗口完成）:
   - 项目骨架、配置、DB 模型、Alembic
   - local_client + cloud_client + ParseResult
   - gateway 分流 + 额度管理

2. **阶段 4**: minio_service, image_service, hash_service, queue_service

3. **阶段 5**: db_feeder.py（MySQL → 下载 → SHA-256 去重 → RabbitMQ）

4. **阶段 6**: worker.py（RabbitMQ 消费 → parse → 后处理 → 写DB → WS 通知）, metrics.py

5. **阶段 7**: routes/batches.py（含上传+路径输入）, routes/files.py, routes/metrics.py

6. **阶段 8**: React 19 + Vite 6 + Tailwind v4 前端
   - DashboardPage, UploadPage, BatchesPage, BatchDetailPage
   - useWebSocket hook（自动重连 + 防泄漏）
   - Vite proxy 到后端

7. **阶段 9**: 代码审查 + 修复 7 个 bug

### 最终检查修复的问题

| # | 问题 | 影响 | 修复 |
|---|------|------|------|
| 1 | `parse_file` 签名不匹配 | worker 运行时报错 | 补充 page_count + db 参数 |
| 2 | `extract_zip` 导入错误 | worker 启动报错 | 改为 `LocalClient.extract_zip` |
| 3 | `db_feeder` 未创建 pending BatchFile | worker 找不到待处理文件 | 补上 BatchFile 创建 |
| 4 | `Batch.status` 默认值不一致 | 状态转换逻辑断裂 | 统一为 "pending" |
| 5 | `file_bucket` NOT NULL 约束 | 插入时违反约束 | 改为可空 |
| 6 | MySQL 密码 URL 编码问题 | 连接失败 | 编码特殊字符 + unquote |
| 7 | WebSocket 卸载后重连 | 内存泄漏 | closedRef flag |

### 端口配置

- 后端: **9500**（run_server.py）
- 前端: **5200**（vite.config.js）
- CORS: `http://localhost:5200`

### 启动方式

```bash
# 后端
cd backend && python run_server.py   # :9500

# 前端
cd web && npm run dev                # :5200
```

### 验证结果

- `python -c "from app.main import app; ..."` → All imports OK
- FastAPI 17 个路由全部注册
- `npx vite build` → 成功（404KB JS + 13KB CSS）
