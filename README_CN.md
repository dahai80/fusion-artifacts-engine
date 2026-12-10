---
doc_id: fusion-artifacts-engine/readme
product: fusion-artifacts-engine
class: app
entry: service
doc_type: readme
title: { zh: "fusion-artifacts-engine 产物管理引擎（中文）", en: "fusion-artifacts-engine artifact management engine (Chinese)" }
audience: engineer
status: draft
version: 0.7.13
updated: 2026-11-07
owner: "@dahai"
source_of_truth:
  - README_CN.md
---

# Fusion Artifacts Engine

**[English](./README.md)** | 中文

Fusion 架构的结构化产物 CRUD 中间件。将生成产物与聊天消息物理分离，解决长 AI 对话中的上下文溢出问题。

> **新增：[使用指南 / Usage Guide](./docs/USAGE_GUIDE.md)** — 中英双语，场景式引导，含可运行示例（创建/版本/分享/渲染/预算/生命周期/回收站/运维）。

## 工作原理

当模型生成长内容（代码、文档、HTML 应用）时，引擎：
1. 独立存储完整内容
2. 在对话中用轻量引用替换（约 30 tokens）
3. 仅在模型需要时按需返回内容

效果：**10 轮 1000 行代码迭代仅使用约 15k tokens，而非约 120k**。

## 快速开始

```bash
# 安装（开发，可编辑）
pip install -e ".[all]"

# 从 PyPI 安装（版本 tag 推送时由 GitHub Actions 自动发布）
pip install fusion-artifacts-engine

# 通过 Homebrew 安装（formula 在本仓库 Formula/ 下，仓库本身即 tap）
brew install dahai80/fusion-artifacts-engine/fusion-artifacts-engine

# 启动守护进程
fusion-artifacts-engine start --port 11451

# 查看状态
fusion-artifacts-engine status
```

PyPI 发布走 Trusted Publishing（OIDC）：推 `v*` tag → `.github/workflows/pypi.yml` 构建 sdist+wheel 并上传。一次性配置（仓库所有者）：在 pypi.org 为该 workflow 注册 GitHub trusted publisher。

独立二进制：每个 `v*` tag 同时构建自包含的 PyInstaller 可执行文件（Linux x86_64 / Windows x86_64 / macOS arm64，见 `.github/workflows/release.yml` 矩阵与 `packaging/fusion-artifacts-engine.spec`），CI 内 smoke 测试后附到 GitHub Release —— 下载 `fusion-artifacts-engine-<os>-<arch>` 直接运行，无需 Python。

## TypeScript 客户端

`client-rpc/` 提供官方 TS 客户端（`@fusion/artifacts-client`，issue #141）—— 面向 `:11451` 端点的类型化 JSON-RPC 客户端，覆盖 core/lifecycle/回收站/share/snapshot 方法组（其余方法走通用 `call()`）。客户端与 `contract/rpc-surface.json` 做契约测试；该文件由 Python handler 生成（`python ci/gen_rpc_surface.py`），是双仓唯一的契约真源 —— 契约漂移会让引发漂移的 PR 直接挂 CI。

```bash
cd client-rpc && bun install && bun test   # 契约 + 传输层测试
```

```ts
import { ArtifactsClient } from "@fusion/artifacts-client";

const client = new ArtifactsClient("http://127.0.0.1:11451", { apiKey: "..." });
const { artifact } = await client.createArtifact({
  session_id: "sess-1", name: "PRD", type: "markdown",
  content: "# PRD", idempotency_key: "op-42",   // 重试安全的 create
});
```

ACL/多租户字段语义（`caller_user_id`、`owner_user_id`、`project_id`）与离线对账的逐方法重试安全表见 `docs/acl-semantics.md`。

Homebrew：formula 从 release tag 构建进独立 Homebrew venv；受限网络下依赖下载失败时，可用 `HOMEBREW_PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple brew install ...` 重试。

## v0.5.1 — 补丁发布

**v0.5.1** 是 v0.5.0 的补丁版本。新增 fusion-studio bridge 期望的两个 SSE 端点，并加固若干运维路径。无领域行为回归；543 测试全绿，ruff 干净。

- **Scope 过滤 SSE (#55)** —— 新增端点
  `GET /api/v1/artifacts/{artifact_id}/events` 与
  `GET /api/v1/sessions/{session_id}/events`，让客户端只订阅单个产物或会话。二者与 `/api/v1/events/stream` 共用 handler；`artifact_id` / `session_id` 不匹配的事件在服务端丢弃。`kind` 查询过滤仍可组合。此前这两个路径返回 404，studio 客户端退回本地路径。
- **容器镜像 (#53)** —— 提供 `Dockerfile` + `.dockerignore`
 （`python:3.12-slim`，`.[otel]`，`/data` 卷，`/healthz` HEALTHCHECK，约 262 MB）。
- **start.sh status 鉴权 (#52)** —— 健康 `ping` 现携带 `X-API-Key`，强制鉴权时 `status` 不再误报 "not running"。
- **自动发布 CI (#51)** —— 推送 `v*` tag 即自动创建 GitHub Release（含生成 notes）；预发布/正式标志由 tag 推断。
- **README 仅英文 (#50)** —— `README.md` 不含中文；中文在 `README_CN.md`。

## v0.5.0 — 企业级生产发布

**v0.5.0** 是企业级商用生产版本。完整关闭审计报告（2026-08-26 审计报告 §9）的全部发现——
10 条 P0（作为 v0.4.2-rc 发布）、12 条 P1、8 条 P2、及全部 MEDIUM/LOW。无领域行为回归；
538 测试全绿，ruff 干净。v0.5.0 主要修复：

- **P1（12 条）**：限流生产默认值 + `rps=0` 启动告警；share `max_accesses` 原子 CAS；
  每请求 `X-Request-ID`（uuid4）+ `LoggerAdapter`；周期 WAL checkpoint + 在线备份脚本；
  列表分页边界（`page_size≤500`）；`allow_no_auth` 文档/实现对齐（默认 fail-closed）；
  SSE 最大生命周期 + `kind_filter` 校验；`save_artifact_and_version` 两阶段写（tmp+rename）；
  请求超时后 `future.cancel()`；`export_session` 错误信息脱敏；删除 `cluster_node_id` 伪字段 + 补全 env 覆盖。
- **P2（8 条）**：SSE 线程隔离（SSE 并发与 RPC worker 池分离）；RPC handler 线程卸载
  （所有同步 storage/engine 调用经 `asyncio.to_thread`）；IDOR owner 校验（`caller_user_id` 强制）；
  内容分块 I/O + SSE 事件体积上限；可选 OTel 追踪（`rpc.server.duration` + `db.storage.duration`）；
  增量 token 计数（前缀和截断、patch 复用）；metadata 函数索引 + 游标分页；render.py 覆盖率 63%→88%。
- **LOW（1..5）**：share_id 格式预校验；日志注入净化（CWE-117）；`/metrics` token 鉴权；
  CSP nonce（CWE-79）；LOW-2 文档化跳过（运行时 key 轮换）。

## 认证

引擎通过 `X-API-Key` 请求头进行 API Key 认证（v0.6.0 起同时接受 `Authorization: Bearer <key>` — fusion-gateway shell 代理注入的是 Bearer）。

- 若配置了 `api_key`，所有请求必须包含 `X-API-Key: <key>` 或 `Authorization: Bearer <key>`
- 网关签发的 `fm-fusion-artifacts-<hex>` service key（持久化于 `gateway.key_file`）同样以 `Authorization: Bearer <key>` 接受（v0.6.1，#82）— 即 shell 代理注入的凭据
- 若**未**配置 `api_key`，默认**拒绝**所有请求（fail-closed，`allow_no_auth: false`）
- 生产环境：设置 `api_key`（env `FUSION_ARTIFACTS_API_KEY` 或 `security.api_key`）强制认证
- 本地单机受信网络：可显式 `allow_no_auth: true` 跳过鉴权（不推荐公网/多租户）

```yaml
# default_config.yaml
security:
  allow_no_auth: false
  recycle_retention_days: 7
```

## JSON-RPC API

引擎暴露 HTTP JSON-RPC 2.0 服务。示例：

```bash
curl -X POST http://127.0.0.1:11451 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"artifact.create","params":{"session_id":"sess_1","name":"hello.py","type":"code","content":"print(\"hello\")"},"id":1}'
```

### 核心方法

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.create` | session_id, name, type, content, summary?, change_log?, kind?, project_id?, metadata? | 创建产物 + v1 |
| `artifact.get` | artifact_id, project_id? | 获取元数据 |
| `artifact.get_content` | artifact_id, version? | 获取版本内容 |
| `artifact.list` | session_id, include_deleted?, project_id?, metadata_filter? | 列出会话产物 |
| `artifact.delete` | artifact_id, soft_delete?, project_id? | 软/硬删除产物 |
| `artifact.update` | artifact_id, content, change_log?, source?, expected_content_hash? | 创建新版本（乐观锁） |
| `artifact.patch` | artifact_id, operation, anchor?, content?, expected_version? | 补丁更新（replace_section/append/prepend/delete_section） |
| `artifact.load` | artifact_id, preview_only?, section? | 加载产物（预览/章节/全文，含章节token数） |
| `artifact.toc` | artifact_id, version? | 结构化目录（anchor/层级/行区间/字节/token），按版本缓存 |
| `artifact.view` | artifact_id, version?, section? 或 offset?, limit? | 分块读——O(section) 或 O(chunk)，带总量信息供翻页 |
| `context.budget` | session_id, context_window? | 会话令牌预算汇总 |
| `artifact.auto_compact` | artifact_id, token_budget | 自动压缩产物至令牌预算内 |
| `artifact.version_diff` | artifact_id, from_version, to_version | 两版本间统一差异对比 |
| `artifact.render` | content, session_id, lang_hint, project_id? | 自动检测类型，创建可渲染产物 |
| `artifact.create_from_image` | session_id, name?, image, prompt?, idempotency_key?, project_id? | 通过 fusion-mlx VLM 分析图像（data URL / base64 / http(s) URL / 本地路径），创建 markdown 产物（VLM 输出含 mermaid 代码块时类型为 mermaid） |
| `artifact.check_safety` | messages, output_budget | 令牌预算安全检查 |
| `artifact.inject` | messages, output_budget | **已下线 (运维6)**：抛 `-32005` NotImplementedError；请用 `context.budget` + `check_safety` |
| `artifact.interact` | artifact_id, action, payload, session_id? | **已下线 (运维6)**：抛 `-32005` NotImplementedError；不支持动作分发 |
| `artifact.sync` | artifact_id, file_path, direction | 产物内容与文件双向同步 |
| `artifact.version_list` | artifact_id | 列出所有版本 |
| `artifact.version_rollback` | artifact_id, target_version | 回滚到指定版本 |
| `artifact.export` | artifact_id, include_versions? | 导出产物数据 |
| `artifact.export_session` | session_id, output_dir | 批量导出会话 |
| `artifact.import` | session_id, data | 导入产物 |
| `artifact.export_code` | artifact_id, language? | 导出为源代码 |
| `artifact.import_code` | session_id, code, language?, name?, metadata? | 从代码创建产物 |
| `artifact.watch` | artifact_id, action, watcher_id?, since_version? | 监听变更 |
| `ping` | — | 健康检查 |

### 生命周期方法 (P1)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.rename` | artifact_id, name | 重命名产物 |
| `artifact.star` | artifact_id, starred | 收藏/取消收藏 |
| `artifact.pin` | artifact_id, pinned, chat_id? | 固定/取消固定到聊天 |
| `artifact.duplicate` | artifact_id | 复制产物（新 ID） |
| `artifact.list_all` | filters?, sort?, page?, page_size?, cursor? | 列出所有产物（跨会话）；响应含 `next_cursor` 用于游标分页（仅 `updated_at`/`created_at` 排序）；`filters.owner_user_id` 按所有者过滤，`enforce_caller_scope: true` + `caller_user_id` 由服务端推导（v0.7.25，issue #144） |

### 回收站方法 (P1)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.list_recycle` | filters?, page?, page_size? | 列出已软删除的产物；接受与 `artifact.list_all` 相同的 `filters`（v0.7.25） |
| `artifact.restore` | artifact_id | 从回收站恢复 |
| `artifact.purge_expired` | — | 硬删除过期的回收项 |

### 分享方法 (P1)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.create_share` | artifact_id, max_accesses?, expires_at?, permission? (view/remix) | 创建分享链接（已有链接则 upsert 权限）；返回 `share_url`（`/s/<share_id>`） |
| `artifact.get_shared` | share_id | 获取分享的产物（公开） |
| `artifact.revoke_share` | share_id | 撤销分享链接 |
| `artifact.remix` | artifact_id, new_name? | Remix 派生副本，记录 `parent_artifact_id` 血统 |

### 快照方法 (P2)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.create_snapshot` | artifact_id, label? | 为当前内容创建命名快照 |
| `artifact.list_snapshots` | artifact_id | 列出快照 |

### 文件夹方法 (P2)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.create_folder` | name, parent_id? | 创建文件夹 |
| `artifact.list_folders` | — | 列出所有文件夹 |
| `artifact.rename_folder` | folder_id, name | 重命名文件夹 |
| `artifact.delete_folder` | folder_id | 删除文件夹 |
| `artifact.move_to_folder` | artifact_id, folder_id | 移动产物到文件夹 |

### 标签方法 (P4)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.add_tag` | artifact_id, tag_name | 添加标签（不存在则创建） |
| `artifact.remove_tag` | artifact_id, tag_name | 移除标签 |
| `artifact.list_tags` | — | 列出所有标签 |
| `artifact.list_artifact_tags` | artifact_id | 列出产物的标签 |

### 事件方法 (P4)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.emit_event` | artifact_id, event_type, payload? | 发射事件 |
| `artifact.list_events` | artifact_id?, session_id?, since_ts?, page?, page_size? | 列出事件 |

### 项目知识库方法 (P3)

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.move_to_project_kb` | artifact_id, project_id | 移动产物到项目知识库 |

### 外部模块方法

| 方法 | 参数 | 说明 |
|---|---|---|
| `artifact.create_external` | source_module, workspace_id, name, type, content, workflow_run_id?, summary?, kind?, project_id?, metadata? | 从外部模块创建产物（如 fusion-mlx） |
| `artifact.list_by_source` | source_module, workspace_id?, workflow_run_id? | 按来源模块列出产物 |

### 库搜索与归档重试（v0.7.17，issue #129）

基于 fusion-rag（#91 归档的旧版本知识库）的一等语义搜索，取代此前的仅异步归档路径：

| 方法 | 参数 | 返回 |
|---|---|---|
| `artifact.search_library` | query, top_k?=10, threshold?=0.0, hybrid?=false, filters? | `{results: [{artifact_id, name, type, kind, version, source: rag\|metadata, score?, snippet?, updated_at}], rag_status: ok\|unavailable\|disabled}`——rag 命中与本地 metadata 行合并、按分数排序；rag 不可用时降级为仅本地结果（搜索绝不失败） |
| `artifact.retry_archive` | artifact_id | `{retried: [vnum], failed: [vnum], status, last_error?}`——重推归档失败的版本；失败状态可见于 `metadata.rag_archive`（`{failed, last_error, status, updated_at}`） |

### 工作流门面（v0.7.13，issue #119）

面向流水线节点的服务端契约（cowork `product_lifecycle` 模板，`architecture/product-delivery-pipeline-1105.md` §6/§10）：把管线产物（PRD/架构文档/计划/模拟包）落成 artifact，按评审轮次版本化，并返回稳定深链供决策卡片与证据表引用。鉴权走现有模块 key 模型（网关注入 `fm-` key 或 `X-API-Key`）。

| 方法 | 参数 | 返回 |
|---|---|---|
| `artifact.workflow.create` | workspace_id, name, content, type?=markdown, source_module?=cowork, project_slug?, stage?, workflow_run_id?, project_id?, summary?, metadata? | `{artifact_id, version, url, ref_text, artifact}` — 自动打 `project:<slug>` 与 `stage:<stage>` 标签 |
| `artifact.workflow.revision` | artifact_id, content, reason?, expected_content_hash? | `{artifact_id, version, url, ref_text}` — gate A/B 驳回循环把修改后内容落为下一版本（支持乐观锁） |
| `artifact.comment` | artifact_id, version, comment, author? | `{ok, version}` — 评审评论持久化为 `review_comment` 事件（SSE + 落库） |
| `artifact.list_comments` | artifact_id, version? | `{comments: [...]}` 按版本排序 |

`url` 为稳定深链 `{gateway.url}/shell/{gateway.module_id}/#/a/<artifact_id>?v=<version>`（`gateway.url` 为空时返回相对路径）。webui 详情路由支持 `?v=N` 钉住该版本内容（琥珀色横幅 + 回到当前版本），侧栏带评审评论卡片（附着到当前查看的版本）。

### 产物分类（Kind）

语义分类，匹配用户对产物的认知方式：

| Kind | 说明 |
|---|---|
| `app` | 交互式 Web 应用、仪表盘、网站 |
| `code` | 代码片段、算法、脚本 |
| `document` | 结构化文档、报告、模板 |
| `game` | 可玩游戏、模拟、交互挑战 |
| `tool` | 生产力工具、计算器、规划器 |
| `template` | 创意项目、测验、可复用模式 |

未指定 `kind` 时，根据 `type` 自动推断：
- `html` / `react` → `app`
- `markdown` → `document`
- `code` → `code`
- `data` → `tool`

### 版本来源追踪

每个版本记录其 `source`：
- `manual` — 用户手动编辑
- `ai_generation` — AI 驱动更新

省略 `change_log` 时，从内容差异自动生成（如 "+5 行, -2 行"）。

### 乐观锁

`artifact.update` 方法支持可选的 `expected_content_hash` 参数。提供时，若当前内容哈希不匹配则更新失败，防止并发场景下的更新丢失。

```bash
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.update","params":{"artifact_id":"art_xxx","content":"...","expected_content_hash":"sha256:abc123"}}'
```

### 代码-产物同步

**导出代码** — 获取产物内容作为源代码：
```bash
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.export_code","params":{"artifact_id":"art_xxx","language":"python"}}'
```

**导入代码** — 从代码创建产物：
```bash
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.import_code","params":{"session_id":"s1","code":"def foo(): pass","language":"python"}}'
```

**监听** — 轮询自某版本以来的变更：
```bash
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.watch","params":{"artifact_id":"art_xxx","action":"poll","since_version":3}}'
```

### 项目作用域

产物可按 `project_id` 限定作用域，实现多项目隔离：

```bash
# 创建时指定项目
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.create","params":{"session_id":"s1","name":"app.py","type":"code","content":"...","project_id":"my-project"}}'

# 列出项目内的产物
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.list","params":{"session_id":"s1","project_id":"my-project"}}'
```

### 元数据

产物支持任意 JSON 元数据，用于过滤和分类：

```bash
# 创建时附带元数据
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.create","params":{"session_id":"s1","name":"Button.tsx","type":"react","content":"...","metadata":{"framework":"react","component_name":"Button"}}}'

# 按元数据过滤列出
curl -X POST http://127.0.0.1:11451 \
  -d '{"method":"artifact.list","params":{"session_id":"s1","metadata_filter":{"framework":"react"}}}'
```

元数据以 JSON 格式存储在 SQLite 中，通过 `json_extract()` 查询。可将 `metadata_filter` 与 `project_id` 组合进行作用域查询。

## REST API

### REST /api/v1 (P3)

与 JSON-RPC 并行的 RESTful CRUD API：

**GET** 端点：
```bash
GET /api/v1/artifacts          # 列出产物（支持查询参数：created_by, since, until, kind, type, sort, page, page_size）
GET /api/v1/external?source_module=fusion-mlx&workspace_id=ws-001  # 按来源模块列出产物
GET /api/v1/folders            # 列出文件夹
GET /api/v1/tags               # 列出标签
GET /api/v1/events             # 列出事件（?artifact_id=&session_id=&page=&page_size=；REST 对等 artifact.list_events）(#100)
GET /api/v1/recycle            # 列出回收站
GET /api/v1/share/{share_id}   # 公开分享访问（免鉴权；share_id 格式非法返回 400，已撤销/过期/耗尽返回 410 Gone，不存在返回 404）
GET /api/v1/share-base        # 需鉴权：配置的分享页 base URL（#83）
GET /s/{share_id}             # 公开渲染分享页（免鉴权；410 失效页，404 未知）（#83）
```

`GET /api/v1/share/{share_id}` 在访问 DB 前先校验 `share_id` 格式（`shr_<12>`；LOW-1）——格式非法立即返回 `400`，格式合法但不存在返回 `404`，不泄露该分享是否存在。

`GET /api/v1/artifacts` 查询参数：
- `created_by` — 按所有者过滤
- `since` / `until` — 按创建时间过滤（Unix 时间戳）
- `kind` — 按分类过滤（app/code/document/game/tool/template）
- `type` — 按类型过滤（code/markdown/html/react/svg/mermaid/data）
- `sort` — 排序字段（updated_at, created_at, name, starred）
- `page` / `page_size` — 分页

**POST** 端点（基于动作）：
```bash
POST /api/v1/rename            # {"artifact_id": "...", "name": "..."}
POST /api/v1/star              # {"artifact_id": "...", "starred": true}
POST /api/v1/pin               # {"artifact_id": "...", "pinned": true}
POST /api/v1/duplicate         # {"artifact_id": "..."}
POST /api/v1/restore           # {"artifact_id": "..."}
POST /api/v1/move-to-kb        # {"artifact_id": "..."}
POST /api/v1/move-to-folder    # {"artifact_id": "...", "folder_id": "..."}
POST /api/v1/snapshot          # {"artifact_id": "...", "label": "..."}
POST /api/v1/share             # {"artifact_id": "...", "max_accesses": 10}
POST /api/v1/tags              # {"artifact_id": "...", "tag_name": "..."}
POST /api/v1/folders           # {"name": "...", "parent_id": "..."}
POST /api/v1/events            # {"artifact_id": "...", "event_type": "..."}
POST /api/v1/purge             # {}
POST /api/v1/external/create   # {"source_module": "fusion-mlx", "workspace_id": "ws-001", "name": "...", "type": "code", "content": "..."}
POST /api/v1/artifacts/html    # {"html": "...", "name"?, "origin"?, "session_id"?, "idempotency_key"?} → 201 {id, url, share_url} (#163)
```

### 聊天产生的 HTML 持久化 (#163)

`POST /api/v1/artifacts/html` 接收从聊天消息中提取的 HTML，持久化为普通 `html` 产物（版本化、
落在引擎文件存储），并自动创建 view 分享。响应包含 `id`、`url`（原始预览地址——站点的预览
iframe 直接用它作为 `src`）和 `share_url`（面向用户的 `/s/` 包装页）。`origin` 会写入
`source_module` 溯源字段（可用 `artifact.list_by_source` 查询）和 `metadata.origin`；
未传时 `source_module` 默认 `chat-html`。可选的 `session_id`/`project_id`/`owner_user_id`/
`workspace_id`/`workflow_run_id`/`idempotency_key` 透传给 `artifact.create`（幂等重放安全）。

预览由 `GET /s/{share_id}/raw` 提供（公开访问，与分享页一致走 public 限流桶）：存储的产物内容
**逐字节原样返回、不做任何净化**——对生成的 HTML 应用而言保真就是目的。隔离手段是响应头
`Content-Security-Policy: sandbox allow-scripts`：文档始终运行在不透明唯一 origin 中（脚本能
执行；localStorage/cookie/同源访问被阻断，直接打开 URL 也一样）。**存储 shim 决策：引擎原样
返回内容，不注入也不剥离任何 shim**——需要 localStorage 的调用方继续自行向预览注入内存 shim
（站点现状即如此）。raw 预览仅限 HTML 产物（非 html 返回 404），分享撤销后随之失效（410）。
保留策略：聊天来源产物就是普通产物——现有回收站 + `security.recycle_retention_days` GC 已覆盖，
无需单独策略。

### 运维端点 (运维5 / 运维2)

存活/就绪探针与指标，全部 **免鉴权**（K8s 探针不带 API Key）：

```bash
GET /healthz    # 存活探针 — 进程存活 = 200 {"status":"ok","check":"liveness"}
GET /readyz     # 就绪探针 — 200 {"status":"ready","checks":{...}} / 503 {"status":"not_ready",...}
                #   checks: storage（SELECT 1 + content_dir 存在）、event_bus（未关闭）
GET /metrics    # Prometheus 文本指标 0.0.4 — counter/gauge/histogram（运维2）
                #   metrics.enabled=false 时返回 404
                #   设置了 metrics.token 且 X-Metrics-Token 头缺失/不匹配时返回 401（LOW-4）
```

`/healthz` 只要进程能响应就返回 200——不依赖 storage 或 EventBus，故瞬时不可用的依赖不会触发 K8s 重启循环。`/readyz` 在 storage 不可达或 EventBus 已关闭时返回 503，表示"暂不引流"。`/metrics` 暴露 `rpc_requests_total`、`rpc_error_total`、`rpc_active_conns`、`rpc_request_latency_seconds`（histogram，固定桶）供抓取。

**`/metrics` token（LOW-4）** —— 设置 `metrics.token`（env `FUSION_ARTIFACTS_METRICS_TOKEN`）后，`/metrics` 要求请求头 `X-Metrics-Token` 与之匹配（常量时间比较）；缺失或不匹配返回 `401`。留空/`""`（默认）= 不鉴权，依赖 `127.0.0.1` 绑定的本机隔离。**若把端口暴露到本机之外，必须设置 `metrics.token`**，否则运维指标泄露。

### SSE 事件流 (P4)

Server-Sent Events 端点，实时推送产物变更通知：
```bash
curl -N http://127.0.0.1:11451/api/v1/events/stream
```
返回 `text/event-stream`，每 30 秒发送心跳（可通过 `sse.heartbeat_interval` 配置）。

事件通过内部 EventBus 实时推送——无需轮询。支持的事件类型：`artifact.created`、`artifact.updated`、`artifact.deleted`。

按产物分类过滤：
```bash
curl -N "http://127.0.0.1:11451/api/v1/events/stream?kind=app"
```

按单个产物或会话限定范围（#55 —— fusion-studio bridge 使用）：
```bash
# 仅订阅某产物的事件（artifact.updated/deleted 携带 artifact_id）
curl -N http://127.0.0.1:11451/api/v1/artifacts/{artifact_id}/events

# 仅订阅某会话的事件（artifact.created 携带 session_id）
curl -N http://127.0.0.1:11451/api/v1/sessions/{session_id}/events
```
`kind` 查询过滤可与任一 scope 路径组合。`artifact_id` / `session_id` 不匹配的事件在服务端丢弃。

## Python SDK

```python
import asyncio
from fusion_artifacts_engine import ArtifactEngine, ArtifactEngineConfig

engine = ArtifactEngine()


async def main():
    # 创建并指定分类
    art, ver, ref = await engine.create_artifact(
        "sess_1",
        "app.py",
        "code",
        "print('hello')\n" * 50,
        summary="主应用",
        kind="tool",
    )
    print(f"已创建: {art.id} kind={art.kind}")

    # 更新并追踪来源
    v2, ref2 = await engine.create_version(
        art.id, "print('world')\n" * 60, change_log="", source="ai_generation"
    )

    # 导出为代码
    code_data = engine.export_code(art.id, "python")

    # 从代码导入
    new_art, _, _ = await engine.import_code(
        "s1", "def bar(): pass", language="python", name="bar.py"
    )

    # 生命周期操作
    await engine.rename_artifact(art.id, "new_name.py")
    await engine.star_artifact(art.id, True)
    await engine.duplicate_artifact(art.id)

    # 分享
    share = await engine.create_share(art.id, max_accesses=10)

    # 文件夹与标签
    folder = await engine.create_folder("我的文件夹")
    await engine.move_to_folder(art.id, folder.id)
    await engine.add_tag(art.id, "重要")

    engine.close()


asyncio.run(main())
```

## 支持的产物类型

| 类型 | 说明 |
|---|---|
| `code` | Python、JS、Rust 等 |
| `markdown` | 文档、README |
| `html` | 网页、仪表盘 |
| `react` | React/JSX 组件 |
| `data` | JSON、CSV、YAML |

## 存储

- **元数据**：SQLite，位于 `~/.fusion/artifacts/meta.db`
- **内容**：`~/.fusion/artifacts/content/{art_id}/v{num}.{ext}`
- 小内容（<10KB）内联存储在 SQLite 中
- 大内容存储在文件系统

### 数据模型

**Artifact** — 核心实体，包含所有权、生命周期和组织字段：
- 所有权：`owner_user_id`、`ownership_type`（personal/team/project）
- 生命周期：`is_deleted`、`deleted_at`（软删除）、`is_starred`、`is_pinned`、`pinned_chat_id`
- 组织：`folder_id`、`share_id`、`in_project_kb`、`content_hash`、`active_in_session`
- 外部来源：`source_module`、`workspace_id`、`workflow_run_id`

**ArtifactVersion** — 版本化内容，支持快照：
- 快照：`snapshot_type`（auto/named）、`snapshot_label`、`author`、`parent_version`
- 大小：`size_bytes`（内容字节长度）
- 令牌：`token_count`（tiktoken cl100k_base 令牌计数）
- 索引：`section_index`（JSON 数组，含 {anchor, level} 用于章节导航）

**ArtifactShare** — 分享链接，包含访问控制：
- `share_id`（shr_*）、`max_accesses`、`access_count`、`expires_at`、`is_revoked`

**ArtifactFolder** — 层级式产物组织

**ArtifactTag** — 标签，通过 `artifact_tag_map` 实现多对多

**ArtifactEvent** — 产物变更审计日志

## 安全

- **Fail-closed 认证**：未配置 API Key 时拒绝请求，除非 `allow_no_auth=True`
- **乐观锁**：通过 `expected_content_hash` 检测并发更新
- **路径穿越防护**：导出路径经过清洗
- **单租户边界**：引擎绑定 `127.0.0.1`，以单一共享 `X-API-Key` 认证，**无逐用户身份**——共享同一 Key 的所有调用方视为同一可信主体。**不要**将端口暴露到主机之外。多租户部署须在引擎前置认证代理，由其注入可信的 `caller_user_id`。
- **IDOR 防护 (v0.5.0)**：当 RPC 参数中传入 `caller_user_id` 时，写操作与 `artifact.get` 强制校验归属。若设置了 `caller_user_id` 且产物有 `owner_user_id`，二者必须一致，否则抛出 `PermissionError`（`-32006`，HTTP `403`）并拒绝操作。当省略 `caller_user_id`（单租户默认）或产物未设置归属时，跳过校验以保持向后兼容。覆盖方法：`artifact.get`、`artifact.get_content`、`artifact.update`、`artifact.patch`、`artifact.delete`、`artifact.version_rollback`。归属在创建时通过 `artifact.create` 的可选参数 `owner_user_id` / `ownership_type`（`free`/`project`/`cowork`）设定。
- **share_id 格式校验（LOW-1）**：公开端点 `GET /api/v1/share/{share_id}` 在任何 DB 查询前先拒绝格式非法的 share_id（`shr_<12>` 格式），返回 `400`——省一次 DB 往返且不泄露分享存在性。
- **CSP nonce，去 `unsafe-inline`（LOW-5）**：渲染的分享 HTML 每次渲染签发一次性随机 `style-src 'nonce-<random>'`，替代 `style-src 'unsafe-inline'`；CSP 头与每个 `<style>` 标签共用同一 nonce，收紧分享预览的 XSS 攻击面。
- **日志注入防护（LOW-3）**：全局 `LogSanitizerFilter` 剥除日志消息与 `%s` 参数中的 CR/LF，使含换行的用户输入（如产物名）无法伪造假日志行（CWE-117）。

## 备份与恢复 (v0.4.2)

守护进程以 SQLite **WAL** 模式运行。后台线程周期性执行 `PASSIVE` checkpoint（默认每 300 秒），控制 `-wal` 文件增长；`close()` 时执行最终 `TRUNCATE` checkpoint，确保停机后 `meta.db` 自成一体、无残留 WAL 帧。

**在线备份** —— 守护进程运行时使用 `scripts/backup.sh`（不锁库，WAL 一致性快照）：

```bash
# 默认：~/.fusion/artifacts -> ~/.fusion/artifacts-backup-<时间戳>
./scripts/backup.sh

# 指定目标
./scripts/backup.sh /var/backups/artifacts-20260826

# 覆盖源 storage root
STORAGE_ROOT=/data/artifacts ./scripts/backup.sh /backup
```

脚本通过 `sqlite3 .backup` 对 `meta.db` 做在线一致性快照（不阻塞读写），并用 rsync 增量复制 `content/`。需 PATH 中有 `sqlite3` 与 `rsync`。

**恢复** —— 停止守护进程后，将快照 `meta.db` 与 `content/` 拷回 storage root：

```bash
./start.sh stop
rsync -a /var/backups/artifacts-20260826/meta.db ~/.fusion/artifacts/
rsync -a /var/backups/artifacts-20260826/content/ ~/.fusion/artifacts/content/
./start.sh start
```

**配置** —— 通过 `wal_checkpoint_interval`（秒；`0` 禁用后台线程，依赖 SQLite 默认 1000 页自动 checkpoint）调整 checkpoint 间隔：

```yaml
storage:
  wal_checkpoint_interval: 300   # env: FUSION_ARTIFACTS_WAL_CHECKPOINT_INTERVAL
```

**metadata 索引 (v0.5.0)** —— `metadata_indexed_keys` 列出高频 metadata 过滤字段名。对每个 key 建 `json_extract(metadata, '$.<key>')` 表达式索引，使 `metadata_filter` 命中索引而非全表扫。key 须为安全标识符（字母/下划线/数字），非法值被丢弃。留空=不建索引（向后兼容默认）。

```yaml
storage:
  metadata_indexed_keys: ["language", "framework"]
```

**游标分页 (v0.5.0)** —— `artifact.list_all` 接受可选 `cursor`（不透明，响应中以 `next_cursor` 返回）。配合 `updated_at` 或 `created_at` 排序时，引擎用 `WHERE (sort_col, id) < (cursor)` 游标查询替代 `OFFSET`，避免深分页扫+丢行的开销。其他排序或非法游标回退 OFFSET 分页。

**增量 token 计数 (v0.5.0)** —— `auto_compact` 与 `patch_artifact` 避免对大内容重复全量编码：
- 压缩器截断循环对每行 token 数只计一次，用前缀和遍历，每个 section 边界 O(1) 判定，不再每次重新拼接+全量编码（原先 O(n²)）。中间"是否已达预算"的判断先用廉价 `estimate_tokens` 估算门控，仅对候选结果调用精确编码器。
- `patch_artifact` 复用已持久化的 `version.token_count` 作为新旧内容 token 数，不再重新计数（3 次编码 → 1 次）。
- `auto_compact` 通过 `asyncio.to_thread` 把压缩+计数卸出事件循环，1MB+ 内容不阻塞其他请求。

**内容分块读写 (v0.5.0)** —— 大版本内容（>10KB，落盘存储）以 1MB 分块读写，替代原先一次性 `write_text`/`read_text` 全量加载字符串。无论内容多大，单次 I/O 峰值内存被约束在分块大小，避免 64 并发 10MB 请求下的 1.9–2.5GB OOM 峰值。分块写入遇到磁盘满（ENOSPC）映射为 `ResourceLimitError` 并清理半成品文件。

**SSE 事件体积上限 (v0.5.0)** —— `sse.max_event_bytes` 限制单个 SSE 事件序列化后字节数（默认 256KB）。超限事件被丢弃并记日志，不写入流，防单个大 payload 阻塞连接线程或撑爆客户端缓冲。`0` 禁用上限（向后兼容）。env 覆盖：`FUSION_ARTIFACTS_SSE_MAX_EVENT_BYTES`。

## 配置

```yaml
# default_config.yaml
server:
  host: "127.0.0.1"
  port: 11451

storage:
  root: "~/.fusion/artifacts"
  db_name: "meta.db"
  small_content_limit: 10240

thresholds:
  auto_create_lines: 30
  auto_create_chars: 1500

artifact:
  id_prefix: "art_"

security:
  allow_no_auth: false
  recycle_retention_days: 7

sse:
  heartbeat_interval: 30
  max_lifetime: 3600        # v0.4.2：单 SSE 连接最大存活秒；0=不限。到期服务端关流（发 __max_lifetime__）促客户端重连，防僵尸长连接占线程
  max_event_bytes: 262144   # v0.5.0：单个 SSE 事件序列化后最大字节；超限丢弃+告警。0=不限
  max_connections: 16       # v0.5.0：SSE 独立并发上限（与 server.max_workers 分离）。SSE 握手时释放 RPC worker 槽、占用此专用信号量；超限 SSE 返回 503。0=回退旧行为（SSE 继续占 worker 槽，不设独立上限，不推荐）
```

**环境变量 (v0.5.5)** —— env 覆盖文件配置（优先级最高，仅次于 CLI 参数）。契约名见 `architecture/config-conventions.md` §1，经 `fusion_core.config` 单点解析（仓内回退路径行为一致）：

- `FUSION_ARTIFACTS_PORT` —— 监听端口（非法值告警并保留 YAML 值）
- `FUSION_ARTIFACTS_DATA_DIR` —— 存储根目录，展开 `~`；与废弃别名 `FUSION_ARTIFACTS_STORAGE_ROOT` 同时设置时优先（仅设别名时打废弃告警）
- `FUSION_ARTIFACTS_CONFIG` —— 用户配置 YAML 路径（默认 `~/.fusion/artifacts/config.yaml`）
- `FUSION_ARTIFACTS_HOST`、`FUSION_ARTIFACTS_API_KEY`，以及逐字段运维覆盖（`FUSION_ARTIFACTS_MAX_WORKERS`、`FUSION_ARTIFACTS_RATE_LIMIT_RPS`、`FUSION_ARTIFACTS_SSE_*`、`FUSION_ARTIFACTS_TRACING_*` 等）

完整带注释参考见 `config.example.yaml`。env 优先级：契约变量（`PORT`/`DATA_DIR`）在 legacy 变量之后应用，即 `DATA_DIR` > `STORAGE_ROOT` > YAML。

**进程标题 (v0.5.5)** —— 守护进程启动时把进程标题设为 `fusion-artifacts-engine serve :<端口>`，`ps` / 活动监视器显示产品名而非裸 `Python`。依赖 `setproctitle`（`pip install 'fusion-artifacts-engine[proc]'`，已含于 `[all]`）；未安装时静默跳过重命名，守护进程行为不变。`start.sh` 用 PID 文件而非进程名跟踪守护进程，重命名不影响 start/stop/status。

**端口注册自检 (v0.5.6, #72)** —— `start.sh start` 启动前校验即将监听的端口（`FUSION_ARTIFACTS_PORT`，默认 11451）已在 `architecture/port-registry.yaml`（monorepo 端口唯一事实源）中为 `fusion-artifacts-engine` 注册，落实 Config Phase 3.3 register-then-start。行为：

- 服务条目下找不到该端口 → **拒绝启动**（exit 1），报错指明端口与 registry 路径
- registry 文件缺失 → 仅告警并继续（独立部署机器上没有 workspace 文档属正常）
- `FUSION_SKIP_REGISTRY_CHECK=1` → 告警并绕过检查（隔离端口测试的逃生门）
- `FUSION_REGISTRY=/path/to/registry.yaml` → 指向备用 registry 副本（默认 `~/fusion/architecture/port-registry.yaml`）

**SSE 线程隔离 (v0.5.0)** —— `sse.max_connections` 把 SSE 长连接与 RPC worker 线程池分离。此前每个 SSE 连接在其整个生命周期内独占一个 `server_max_workers` 槽，64 个 SSE 客户端即占满全部 64 个 RPC worker 线程，导致所有新 RPC 请求被 `503` 拒绝。现在 SSE 握手从专用 `_sse_sem`（容量 `max_connections`，默认 16）取槽，并**释放**归还 RPC worker 槽，故无论多少 SSE 客户端在线，RPC 始终可用。客户端断开经非阻塞 socket 探活在约 1 秒内检测（不再等到下一次心跳——默认 30s 的心跳间隔会延迟槽归还，使高频连断客户端耗尽上限）。`max_connections=0` 回退旧的单池行为。env 覆盖：`FUSION_ARTIFACTS_SSE_MAX_CONNECTIONS`。

**RPC handler 线程卸载 (v0.5.0)** —— 此前异步 RPC handler 直接调用同步 `engine`/`storage` 方法（`self.engine.get_artifact`、`self.engine.storage.list_artifacts` …），每次调用都在单事件循环上执行，命中 SQLite 或文件系统时阻塞所有其他请求。现在 `rpc/methods.py` 中每个同步 storage/engine 调用都经 `await asyncio.to_thread(...)` 在默认 ThreadPoolExecutor 上运行，事件循环只做调度——sqlite/文件 I/O 不再阻塞它。`_publish` 改为 async（其 kind 回查读也卸载），SSE 事件发射不再阻塞循环。异步 engine 方法（`create_artifact`、`update_artifact` …）本就非阻塞，直接 await。由 `tests/test_p2_2_to_thread_offload.py` 验证（读/写卸载 + worker 线程执行 + 异步 publish）。

**OTel 分布式追踪 (v0.5.0)** —— 可选 OpenTelemetry 集成，发出 `rpc.server.duration`（每次 dispatch，属性 `rpc_method`）与 `db.storage.duration`（每次 storage 操作，属性 `db_operation`）span，使 RPC → SQLite 的因果链端到端可观测。**默认关闭** —— 本中间件是 local-first 单租户守护进程，OTel 是可选依赖而非硬依赖。三种状态：

- 未安装 `opentelemetry-api`/`opentelemetry-sdk` → `tracing.span`/`traced` 纯 no-op（零开销、零 import 错误）。安装：`pip install 'fusion-artifacts-engine[otel]'`。
- 已装但 `tracing.enabled: false`（默认）→ no-op tracer。
- 已装且 `tracing.enabled: true` → 真 tracer。默认导出器 `ConsoleSpanExporter`（本地单节点足够）。接 collector 后端时设 `OTEL_EXPORTER_OTLP_ENDPOINT`，OTel SDK 自动切 OTLP——无需改代码。

配置（`default_config.yaml`，可经 `~/.fusion/artifacts/config.yaml` 或 env `FUSION_ARTIFACTS_TRACING_ENABLED` / `FUSION_ARTIFACTS_TRACING_SERVICE_NAME` 覆盖）：

```yaml
tracing:
  enabled: false                 # 默认关；置 true 发 span
  service_name: "fusion-artifacts-engine"
```

`configure_tracing()` 启动时调一次；`shutdown()` 在优雅退出时 flush span processor。OTel context 经 contextvars 跨 `asyncio.to_thread` 传播，故即便 storage 调用被卸载（P2-2），span 仍正确嵌套。由 `tests/test_p2_5_otel_tracing.py` 验证（no-op 路径 + 启用后 rpc/db span + 错误 span 状态 + 异常传播 + 装饰器写路径 span）。

## 架构

```
产品层: Fusion Code (tool_use) | Fusion Studio (GUI)
---------------------------------------------------------
中间件: Artifacts Engine (Python 守护进程, JSON-RPC 2.0 + REST /api/v1 + SSE)
  engine.py (领域核心, 委托给各模块)
    ├─ share.py         ShareManager — 分享访问控制 + R2 访问缓冲
    ├─ token_budget.py  context_budget / check_safety / inject
    ├─ section_index.py 段落边界 + patch（替换/删除段落）
    ├─ render.py        分享 HTML 渲染（lxml Cleaner + 权限页脚）
    ├─ gateway_client.py shell manifest 自助注册 + fm- service key 生命周期
    ├─ ipc_consumer.py  fusion-design / fusion-office save_artifact file-IPC 监听
    ├─ office_ingest.py office (docx/xlsx/pptx) → 分段 markdown 解析 + 写回
    └─ auto_identifier.py should_create_artifact（阈值 + 可渲染类型）
---------------------------------------------------------
存储层: SQLite (WAL) + 文件系统
```

## React 渲染层 (v0.5.3, issue #63)

`client/` 提供 `@fusion/artifacts-visual` —— Socratic DSL v3.0 可视化引擎的 React 渲染层（k12-train-model PRD A8），与
`fusion_artifacts_engine/visual_primitives/` 下的 Python 编译器一一对应：

- **8 个可视化基元组件**（`src/primitives/`）：`ArrayGrid`、`TapeDiagram`、
  `Geometry2D`、`Isometric3D`、`TrackTimeline`、`BucketDivider`、
  `DataChart`、`FlowCard`——纯 SVG 实现、零依赖（服务端 `isometric_3d` 用
  Three.js、`data_chart` 用 Chart.js（CDN）；React 层均以原生 SVG 绘制，
  SSR 安全且无第三方依赖）。
- **`VisualEngineDispatcher`** —— 4 级兜底链：主组件（`meta.visual_type`）→
  `meta.fallback_type` → `TapeDiagram` → `FlowCard`，每级由 `ErrorBoundary`
  包裹，最终兜底静态错误卡片（100% 渲染保证，对应
  `visual_dispatcher.py` + `visual_error_boundary.py`）。
- **`useVisualStream`** —— 通过 `fetch` + `ReadableStream` 消费有限 SSE 流
  `GET /api/v1/render-visual/stream`（可用请求头 `X-API-Key` 鉴权；
  `EventSource` 无法自定义请求头），解析 `render_step` /
  `render_final` / `render_error` 事件。
- **`VisualStage`** —— 顶层组件：本地模式（`dsl` + `progress`）与流式模式
  （`rawText` / `dslJson` → SSE）。

```tsx
import { VisualStage } from "@fusion/artifacts-visual";

// 本地模式：DSL + progress，客户端跑 4 级兜底链
<VisualStage dsl={dsl} progress={0.5} />

// 流式模式：原始模型输出，服务端解析并按 pipeline step 流式渲染
<VisualStage rawText={modelOutput} baseUrl="http://127.0.0.1:11451" apiKey={key} />
```

测试：`cd client && bun install && bun test`（16 个用例）；类型检查：
`bunx tsc --noEmit`。


## Web Shell 集成 (v0.6.0, issue #75)

守护进程启动时向 fusion-gateway 自助注册为 web-shell 模块，📦 **Artifacts** 菜单即出现在统一 Web Shell（`http://127.0.0.1:11432`），网关侧零配置改动。

```yaml
# ~/.fusion/artifacts/config.yaml
security:
  api_key: "<强随机key>"       # 直连调用方凭据（fusion-studio / fusion-code）
gateway:
  enabled: true
  url: "http://127.0.0.1:11432"
  module_id: "fusion-artifacts"
  admin_key: "<网关 master/admin key>"  # 仅首次引导
  key_file: ""                 # 默认 <storage_root>/gateway_service_key（权限 600）
  heartbeat_interval: 15       # 须小于网关 heartbeat_timeout（默认 30s）
```

- **自助注册**：启动时 POST shell manifest 到 `POST /api/v1/shell/manifests`（入口 `/shell/fusion-artifacts/`、健康检查 `/healthz`、upstream `http://127.0.0.1:11451`）。注册体**不带 `api_key`**，网关据此签发 `fm-fusion-artifacts-<hex>` service key 并一次性返回明文（`raw_key`）。首次引导用 `gateway.admin_key`，之后用已存 service key 完成再注册。
- **Service key 持久化** (#82)：`raw_key` 原子写入 `gateway.key_file`（默认 `<storage_root>/gateway_service_key`，权限 600）。心跳只用它、不再用 admin key — 稳态下无 admin 面调用，日志为平稳心跳节奏。
- **心跳**：后台线程每 15s POST `…/shell/manifests/fusion-artifacts/heartbeat`。`404 manifest_unknown`（网关重启丢 store）或 `403 heartbeat_forbidden`（无匹配 service key 记录）触发一次再注册，网关签发新 key 并持久化继续使用。再注册限频 5 分钟一次，被撤销的 key 不会造成 15s 循环。
- **代理认证**：网关 shell 代理剥调用方凭证，将 `/shell/fusion-artifacts/<rest>` 转发到 `upstream/<rest>`，并注入 `Authorization: Bearer <fm- service key>`。引擎 `_is_authed` 同时接受配置的 `api_key`（X-API-Key / Bearer）与该 service key（Bearer），符合网关 #294 契约（模块须校验签发 key）。
- **Key 漂移自愈 (v0.7.7, #104)**：网关心跳面与再注册面都会在 `KeyRotationGrace`（默认 24h）内接受"上一把" service key——引擎持陈旧 key 时心跳仍 200，而数据面（代理注入当前 key）已被拒，表现为 shell 模块 `-32600 Unauthorized` 最长持续一个 grace 窗口。心跳循环现内置漂移探测（每 10 分钟，独立冷却限频）：幂等 service-key 再注册一次，比对响应 `key_id` 与本地基线（`<key文件>.keyid` 旁路文件）；不一致即引擎持被轮换旧 key，改用 admin key 再注册触发网关轮换（#460）拿新明文，漂移分钟级闭合而非等一个 grace 窗口。升级后首次探测只落盘基线、不轮换。
- **心跳 stale 信号快速通道 (v0.7.8, #110)**：网关 PR #485 在心跳面直接暴露同一漂移——200 响应携带 `X-Fusion-Key-State: stale` 即心跳命中了 grace 窗口内的被轮换旧 key。引擎读取该头后立即 admin 再注册（受冷却窗口约束防轮换抖动风暴），检测延迟从最长一个 grace 窗口（或 10 分钟探测）压缩到轮换后首个心跳。无该头的旧网关行为完全不变。
- 注册/心跳失败**不影响服务**：网关宕机时引擎照常工作。

## Web 管理界面 (v0.6.0, issue #76; v0.7.3 shell 规范对齐; v0.7.4 新建框; v0.7.5 编辑器 + AI; v0.7.6 svg/mermaid)

内置 Web GUI（`webui/`，Vite + React 18 + Tailwind v4），由守护进程自身从 `fusion_artifacts_engine/webui_dist/` 静态服务 — 同源访问 `http://127.0.0.1:11451/`，或经 shell 代理 `/shell/fusion-artifacts/`。内核零改动：GUI 只调用既有 JSON-RPC 方法。

- **库视图**（v0.7.3 重构；v0.7.4 新建框）— claude.ai 式时间分段（今天 / 昨天 / 本周内 / 更早）替代 v0.6.3 的按会话分组（原始 session id 不可读且把网格切碎）；分段控件式类型标签页（全部 / HTML 应用 / 文档 / 图表 / 代码）带计数、产物/版本统计头；工具条一行放搜索（名称+摘要）、排序（更新/创建/名称 — 名称排序退化为平铺）与回收站 chip（展开面板 + 恢复）。网格上方三个新建框 — 新建文档（markdown 起始模板）、新建 PPT（自包含 HTML 幻灯，键盘/点击翻页）、新建设计（JSON 画布）— 点击经 `artifact.create` 创建（会话 `webui-created`）并打开详情；模板名跟随 shell 语言。骨架屏加载态、带引导文案的空态。卡片带实时预览缩略图（html/react/svg 用免脚本沙箱 iframe，markdown 渲染预览，JSON/data 载荷显示类型图标，其余显示文本片段 — 滚动时懒加载并缓存）、类型着色 chip、星标、来源归属（`source_module` → `metadata.source` → 会话）、分享/remix 徽标、滚动摘要摘录。
- **详情视图** — 三态预览：HTML/React 在沙箱 iframe 中渲染（`sandbox="allow-scripts allow-forms allow-popups"`，blob URL — 不内联回显产物字节）、markdown 经 `marked` 渲染、代码/数据以文本展示；版本时间线支持对比（统一 diff、着色）与一键回滚；引用会话反向查询（来自持久化事件）；分享创建/撤销/复制链接。恢复/remix 确认使用应用内弹窗（不用原生 `confirm`，规范 S6）。
- **内容编辑器**（v0.7.5, issue #96）— 编辑按钮对全部类型（markdown/html/code/data）打开代码模式 textarea——v0.7.4 的 PPT/设计新建框产物也因此可编辑（issue #98）；保存走 `artifact.update` + `expected_content_hash` 乐观锁（`-32002` 冲突显式提示"内容已被其他会话修改"，绝不静默覆盖），落为新版本 `source=manual`。
- **AI 生成与迭代**（v0.7.5, issue #97）— 新增 `ai.generate` / `ai.list_models` RPC：服务端薄代理到 fusion-mlx 的 OpenAI 兼容 `/v1/chat/completions`（免 CORS，走引擎鉴权）。配置段 `ai`（`base_url` 默认 `http://127.0.0.1:11434`、`model` 空=取 `/v1/models` 第一个、`timeout`、`api_key`）。GUI 两个入口：详情页"AI 修改"卡片（提示词 → 模型重写全文 → 新版本 `source=ai_generation`，模型下拉来自 `ai.list_models`）和库页"AI 生成"框（提示词 + 类型选择 → 生成 markdown/html/code/data → 建产物并打开）。模型输出客户端去代码围栏；建议部署时用 `ai.model` 钉死对话模型（自动选取可能拿到图像模型）。
- **多模态图像 → 产物**（v0.7.23, issue #142）— 新增 `artifact.create_from_image` RPC：接受图像（`data:image/...` URL、裸 base64、`http(s)` URL、或相对引擎进程 CWD 解析的本地路径），经 OpenAI image_url content parts 送 fusion-mlx VLM（配置 `ai.vlm_model`，默认 `mlx-community/Qwen2.5-VL-7B-Instruct-4bit`），创建 markdown 产物（VLM 输出含 ```mermaid 代码块时类型为 `mermaid`）。支持 `idempotency_key` 重放去重（与 `artifact.create` 共用），发布 `artifact.created`，返回值带 `vlm.model` / `vlm.text_chars`。VLM 失败映射为 `-32004` 业务错误并内联原因；路径形状但文件不存在的图像会得到明确的 "local image file not found" 提示（相对引擎 CWD 而非调用方）。 解码后图像大小受 `ai.vlm_max_image_bytes` 上限约束（默认 5MB，v0.7.25 issue #154），所有输入分支超限均报 `-32004`。`ai.vlm_model` 为空时的回退是硬编码的 Qwen2.5-VL 常量——你的推理栈上未必存在该模型，生产环境建议显式钉死。回归：fusion-eval 5 个 `artifacts-a31..a35-vision-*` 任务（颜色 / data URL / OCR / 图表→mermaid / 幂等重放）打活栈。

- **Shell 集成**（v0.7.3，`fusion-web-ui-spec-1015` S7/S8/S9）— 经 `/shell/` 代理访问（或 `?embedded=1`）时隐藏模块自有顶部导航并跟随宿主 Shell：主题取 `fusion.shell.theme` + `fusion:theme` 事件，语言取 `fusion.shell.lang` + `fusion:lang` 事件（`@fusion/web-sdk` 就绪前以同源 storage 桥接过渡）。独立运行保留本地切换按钮。视觉语言对齐规范：`rounded-lg` 卡片 / `rounded-md` 控件、平面用边框不用阴影、Lucide 图标 16/20/24 三档、间距 4 的倍数、暗色默认。
- **RPC 全量接入**（v0.7.12，issue #116）— GUI 消费的 JSON-RPC 方法从 16 个扩展到约 35 个，补齐 2026-11-04 跨项目审计发现的 Web 面缺口：
  - **文件夹** — 工具栏过滤（全部/未归档/按文件夹，服务端 `filters.folder_id`）、管理面板（新建/内联重命名/删除，删除走应用内 Modal、产物保留）、详情视图移动产物（`artifact.move_to_folder`）。
  - **标签与置顶** — 标签过滤（`filters.tag_id`）、只看置顶（`filters.is_pinned`）、卡片收藏/置顶切换（`artifact.star` / `artifact.pin`）、详情标签编辑（`artifact.add_tag` / `remove_tag` / `list_artifact_tags`）。
  - **快照** — 详情视图快照时间线（`artifact.create_snapshot` / `list_snapshots`），带备注、一键恢复到快照（回滚走确认 Modal）。
  - **生命周期** — 内联重命名（`artifact.rename`）、创建副本（`artifact.duplicate`）、归档到项目知识库（`artifact.move_to_project_kb`）。
  - **代码交换** — 库页"导入代码"卡片（`artifact.import_code`，语言自动识别或手动指定）、导出（`artifact.export_code`，复制到剪贴板）。
  - **维护** — 回收站彻底清空（`artifact.purge_expired`）、按 token 预算自动压缩（`artifact.auto_compact`，显示压缩前后 token）、安全检查（`artifact.check_safety`）、按来源浏览（`artifact.list_by_source`）。
  - 刻意不接入：`artifact.inject` / `artifact.interact`（已退役占位，恒返回 `-32005`）、`artifact.export_session`（服务端 `output_dir` 必须位于存储根下，非浏览器场景）、引擎内部读写 API（`artifact.toc` / `view` / `watch` / `sync` / `patch` / `load` / `context.budget` / `render.visual`）。
- 静态服务加固：入口页 `no-store` + 严格 CSP（`frame-ancestors` 允许网关源以便 iframe 嵌入）、hash 文件名资源 `immutable`、路径穿越拒绝、dist 缺失时降级 404 不影响 RPC。

```bash
# 修改 webui/ 后重新构建
cd webui && bun install && bun run build   # 产物 → fusion_artifacts_engine/webui_dist/
```

构建产物作为 package-data 提交入库（CI 测试 `test_webui_real_dist_shipped` 缺失即失败）。

## 分享权限与 Remix (v0.6.0, issue #77)

对标 claude.ai Artifacts 的 remix + 分享，半径限定内网：

- **分享权限三态** — `artifact.create_share` 接受 `permission: "view" | "remix"`（默认 `view` 只读）。对已分享产物重复 create_share **在同一链接上 upsert 权限** — 改动下次打开即生效。公开端点 `GET /api/v1/share/{share_id}` 返回 `permission`；过期/撤销/耗尽的链接返回明确的 `410 Gone` 状态。
- **Remix 血统** — `artifact.remix` 将当前版本复制为独立新产物并记录 `parent_artifact_id`。`artifacts.parent_artifact_id` 与 `artifact_shares.permission` 两列由幂等迁移补齐。GUI 卡片显示 remix 徽标、详情头部显示 "remix 自 `<父产物>`" 血统链接、Remix 按钮创建后直达新副本。
- **[就此产物继续对话]** — GUI 详情页链接到 `/shell/fusion-cowork/?artifact_ref=<artifact_id>`（~30 token 轻量引用；fusion-cowork 侧消费该引用，跨仓跟进）。

```json
{"jsonrpc": "2.0", "id": 1, "method": "artifact.create_share",
 "params": {"artifact_id": "art_x", "permission": "remix", "expires_at": "2026-11-09T00:00:00+08:00"}}
{"jsonrpc": "2.0", "id": 2, "method": "artifact.remix", "params": {"artifact_id": "art_x"}}
```

## 公开分享页 (v0.6.1, issue #83)

分享链接不再是一个 JSON 端点，而是渲染后的只读页面：

- **`GET /s/<share_id>`** — 无鉴权公开页（走公开限流桶）。markdown/HTML/SVG/data 内容经既有净化管道渲染（lxml Cleaner + 单次 nonce CSP），接收方看到的是产物本身，而不是 `{"status":"ok",...}`。
- **权限感知**：`view` 分享只读渲染；`remix` 分享在同一页面追加 **Remix 到我的库** 按钮，深链到 shell 路由 `#/s/<share_id>?remix=1` — shell 先引导登录，登录后 GUI 将分享 remix 进查看者库，保留 `parent_artifact_id` 血统。
- **过期/撤销/耗尽**链接渲染干净的失效页并返回 `410 Gone`；未知 id 返回 `404`；两种情况都不会输出产物正文。
- **链接生成**：`artifact.create_share` 新增返回 `share_url`（`<share.public_base_url>/s/<share_id>`），GUI 复制按钮直接使用。`GET /api/v1/share-base`（需鉴权）暴露配置的 base 供客户端拼接。`share.public_base_url` 默认 `http://<server.host>:<server.port>` — 反向代理或对外域名部署时显式设置。
- **v0.6.2 加固 (#86)**：nonce CSP meta 收敛到页面 wrapper 单点注入，`data` 与代码兜底分支同样携带（此前仅 html/markdown/svg 有）；`share-base` 获取失败时 GUI 复制回退为同源 `/s/<id>` 页面路由，不再暴露 `/api/v1/share/` 原始 JSON 端点；登录态 remix 深链由 `tests/test_remix_deep_link_e2e.py`（页面 → 公开分享 JSON → 鉴权 remix 血统）加真实浏览器过 shell 会话门全流程覆盖。

## fusion-design 保存到产物 IPC (v0.6.1, issue #84)

引擎消费 fusion-design **[保存到产物]** 按钮产生的冻结 file-IPC 契约（`fd-ecosystem EcosystemLink::send`；上游 dahai80/fusion-design#33）：

- **监听目录**：`<FUSION_DESIGN_DATA_DIR 或 ~/.fusion-design>/fusion-artifacts-engine/*.json`（可用 `ipc.design_dir` 覆盖；轮询间隔 `ipc.poll_interval`，默认 3s）。
- **消息**：`{"target":{"Custom":"fusion-artifacts-engine"},"action":"save_artifact","payload":{"source":"fusion-design","title":...,"session":...,"version":...,"document":"<PenDocument JSON>"}}`。
- **入库**：每个设计 `session` 归并为一个产物（`session_id=ext_fusion-design_<session>`、类型 `data`、`source_module=fusion-design`、metadata `design_session`/`design_version`）。更高 `version` 追加新版本；相同或更低版本跳过（重启幂等）。库卡片来源显示 **Design**。
- **文件生命周期**：处理成功移入 `.processed/`；无法解析的消息重试 3 次后移入 `.failed/`；超 8MB 直接拒绝到 `.failed/`。重启不会重复摄入。
- 关闭：`ipc.enabled: false`（或 `FUSION_ARTIFACTS_IPC_ENABLED=false`）。

## fusion-office 文件摄取与写回 (v0.7.0)

引擎通过与设计集成相同的 file-IPC 模式消费 fusion-office 的办公文档，把二进制转为长上下文友好的 markdown——并在 patch 后把内容写回为再生的 office 文件：

- **读路径（摄取）**：监听目录 `<FUSION_OFFICE_DATA_DIR 或 ~/.fusion-office>/fusion-artifacts-engine/*.json`（可用 `ipc.office_dir` 覆盖；同一 `ipc.poll_interval`）。消息契约：`{"target":{"Custom":"fusion-artifacts-engine"},"action":"save_artifact","payload":{"source":"fusion-office","title":...,"session":...,"version":...,"file_path":"<.docx/.xlsx/.pptx 绝对路径>"}}`——office 二进制按路径引用，绝不内联进 JSON。
- **解析**：`docx`（段落、`Heading N` 样式 → markdown `#`*(N+1)、表格 → 管道行），`xlsx`（每个工作表 → `## <表名>` + markdown 表格，首行作表头，单表上限 500 行/64 列并附截断说明，空表渲染 `(empty sheet)`），`pptx`（`## Slide N` + 文本 run）。不支持的后缀将消息打入 `.failed/`。
- **段落寻址免费获得**：内容是带 `#` 标题的 markdown，既有 `section_index` 管道直接可寻址（docx=标题、xlsx=工作表、pptx=页）——patch/预算/引用流程零改动。
- **幂等**：每个 office `session` 归并为一个产物（`session_id=ext_fusion-office_<session>`、类型 `markdown`、`source_module=fusion-office`、metadata `office_format`/`office_session`/`office_version`/`office_source_path`/`office_stats`）。更高版本追加；相同或更低跳过。库卡片来源显示 **Office**。
- **写回**：对 office 来源产物执行 `artifact.update` 或 `artifact.patch` 后，引擎把 patch 后的 markdown 重新生成为 office 二进制（`markdown_to_docx` / `markdown_to_xlsx` / `markdown_to_pptx`（v0.7.17，issue #128——标题→页标题、段落→正文占位符、表格→pptx 表格；fusion-office office-api 尚无 `/v1/pptx/write` 端点，故进程内 python-pptx 生成），单元格还原数值类型），导出到 `<office_dir>/.outbox/<artifact_id>_v<N>.<fmt>` 由 fusion-office 取走。**引擎永不覆写用户原始文件。** 写回失败仅记日志，绝不影响 RPC 结果。
- **配置**（`ipc` 段）：`office_enabled: true`、`office_dir: ""`（空 = 派生默认）。环境变量覆盖：`FUSION_ARTIFACTS_IPC_OFFICE_ENABLED`、`FUSION_ARTIFACTS_IPC_OFFICE_DIR`。

```json
{"jsonrpc": "2.0", "id": 1, "method": "artifact.patch",
 "params": {"artifact_id": "art_x", "operation": "replace_section",
            "anchor": "Findings", "content": "### Findings\n\npatched body"}}
# → .outbox/art_x_v2.docx 携带 patch 后段落重新生成
```

## 长上下文读路径与分层压缩 (v0.7.1, issues #90/#91)

叠加在既有 compactor（保留为最后兜底）之上的两层长上下文机制：

**读路径 (#90)**——消费者不再只有 ~30 token 引用和全文 `get` 两个选择：

- **`artifact.toc`**——按版本的结构化目录：`{anchor, level, start_line, end_line, lines, chars, tokens}`（行号 1-based，markdown 标题 / code 定义）。按 `(artifact_id, version)` 缓存（LRU 128）——新版本=新 key，失效自动完成。
- **`artifact.view`**——分块读：`section`（只返回命中 section 正文 + `start_line`/`end_line`/总量）或 `offset`+`limit` 行区间（带 `total_lines`/`total_bytes`/`truncated` 供翻页）。O(section) 而非 O(artifact)——多 MB 产物一次读只花一个 section 的字节。越界 offset 返回空 chunk 带总量；缺 section 抛 `-32001`。

```json
{"jsonrpc": "2.0", "id": 1, "method": "artifact.toc", "params": {"artifact_id": "art_x"}}
{"jsonrpc": "2.0", "id": 2, "method": "artifact.view", "params": {"artifact_id": "art_x", "section": "Findings"}}
{"jsonrpc": "2.0", "id": 3, "method": "artifact.view", "params": {"artifact_id": "art_x", "offset": 40, "limit": 80}}
```

消费者契约（cowork/design/code）：提示词组装携带 ref + TOC，按需经 `artifact.view` 加载分块，不再全文 `artifact.get`。

**分层压缩 (#91)**——每次 `artifact.update`/`artifact.patch` 后的后台任务（绝不阻塞 RPC 响应；失败只记日志）：

- **滚动摘要**：版本数达 `long_context.summary_threshold`（默认 5）后，引擎调 fusion-mlx（`/v1/chat/completions`，≤120 词）对版本变更摘要生成滚动 changelog，写回 `artifact.summary`（后续所有 `ref_text` 自动携带），并盖 `metadata.summary_version` 按版本幂等。阈值 `0` 禁用。
- **RAG 归档**：新版本取代当前版本时，把被取代版本的全文推入 fusion-rag（`POST /bases/{kb}/documents/ingest`，`doc_name=<artifact_id>_v<N>.txt`，metadata `artifact_id`/`artifact_version`/`artifact_type`）。`metadata.archived_versions` 保证每版本只归档一次。fusion-rag 不可达/4xx → 告警日志，版本创建不受影响。旧版本可查：`POST /bases/fusion-artifacts/search` 按 `artifact_id` 过滤。
- **配置**（`long_context` 段）：`summary_threshold`（5）、`summary_model`（空 = mlx 默认）、`mlx_url`、`mlx_api_key`（空 = `FUSION_MLX_API_KEY`）、`rag_enabled`（true）、`rag_url`（`http://127.0.0.1:11436/kb`——`/kb` 前缀是 fusion-rag 应用层路由）、`rag_api_key`（空 = `FUSION_RAG_API_KEY`）、`rag_kb_id`（`fusion-artifacts`）。env 覆盖：`FUSION_ARTIFACTS_LC_SUMMARY_THRESHOLD`、`_LC_RAG_ENABLED`、`_LC_MLX_URL`、`_LC_RAG_URL`。

## 产物卡片深链契约 (issue #78)

供 cowork 运行时间线（fusion-cowork#224）与 code 会话流（fusion-code#228）渲染产物引用卡片：

- **卡片数据**：`artifact.get` / `GET /api/v1/artifacts/{id}` 返回全部卡片字段（name、type、kind、current_version、summary、source_module、is_starred）。每次渲染重新拉取，版本变更下次渲染即同步。
- **会话载荷保持轻量引用**：`ref_text` 格式 `[Artifact: <名称> | ID: <id> | Version: v<n> | Type: <类型> | Size: <字节> | Summary: …]`（~30 token，不膨胀内容）。
- **深链**：打开 `http://<shell主机>:11432/shell/fusion-artifacts/#/a/<artifact_id>`（hash 路由直达 AR2 详情视图；支持跨 iframe 调用）。

## 验收缺陷修复 (v0.7.6, issue #100)

2026-11-03 验收发现的 4 个缺陷，端到端修复：

- **SVG / Mermaid 产物类型 (#100-1)** — `artifact.create` 在 handler 层放行 `type=svg|mermaid`，但 pydantic 与 SQLite `CHECK` 约束拒绝写入。三层已对齐：`ArtifactType` Literal、`_TYPE_TO_KIND`（svg→app、mermaid→document）、存储 DDL。旧库启动时自动迁移（`migrate_artifact_type_check` 重建 `artifacts` 表放宽 CHECK，并按捕获的 DDL 原样重建全部索引——幂等，记录在 `applied_migrations`）。GUI 沙箱预览 iframe 渲染两种类型（Mermaid 本地打包 npm 包、在模块上下文渲染为静态 SVG——iframe 内零脚本，CSP 与离线/本地优先均满足），库标签页/类型图块同步支持。
- **事件持久化 (#100-2)** — `artifact.created` / `artifact.updated` / 回滚事件此前只进内存 SSE 总线，`artifact.list_events` 在任何变更后返回空，反向会话查询恒空。`_publish` 现在同时经 `engine.emit_event` 落库（失败不阻断主操作，超限载荷拒绝 `-32003`）。
- **REST 集合创建 + 事件读取 (#100-3)** — `POST /api/v1/artifacts`（集合路径，REST 惯例 create，`201`）成为一等别名；`GET /api/v1/events?artifact_id=` 读回持久化事件（`artifact.list_events` 的 REST 对等，支持分页）。刻意走集合路径——`/api/v1/artifacts/{id}/events` 已是 artifact 级 SSE 流（#55）。
- **版本 id 泄露 (#100-4)** — `ArtifactVersion.id` 是全局 SQLite rowid，外泄即泄露全局版本总量，且别的产物 v1 显示 id=49。该字段已从所有 `model_dump()` 排除；API 一律以 `(artifact_id, version_num)` 复合标识版本。

覆盖测试：`tests/test_acceptance_100.py`（713 用例全绿）。

## 路线图

使 fusion-artifacts-engine 达到 Claude Artifacts 竞争力的重构蓝图（AR = Architecture Refactor）涵盖：

- 与 Claude Artifacts 的竞争力差距矩阵
- 数据模型扩展、新引擎操作（rename/star/pin/duplicate/snapshot/share/recycle/migrate-KB）、SSE 事件总线、REST `/api/v1` 对等、乐观锁
- 4 阶段实施计划（P1-P4）— **所有阶段已实现**

## 运行测试

```bash
source .venv/bin/activate
pytest tests/ -v
```

### 测试覆盖率

```bash
pytest tests/ --cov=fusion_artifacts_engine --cov-report=term-missing
```

当前覆盖率：**92%**，367+ 测试用例。

## 许可证

Apache License 2.0
