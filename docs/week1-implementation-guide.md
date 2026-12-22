# 第 1 周实现详细步骤与复现手册（Milestone 1）

> **对应阶段**：`EquipOps-Agent` 第 1 周（工程脚手架 + 双轨数据库建模 + 造数与故障注入 + HITL 安全层 + 双 `MCPServer` 工具层）  
> **文档目的**：记录本阶段每一处架构决策、文件清单、可复现命令、实测预期输出以及开发过程中真实踩坑修复，方便你从零复现或在面试中展开技术复盘。  
> **总体方案参考**：[PROJECT_PLAN.md](../PROJECT_PLAN.md)

---

## 目录

1. [一、阶段目标与产物总览](#一阶段目标与产物总览)
2. [二、步骤 1：项目骨架、依赖管理与 Docker 基础设施](#二步骤-1项目骨架依赖管理与-docker-基础设施)
3. [三、步骤 2：双轨数据库建模、确定性造数与 6 类故障注入](#三步骤-2双轨数据库建模确定性造数与-6-类故障注入)
4. [四、步骤 3：配置管理、HITL 审批令牌安全层与统一 SSE 协议](#四步骤-3配置管理hitl-审批令牌安全层与统一-sse-协议)
5. [五、步骤 4：实现 `device_ops` MCP Server](#五步骤-4实现-device_ops-mcp-server)
6. [六、步骤 5：实现 `manual_rag` MCP Server（零侵入桥接 `rag-maintenance-qa`）](#六步骤-5实现-manual_rag-mcp-server零侵入桥接-rag-maintenance-qa)
7. [七、步骤 6：全量自动化验收与实测踩坑复盘](#七步骤-6全量自动化验收与实测踩坑复盘)

---

## 一、阶段目标与产物总览

### 1. 前置环境要求

| 工具 | 最低要求 | 本次实测版本 | 说明 |
| :--- | :--- | :--- | :--- |
| Python | `>= 3.11` | `3.13.2` | 建议通过 `uv` 统一管理 `.venv` |
| `uv` | 最新稳定版 | `0.11.21` | 极速依赖解析与虚拟环境管理工具 |
| Git | 任意近期版本 | `2.54.0` | 用于版本管理 |
| Docker / Compose | 可选 | `29.10.1` | 仅启动 PostgreSQL 16 + Redis 7 时需要；本地测试可免 Docker 使用 SQLite |

### 2. 本阶段完成的核心能力

1. **双轨数据库兼容**：同一套 SQLAlchemy 2.0 ORM 同时支持 **PostgreSQL 16**（Docker/生产）与 **SQLite**（免依赖本地开发与自动化测试）。
2. **真实业务语境数据**：12 台设备台账、19 个层级 BOM 节点、608 条遥测时序点、8 条历史维修工单、12 种备件库存（含 `SEAL-RSY-65` 缺货冲突）与 6 条预设故障场景告警，全部严格对应 [`rag-maintenance-qa`](https://github.com/lz6102224-spec/rag-maintenance-qa) 中的 7 份真实工业手册 + 1 份内置样章。
3. **硬隔离 HITL 审批安全层**：高危写操作（创建维修工单）强制验证 HMAC-SHA256 签名的 `approval_token`，防止模型通过提示词注入绕过人工审批直接写库。
4. **两大标准化 `MCPServer`（`mcp>=2.0`）**：`device_ops`（5 个工具）与 `manual_rag`（2 个工具），其中 `manual_rag` 零侵入桥接原 RAG 仓库，并内置 `sample_fallback` 样章检索模式保证克隆即跑。
5. **16 项自动化测试全通过**：覆盖造数幂等性、6 类故障注入、5 个运维服务函数、4 类非法令牌拦截、坐标缓存与两大 MCP Server 工具注册校验。

### 3. 已创建文件清单与职责对照表

| 文件路径 | 核心职责 |
| :--- | :--- |
| `.gitignore` | 忽略 `.venv/`、`.env`、`*.db`、`data/cache/`、`node_modules/` 等本地产物 |
| `.env.example` | 环境变量模板（数据库、Redis、双模型 API、审批密钥、外部 RAG 路径、MCP 端点、Langfuse） |
| `pyproject.toml` | `uv` 依赖清单与 `pytest` 配置（`mcp>=2.0`、`langgraph`、`fastapi`、`sqlalchemy` 等） |
| `docker-compose.yml` | 一键启动 PostgreSQL 16 + Redis 7（预留第 4 周 Langfuse 服务配置） |
| `scripts/init_db.sql` | PostgreSQL 16 建表 DDL 与索引（6 张表） |
| `scripts/fault_scenarios.py` | 6 类工业故障注入场景定义与 `inject_fault_scenario()` 实现 |
| `scripts/seed_data.py` | 确定性幂等造数 CLI（支持 `--database-url` 与 `--reset`） |
| `backend/app/core/config.py` | `Settings(BaseSettings)` 集中加载环境变量与路径解析 |
| `backend/app/core/security.py` | HMAC-SHA256 `approval_token` 签发与验签（防伪造、防篡改、防过期） |
| `backend/app/db/models.py` | 6 张表的可移植 SQLAlchemy 2.0 ORM 模型 |
| `backend/app/db/session.py` | 数据库引擎构建（SQLite 自动开启 `PRAGMA foreign_keys=ON`）、建表与 Session 工厂 |
| `backend/app/schemas/protocol.py` | `Citation`、`DiagnosisReport`、`PendingAction` 及 9 种 SSE 事件 Pydantic 模型 |
| `mcp_servers/device_ops/service.py` | 5 个设备运维与受保护建单的纯业务服务函数（便于单元测试） |
| `mcp_servers/device_ops/server.py` | `equipops-device-ops` `MCPServer` 入口（默认端口 `8002`） |
| `mcp_servers/manual_rag/bbox_locator.py` | 零侵入 PDF 归一化坐标定位器 + SQLite 侧边表 `chunk_bboxes.db` 缓存 |
| `mcp_servers/manual_rag/sample_corpus.py` | 内置 12 条样章切片（贴合 7 份真实手册 + `sv660n.sample` 与真实故障码） |
| `mcp_servers/manual_rag/service.py` | 双轨 RAG 服务（`full_rag` 真实 `doc_id` 前置过滤 / `sample_fallback` 兜底检索） |
| `mcp_servers/manual_rag/server.py` | `equipops-manual-rag` `MCPServer` 入口（默认端口 `8001`） |
| `backend/tests/test_phase1_foundation.py` | Milestone 1 全量 16 项自动化验收测试 |

---

## 二、步骤 1：项目骨架、依赖管理与 Docker 基础设施

### 1. 关键配置要点（`pyproject.toml`）

```toml
[tool.uv]
package = false

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["backend/tests"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

* **`[tool.uv] package = false`**：本仓库是 Monorepo 应用工程（包含 `backend/`、`mcp_servers/`、`scripts/` 多个顶层目录），不是单包发布库，关闭包构建模式可让 `uv sync` 直接创建 `.venv` 并安装依赖。
* **`pythonpath = ["."]`**：保证 `pytest` 运行时可以直接 `from backend.app...`、`from mcp_servers...`、`from scripts...`。
* **`mcp>=2.0`**：匹配当前安装并适配的 `mcp 2.4.0` `MCPServer` API。
* **`asyncio_default_fixture_loop_scope = "function"`**：显式声明异步夹具作用域，消除 `pytest-asyncio` 弃用警告。

### 2. 依赖安装命令

```powershell
# 克隆/进入仓库根目录
cd e:\jianlixiangmu

# 创建本地环境变量文件（按需修改 API Key 与数据库地址）
Copy-Item .env.example .env

# 使用 uv 解析并安装全部依赖（共安装 81 个包）
uv sync
```

> **Windows 常见提示说明**：若 `uv` 缓存目录（通常在 `C:`）与项目目录（`E:`）跨磁盘分区，控制台会提示：
> `warning: Failed to hardlink files; falling back to full copy.`
> 这是跨分区不支持硬链接的正常行为，不影响运行（如需隐藏警告可设置 `UV_LINK_MODE=copy`）。

### 3. Docker 基础设施（PostgreSQL 16 + Redis 7）

`docker-compose.yml` 挂载 `./scripts/init_db.sql:/docker-entrypoint-initdb.d/01_init.sql:ro`，容器首次初始化时自动完成 6 张业务表与索引的创建，并附带 `pg_isready` 与 `redis-cli ping` 健康检查。

```powershell
# 若需使用 PostgreSQL + Redis 完整环境：
docker compose up -d
docker compose ps
```

> 若本地暂未启动 Docker Desktop，可直接跳过此步，后续所有步骤均支持使用 `sqlite:///./data/local_dev.db` 完整复现。

---

## 三、步骤 2：双轨数据库建模、确定性造数与 6 类故障注入

### 1. 双轨兼容设计思路

* **生产/Docker（PostgreSQL 16）**：由 `scripts/init_db.sql` 定义，使用 `JSONB`、`TIMESTAMPTZ`、`DOUBLE PRECISION`、`NUMERIC(12, 2)`。
* **本地测试/免 Docker（SQLite）**：`backend/app/db/models.py` 使用可移植类型 `JSON`、`DateTime(timezone=True)`、`Float`、`Numeric(12, 2)`；`session.py` 在 SQLite 连接建立事件中自动执行 `PRAGMA foreign_keys=ON`，保证外键级联删除行为与 PostgreSQL 一致。

### 2. 6 张核心业务表

| 表名 | 主键 | 关键字段与索引 | 业务用途 |
| :--- | :--- | :--- | :--- |
| `devices` | `id` | `category, brand, model, line_name, doc_id, status, specs_json` | 12 台工业设备台账，通过 `doc_id` 精确绑定对应维修手册 |
| `bom_components` | `id` | `device_id(FK), parent_id(自引用FK), part_code, is_wear_part, replace_cycle_days, last_replaced_at` | 设备 BOM 父子部件树与易损件更换周期 |
| `sensor_telemetry` | `id` | `device_id(FK), metric_name, value, unit, threshold_low, threshold_high, ts`（复合索引） | 传感器运行曲线，支撑阈值越限分析与前端 ECharts 渲染 |
| `work_orders` | `id` | `device_id(FK), fault_code, severity, diagnosis_summary, spare_parts_json, status, created_by` | 历史维修工单 + HITL 审批后新建的工单 |
| `spare_parts` | `part_code` | `part_name, compatible_models, stock_qty, safety_stock, warehouse_loc, lead_time_days, unit_price_cny` | 备件库存与采购周期查询 |
| `alert_events` | `id` | `scenario_key(UNIQUE), device_id(FK), fault_code, severity, title, symptom_prompt, status` | 前端侧边栏告警列表与预设故障注入入口 |

### 3. 12 台设备与 6 类预设故障注入场景

造数脚本使用固定随机种子 `random.Random(42)`，保证每次复现生成完全一致的基线遥测波形；备件表中特意将 **`SEAL-RSY-65` 库存设为 `0`（采购周期 10 天）**，用于测试缺货冲突推理。

| 场景键 (`scenario_key`) | 设备 ID | 绑定手册 (`doc_id`) | 故障码 | 异常波形与核心考察点 |
| :--- | :--- | :--- | :--- | :--- |
| `g120_motor_overtemp` | `INV-G120-01` | `g120` | `F07011` | 绕组温度飙升至 `132.1°C`（> `115°C`）+ 电流越限；散热风扇 `FAN-G120-PM240` 有货 |
| `v90_low_speed_vibration` | `SRV-V90-01` | `v90` | `F52984` | 振动有效值升至 `7.9 mm/s`（> `4.5 mm/s`）；联动历史工单与手册 9.7 节低频振动抑制 |
| `rsy_pump_low_flow_stockout` | `PMP-RSY-01` | `etanorm_rsy` | `FLOW_LOW` | 出口流量跌至 `19 m³/h`（< `35`）、压差跌至 `1.3 bar`；机封 `SEAL-RSY-65` **缺货 (`stock_qty=0`)** |
| `acs580_sensor_false_alarm` | `INV-ACS580-01` | `acs580` | `05.80_CHK` | 温度瞬时跳变 `250°C / -99°C` 而电流平稳（~`22A`）→ 识别 PT100 断线误报 |
| `ts20c_compressor_discharge_high` | `CMP-TS20C-01` | `ts20c` | `HI_DISCH_TEMP` | 排气温度升至 `112.4°C`（> `105°C`）→ 中文提问检索寿力 **英文手册** 跨语言排查 |
| `sv660n_sample_overload` | `SRV-SV660N-01` | `sv660n.sample` | `AL.21` | 输出电流达 `27.9A`（> `18A`）+ 轴承振动飙升 → **零外部 PDF 依赖的闭环演示场景** |

### 4. 可复现灌库命令与实测输出

**方式 A：免 Docker（SQLite 本地模式）**

```powershell
uv run python scripts/seed_data.py --database-url sqlite:///./data/local_dev.db --reset
```

**方式 B：Docker（PostgreSQL 16 模式）**

```powershell
docker compose up -d
uv run python scripts/seed_data.py --reset
```

**实测预期输出**：

```text
[seed] Completed against sqlite:///./data/local_dev.db
  - devices: 12
  - bom_components: 19
  - sensor_telemetry: 608
  - work_orders: 8
  - spare_parts: 12
  - alert_events: 6
```

> 若不加 `--reset` 重复执行，脚本具备幂等性：已存在的设备、备件、BOM、基线遥测和历史工单不会重复插入。

---

## 四、步骤 3：配置管理、HITL 审批令牌安全层与统一 SSE 协议

### 1. 配置管理（`backend/app/core/config.py`）

使用 `pydantic-settings` 的 `BaseSettings` 从 `.env` 与环境变量自动加载配置，并提供路径辅助属性：

* `resolved_rag_repo_path`：当 `RAG_REPO_PATH` 为空时返回 `None`，自动走 `sample_fallback` 模式；
* `resolved_bbox_cache_db`：返回侧边表 `chunk_bboxes.db` 的绝对路径。

### 2. HMAC-SHA256 审批令牌（`backend/app/core/security.py`）

为确保“模型在提示词注入攻击下也无法绕过人工审批直接写库”，写工具 `create_maintenance_order` 在落库前强制校验由审批节点签发的 `approval_token`：

* **Token 格式**：`<base64url(payload)>.<base64url(hmac_sha256_sig)>`
* **签名绑定载荷**：
  * `tid`：`thread_id`（LangGraph 会话线程 ID）
  * `did`：`device_id`（目标设备）
  * `act`：`action_type`（固定 `"create_maintenance_order"`）
  * `ph`：`canonical_params_hash(params)`（对参数字典按 key 排序后的紧凑 JSON 做 SHA-256，只要参数被改动 1 个字符就会校验失败）
  * `iat` / `exp`：签发时间与过期时间戳（默认 TTL `1800` 秒）
* **验签防护**：使用 `hmac.compare_digest()` 进行常量时间签名与哈希比对，防止时序攻击。

### 3. 统一数据结构与 SSE 事件协议（`backend/app/schemas/protocol.py`）

* **业务对象**：`Citation`（含 `norm_bboxes: list[list[float]]`，范围 `[0, 1]`）、`RootCauseItem`、`DiagnosisReport`、`PendingAction`、`TelemetrySeriesPayload`。
* **9 种 SSE 事件**（调用 `.to_sse()` 直接产出标准 `event: <name>\ndata: <json>\n\n`）：
  1. `node_status`：状态机节点推进状态
  2. `tool_call`：工具调用开始与入参
  3. `tool_result`：工具耗时、结果摘要与 `degraded` 降级标识
  4. `ui_chart`：直接驱动前端 ECharts 渲染的遥测数组与高低阈值
  5. `citation_map`：手册引用元数据与归一化高亮框
  6. `answer_delta`：流式报告文本增量
  7. `approval_required`：HITL 中断审批表单载荷与 `approval_token`
  8. `done`：终态统计（`ttft_ms`、`total_ms`、`token_usage`、`degraded_tools`）
  9. `error`：结构化错误码与可恢复标记

---

## 五、步骤 4：实现 `device_ops` MCP Server

采用 **「纯服务层 `service.py` + 协议封装层 `server.py`」** 分层结构，让单元测试无需起 HTTP 端口即可直接测通全部业务逻辑。

### 1. 暴露的 5 个 MCP 工具

| 工具名 | 读写属性 | 核心返回内容 | 关键约束 |
| :--- | :---: | :--- | :--- |
| `get_device_profile(device_id)` | 只读 | 设备台账元数据、绑定 `doc_id`、嵌套 `bom_tree` | 不存在返回 `DEVICE_NOT_FOUND` |
| `query_telemetry(device_id, metric_name?, hours=24)` | 只读 | `metrics` 统计摘要、`breaches` 越限清单、ECharts 就绪 `ui_chart` | `hours` 钳位在 `1~168` |
| `get_recent_workorders(device_id, limit=5)` | 只读 | 按时间倒序的历史维修记录 | `limit` 钳位在 `1~50` |
| `check_spare_parts(query)` | 只读 | 按编码或名称模糊匹配库存，标出 `is_out_of_stock` / `below_safety_stock` 与 `lead_time_days` | 空查询安全返回空列表 |
| `create_maintenance_order(...)` | **写操作** | 新创建的工单记录（`created_by="agent_hitl"`） | **强制校验 `approval_token`**，失败返回 `APPROVAL_REQUIRED_OR_INVALID` 且不写库 |

### 2. 启动命令

```powershell
# Streamable HTTP 模式（推荐，默认端口 8002）
uv run python -m mcp_servers.device_ops.server --transport streamable-http --port 8002

# stdio 模式（供桌面 MCP 客户端本地拉起）
uv run python -m mcp_servers.device_ops.server --transport stdio
```

---

## 六、步骤 5：实现 `manual_rag` MCP Server（零侵入桥接 `rag-maintenance-qa`）

### 1. 为什么要做零侵入与进程隔离？

分析原仓库 [`rag-maintenance-qa`](https://github.com/lz6102224-spec/rag-maintenance-qa) 源码后，确认了 3 个关键约束：

1. **保护评估集 ID**：原 `src/chunk.py` 中的 `parents.id` 是按遍历顺序枚举生成的，改动切分逻辑会导致 35 条评估集的 `gold_parents` 全部失效。因此 **绝不修改原仓库 `chunk.py`**。
2. **环境依赖隔离**：原仓库锁定 `PyMuPDF>=1.24,<2.0` 与 `torch cu128`（用于本地 8GB 显存跑 `bge-m3` + `bge-reranker-v2-m3`）。通过独立进程运行 `manual_rag` MCP Server，新项目 `backend/` 不必安装 `torch`/`faiss`，彻底消除依赖冲突。
3. **修复 `doc_id` 过滤时机**：原 `app/main.py` 在生成回答后才过滤 `doc_id`。本服务在 `Full RAG Mode` 下直接在 **RRF 融合与 CrossEncoder 重排之前** 按 `doc_id` 前置过滤 FAISS 与 BM25 候选池（并将初始召回量放大 4 倍），杜绝不同品牌设备故障码混召回。

### 2. 归一化 PDF 坐标侧边表缓存（`bbox_locator.py`）

* **缓存表**：独立 SQLite 文件 `./data/cache/chunk_bboxes.db`（表 `chunk_bboxes`：`cache_key`、`doc_id`、`page_no`、`norm_bboxes_json`、`updated_at`）。
* **定位策略**：
  1. 先查 `chunk_bboxes` 缓存，命中直接返回；
  2. 未命中且存在 PyMuPDF 与 PDF 原件时，提取文本前 4 行关键短语调用 `page.search_for()`，取外接框并按 `(page_width, page_height)` 归一化到 `[0, 1]`；
  3. 若文本检索未命中（如纯表格切片），回退调用 `page.find_tables()` 按关键词匹配表格区域 `tb.bbox`；
  4. 写入缓存并返回；若 PDF 或 PyMuPDF 缺失，优雅返回 `[]` 不抛异常。

### 3. 双轨模式自动切换

| 运行模式 | 触发条件 | 适用场景 |
| :--- | :--- | :--- |
| **`sample_fallback`** | `RAG_REPO_PATH` 为空，或缺少索引文件 / 依赖 | 克隆即跑演示、CI/本地无 GPU 单元测试 |
| **`full_rag`** | `RAG_REPO_PATH` 指向完整构建好 `data/index.faiss`、`data/kb.db`、`data/children.jsonl` 的原仓库，且在原仓库 venv 中启动 | 真实 7 份 2228 页手册检索 + 实测 `chunk_bboxes.db` 高亮坐标 |

### 4. 暴露的 2 个 MCP 工具与启动命令

* `search_manual(query, doc_id?, fault_code?, top_k=5)`：支持 `doc_id` 前置过滤，返回带 `page_num` 与 `norm_bboxes` 的手册切片。
* `get_fault_code_spec(fault_code, doc_id?)`：精准查询故障码标准排查步骤（`sample_fallback` 下强制校验目标切片包含该故障码，避免通用词误命中）。

```powershell
# 方式 A：Sample Fallback 模式（零外部配置）
uv run python -m mcp_servers.manual_rag.server --transport streamable-http --port 8001

# 方式 B：Full RAG 模式（在原仓库 venv 中额外安装 mcp>=2.0 后启动）
set RAG_REPO_PATH=D:\path\to\rag-maintenance-qa
D:\path\to\rag-maintenance-qa\.venv\Scripts\python.exe -m mcp_servers.manual_rag.server --transport streamable-http --port 8001
```

---

## 七、步骤 6：全量自动化验收与实测踩坑复盘

### 1. 一键复现验收命令

```powershell
# 1) 全量单元测试（16 项，预期 0 失败、0 警告）
uv run pytest -v

# 2) 本地 SQLite 重建并灌入演示数据
uv run python scripts/seed_data.py --database-url sqlite:///./data/local_dev.db --reset

# 3) 校验两个 MCP Server CLI 入口可正常导入与解析参数
uv run python -m mcp_servers.device_ops.server --help
uv run python -m mcp_servers.manual_rag.server --help
```

### 2. 测试覆盖明细（`backend/tests/test_phase1_foundation.py`）

* `test_seed_database_counts_and_idempotency`：验证 6 张表记录数与重复灌库幂等性。
* `test_inject_all_six_fault_scenarios[*]`（6 条参数化用例）：逐一验证 6 类故障注入后设备状态、异常遥测与活跃告警落库。
* `test_get_device_profile_and_nested_bom`：验证 `doc_id` 映射、BOM 树嵌套与设备不存在错误码。
* `test_query_telemetry_breaches_and_ui_chart`：验证越限检测与 ECharts `ui_chart` 载荷结构。
* `test_get_recent_workorders_ordered`：验证历史工单倒序查询。
* `test_check_spare_parts_detects_stockout`：验证 `SEAL-RSY-65` 准确识别 `is_out_of_stock == True` 与模糊查“风扇”。
* `test_create_maintenance_order_enforces_hitl_token`：依次验证 **空令牌 / 伪造令牌 / 参数篡改令牌 / 过期令牌** 全部拦截且 `work_orders` 行数不变，最后验证合法令牌成功落库。
* `test_manual_rag_sample_fallback_and_doc_filtering`：验证 `g120`/`v90`/`sv660n.sample` 的 `doc_id` 过滤隔离、故障码跨文档零误报与 `norm_bboxes` 归一化区间 `[0, 1]`。
* `test_bbox_locator_cache_roundtrip`：验证 SQLite 侧边表读写缓存与 PDF 缺失优雅返回 `[]`。
* `test_protocol_schemas_and_sse_serialization`：验证 `DiagnosisReport` 与全部 9 种 SSE 事件 wire format。
* `test_mcp_servers_register_expected_tools`：异步调用两个 `MCPServer.list_tools()` 验证精确注册 5 个 + 2 个预期工具。

**实测结果**：`16 passed in 3.91s`，两个 CLI `--help` 均退出码 `0`。

### 3. 开发实测踩坑与修复记录（面试可直接复盘）

| # | 遇到的真实问题 | 根因分析 | 修复方案 |
| :---: | :--- | :--- | :--- |
| 1 | `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` | `uv sync` 解析安装了最新 `mcp==2.4.0`，v2 将 `FastMCP` 重命名为 `MCPServer`，且 `host`/`port` 不再挂在 `mcp.settings` 上 | 将两处 `server.py` 迁移至 `from mcp.server.mcpserver import MCPServer`，并在非 `stdio` 模式下改为 `mcp.run(transport=..., host=..., port=...)`，同时在 `pyproject.toml` 明确约束 `mcp>=2.0` |
| 2 | `get_fault_code_spec("F07011", doc_id="v90")` 错误返回 `found=True` | `get_fault_code_spec` 自动拼接了通用词 `"故障 原因 排查 处理"`，在 `sample_fallback` 模式下导致不含该故障码的 `v90` 切片靠通用词拿到正分 | 在 `_search_sample()` 中增加硬约束：当显式传入 `fault_code` 时，候选切片的 `fault_codes`/标题/关键词/正文中必须实际包含该故障码，否则直接跳过 |
| 3 | 直接执行 `uv run python scripts/seed_data.py` 报 `ModuleNotFoundError: No module named 'backend'` | 以脚本路径方式启动 Python 时，`sys.path[0]` 是 `scripts/` 而非仓库根目录 | 在 `scripts/seed_data.py` 顶部动态将仓库根目录加入 `sys.path`，保证 `python scripts/seed_data.py` 与 `python -m scripts.seed_data` 均可运行 |
| 4 | `pytest` 输出 `PytestDeprecationWarning: asyncio_default_fixture_loop_scope is unset` | `pytest-asyncio>=1.5` 要求显式声明异步夹具事件循环作用域 | 在 `pyproject.toml` 的 `[tool.pytest.ini_options]` 增加 `asyncio_default_fixture_loop_scope = "function"` |

---

## 八、附加验收：接入本地 `E:\rag-maintenance-qa`（Full RAG Mode 实测记录）

已完成与本地仓库 `E:\rag-maintenance-qa` 的零侵入对接，**未修改原仓库任何源码或索引文件**，仅在其独立 `.venv` 中增量安装了 `mcp==2.4.0`（及 13 个纯新增子依赖，未触碰 `torch-2.11.0+cu128`、`faiss_cpu-1.16.0`、`pymupdf-1.28.2`）。

### 1. 本次新增的对接脚本与解耦改动

* [`.env`](../.env)：本地配置 `RAG_REPO_PATH=E:\rag-maintenance-qa` 与 `DATABASE_URL=sqlite:///./data/local_dev.db`（已 `.gitignore`）。
* [`mcp_servers/manual_rag/server.py`](../mcp_servers/manual_rag/server.py)：移除对 `backend.app.core.config` 的依赖，改用轻量 `.env` 读取器，可在 `E:\rag-maintenance-qa\.venv` 中直接启动（无需安装 `sqlalchemy` / `pydantic-settings`）。
* [`mcp_servers/manual_rag/service.py`](../mcp_servers/manual_rag/service.py)：缓存 `_doc_indices`，实现 BM25 子集精确排序与 FAISS `IDSelectorBatch` 精确前置过滤（确保 64 页小手册 `etanorm_rsy` 在 2228 页库中同样 100% 召回）。
* [`mcp_servers/manual_rag/bbox_locator.py`](../mcp_servers/manual_rag/bbox_locator.py)：新增 `locate_with_page()` 四级定位（行探针 → 故障/参数码 → 表格兜底 → **Pass 4 全文扫描修复异常页码区间**），缓存结构升级为 `{"page": matched_page, "bboxes": [...]}`。
* [`scripts/verify_full_rag.py`](../scripts/verify_full_rag.py) & [`scripts/run_manual_rag_full.ps1`](../scripts/run_manual_rag_full.ps1)：端到端验证脚本与一键启动 Full RAG `MCPServer` 的 PowerShell 脚本。

### 2. Full RAG Mode 实测结果（`verify_full_rag.py`，CUDA 离线模式 32s）

| 测试用例 | 目标 `doc_id` | 命中页码 (`kb.db` 区间) | 重排分数 | 归一化高亮框 (`norm_bboxes`) | 结果 |
| :--- | :--- | :---: | :---: | :--- | :---: |
| `get_fault_code_spec('F07011')` | `g120` | `771` (`771-771`) | `0.9873` | `[[0.2698, 0.5076, 0.7874, 0.8401]]` | ✅ 精准命中 |
| `电机低速转的时候有振动，调哪个参数能压下去` | `v90` | **`309`** (`309-310`) | **`0.8554`** | `[[0.2776, 0.3033, 0.3935, 0.3221]]` | ✅ **已优化：`9.7 低频振动抑制` 排回 Top-1** |
| `泵的输送流量太小，可能是什么原因` | `etanorm_rsy` | `53` (`53-53`) | `0.8526` | `[[0.3413, 0.1692, 0.7193, 0.1799]]` | ✅ 64 页小手册前置过滤精准命中 |
| `ACS580 现在报的故障代码在哪个参数里看` | `acs580` | `71` (`71-71`) | `0.986` | `[[0.1238, 0.3902, 0.9016, 0.6471]]` | ✅ 表格兜底精准命中 |
| `high discharge temperature oil filter thermal valve` | `ts20c` | **`120`** (`73-5` 异常) | `0.4729` | `[[0.7091, 0.563, 0.8372, 0.5757]]` | ✅ Pass 4 自动修复上游异常页码 |
| 负向隔离：`get_fault_code_spec('F07011')` | `v90` | — | — | — | ✅ `found=False`，零跨手册泄漏 |

> **实测缓存统计**：`data/cache/chunk_bboxes.db` 已写入 `25` 条缓存记录；**全部 5 条真实手册 TOP1 均返回非空 `norm_bboxes`（值域 `[0, 1]`）**；`verify_full_rag.py` 已新增 `9.7` 节断言并通过。

### 3. 一键启动 Full RAG MCPServer

```powershell
# 启动 manual_rag（连接 E:\rag-maintenance-qa，端口 8001）
powershell -File scripts/run_manual_rag_full.ps1
```

### 4. 真实发现的上游数据问题（极佳面试复盘素材）

* **`ts20c` 上游 `kb.db` 页码区间倒置**：`parents.id=3112` 记录为 `page_start=73, page_end=5`，而实际正文 `"clean cooler"` 位于 `ts20c.pdf` 第 **120** 页。未改动原索引库，而是在 `BboxLocator` 增加 Pass 4 全文档扫描兜底并写回独立侧边表 `chunk_bboxes.db`，实现**零侵入自动修复**。
* **`v90` 振动查询排序根因定位与零侵入修复（已解决）**：
  * **初版现象**：在仅限 `v90` 手册的前置过滤下，`电机低速转的时候有振动，调哪个参数能压下去` Top-1 误命中了 `7.6 扭矩控制（T）`（第 237 页，重排分 `0.4755`），黄金切片 `9.7 低频振动抑制`（`parent_id=4157`，第 309–310 页）被压至第 **8** 名（重排分 `0.2321`）。
  * **根因**：RRF 融合阶段其实已将 `9.7` 排到 **`fused_rank=1`**（`bm_rank=1`、`vec_rank=10`），但上游 `Retriever._rerank()` 将 `(原始口语 query, child["text"][:400])` 喂给 `bge-reranker-v2-m3`：① 缺少 `expand_query()` 补充的 `低频`/`振动抑制` 术语；② 子块开头混有上一节跨页公式噪声 `× fsp)p1666=(fBB × 10(k/20) )/ (2 × fsp)`，章节标题未前置；③ 400 字截断切掉了 `p31585`/`p31586` 参数说明。
  * **修复**：在不改动 `E:\rag-maintenance-qa` 任何文件的前提下，于 [`service.py`](../mcp_servers/manual_rag/service.py) 新增 `_format_rerank_passage()` 与 `_rerank_full_rag()`，改用 **`(expand_query(query), f"{section}\n{child_text}"[:600])`** 重排（保持 `batch_size=8` 兼容 8GB 显存）。
  * **35 条黄金集实测收益**：`v90 (q019)` 从 Rank `#8` (`0.4755`) 升至 **Top-1 (`0.8554`)**；20 条正向题 **`Hit@1` 由 `55.0% (11/20)` 提升至 `75.0% (15/20)`**、**`MRR@10` 由 `0.6996` 提升至 `0.8383`**、`Hit@5` 保持 `95.0%` 零回归；15 条负样本在 `0.45` 阈值下拒答率 **`15/15 (100%，最高分 0.4122)`**。

---

## 下一步衔接（第 2 周入口）

完成本阶段复现后，可直接基于已验证的双 `MCPServer` 和 `protocol.py` 契约进入第 2 周开发：

1. **LangGraph 状态机**（`backend/app/graph/`）：`router` → 并行 `tool_loop`（`step_count <= 5` 熔断）→ `clarify_check` → `diagnose` + `validator`（引用 ID 与数值核对自修正）→ `approval_gate`（`interrupt()` + 签发 `approval_token`）；
2. **PostgreSQL Checkpointer**（`AsyncPostgresSaver`）与 `POST /api/chat/resume` 断点恢复；
3. **FastAPI 异步 SSE 网关**（`POST /api/chat/stream`、`GET /api/alerts`、`POST /api/alerts/inject`、`GET /api/docs/{doc_id}/pdf`）。
