# 工业设备智能运维与诊断 Agent 平台（`EquipOps-Agent`）项目方案手册

> **适用目标**：面向 **2026–2027 年深圳 AI 应用 / AI 全栈 / 硬科技工业软件** 实习与春招岗位  
> **建议周期**：4 周（28 天）冲刺完成 MVP、评测消融与上线包装  
> **与现有项目关系**：作为现有开源项目 [`rag-maintenance-qa`](https://github.com/lz6102224-spec/rag-maintenance-qa) 的下一代 Agentic 演进全栈系统

---

## 目录

1. [一、项目背景与定位](#一项目背景与定位)
2. [二、系统架构与技术栈](#二系统架构与技术栈)
3. [三、核心工程设计](#三核心工程设计)
4. [四、推荐仓库目录结构](#四推荐仓库目录结构)
5. [五、4 周分阶段实施清单](#五4-周分阶段实施清单)
6. [六、自动化评测集设计与消融实验模板](#六自动化评测集设计与消融实验模板)
7. [七、简历项目描述模板与深圳面试高频 6 问](#七简历项目描述模板与深圳面试高频-6-问)

---

## 一、项目背景与定位

### 1. 简历短板诊断与补齐对照

你当前已具备 **广东工业大学工业软件本科（2027 届）+ 6 个月前端与 AI 工作流实习 + 1 个高指标开源 RAG 项目** 的基础，但投递深圳岗位时仍有 4 个短板需要通过本项目精准补齐：

| 当前简历短板 | 深圳面试官高频关注点 | 本项目补齐方案 |
| :--- | :--- | :--- |
| AI 编排依赖低代码平台（Dify / 元景万悟），单轮 RAG 偏多 | 离开拖拉拽平台，能否用纯代码写出带规划、工具调用、重试与人工审批的 Agent？ | **纯代码 LangGraph 状态机编排 + FastMCP 工具协议 + PostgreSQL Checkpointer 中断恢复** |
| 前端经历与 AI 割裂，技能栏写了 `React` 但无项目佐证 | 深圳大厂和 AI 团队首选 `React + TypeScript`，能否做出 AI-Native 交互？ | **React 18 + TS 三栏工作台**：SSE 流式节点/工具卡片 + ECharts 动态图表 + PDF.js 原文 Bbox 溯源高亮 |
| 缺少生产级 AI 工程化与 LLMOps 叙事 | 并发、限流、TTFT、Token 成本、链路追踪与降级兜底怎么做？ | **大小模型分级路由 + 并行工具调用 + 异步 SSE 网关 + Redis 缓存/限流 + Langfuse 全链路追踪** |
| 个人项目数量偏单薄（仅 1 个静态 RAG） | 是否具备端到端解决复杂业务闭环的能力？ | 形成 **「静态知识检索底座（已有 RAG）+ 自主执行闭环全栈系统（本项目）」双引擎组合** |

### 2. 双引擎定位

* **已有项目（`rag-maintenance-qa`）**：解决「**查手册**」的静态知识检索问题（文档解析、父子切分、BM25 + 向量 RRF 融合、重排与拒答）。
* **本项目（`equip-ops-agent`）**：解决工业现场「**收告警 → 查实时指标与历史工单 → 调手册推理根因 → 人工审批下发处置**」的闭环执行问题。

### 3. 目标深圳岗位赛道（按匹配度排序）

1. **AI 应用开发实习生 / 工程师（Agent / 全栈方向）**：腾讯、字节、华为、顺丰科技、平安科技、招银网络、万兴科技、出海 SaaS 及深圳 AI Native 创业公司。
2. **AI 方向前端开发 / 全栈实习生**：凭 `React/Vue3/TS + SSE 流式交互 + Generative UI + PDF 溯源` 降维打击纯 CRUD 前端候选人。
3. **硬科技 / 工业软件 / 智能硬件企业 AI 软件岗**：大疆、汇川技术、比亚迪、拓竹、安克、优必选、越疆等，与「工业软件 + IoT + 维修 RAG + CDC 入湖」背景高度契合。

---

## 二、系统架构与技术栈

### 1. 整体架构图

```text
┌─────────────────────────────────────────────────────────────────────────┐
│             AI-Native 前端工作台 (React 18 + TypeScript + Vite)           │
│  ┌──────────────┐  ┌──────────────────────────────┐  ┌───────────────┐  │
│  │ 设备告警列表  │  │ SSE 流式诊断区 (Zustand)      │  │ PDF.js 溯源区 │  │
│  │ / 会话历史   │  │ • 节点进度 & Tool Call 卡片   │  │ • 自动跳转页码│  │
│  │ / 故障注入   │  │ • ECharts 遥测异常曲线 (GenUI)│  │ • Canvas 绘制 │  │
│  │              │  │ • 人工审批中断卡片 (HITL)     │  │   Bbox 高亮框 │  │
│  └──────────────┘  └──────────────┬───────────────┘  └───────────────┘  │
└───────────────────────────────────┼─────────────────────────────────────┘
                      HTTP / SSE 事件流 & /api/chat/resume
┌───────────────────────────────────▼─────────────────────────────────────┐
│          Agent 编排与后端网关 (FastAPI Async + LangGraph + Pydantic)      │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │ LangGraph 有状态工作流 (Checkpoint 持久化至 PostgreSQL)             │  │
│  │                                                                   │  │
│  │  [Router 路由] ──(越界)──► [安全拒答]                              │  │
│  │        │                                                          │  │
│  │        ▼                                                          │  │
│  │  [Tool Loop 证据采集 (≤5步熔断)] ◄──(工具异常)──► [Fallback 降级]  │  │
│  │        │                                                          │  │
│  │   证据是否充分? ──(缺现场现象)──► [Ask Human 追问并挂起]            │  │
│  │        │ (充分)                                                   │  │
│  │        ▼                                                          │  │
│  │  [Diagnose 结构化诊断 + 引用ID强规则校验 (失败自修正≤2次)]           │  │
│  │        │                                                          │  │
│  │   需写操作(建工单/领备件)? ──(是)──► [interrupt() 暂停等人工审批]   │  │
│  │        │ (否)                           │ (批准/修改参数恢复)      │  │
│  │        ▼                                ▼                         │  │
│  │     [输出终态]                  [执行写工具 & 落库]                │  │
│  └────────────────────────┬────────────────────────────┬─────────────┘  │
│                           │ MCP Client                 │ Callbacks      │
└───────────────────────────┼────────────────────────────┼────────────────┘
              ┌─────────────┴─────────────┐              ▼
              ▼                           ▼        ┌────────────┐
┌──────────────────────────┐ ┌───────────────────┐ │  Langfuse  │
│  mcp-manual-rag (MCP)    │ │ mcp-device-ops    │ │ Trace/TTFT │
│ 复用原 RAG 检索引擎       │ │ (MCP Server)      │ │ Token/Eval │
│ 升级返回 page + bbox     │ │ • 设备台账/BOM    │ └────────────┘
│                          │ │ • 传感器时序查询  │
└──────────────────────────┘ │ • 历史工单/备件   │
                             │ • 创建工单(写操作)│
                             └─────────┬─────────┘
                                       ▼
                     ┌───────────────────────────────────┐
                     │ PostgreSQL (业务表 + Checkpointer) │
                     │ + Redis (限流 / 热点查询缓存)       │
                     └───────────────────────────────────┘
```

### 2. 技术栈选型表

| 模块 | 技术选型 | 选型理由 |
| :--- | :--- | :--- |
| **前端** | React 18 + TypeScript + Vite + Tailwind CSS + shadcn/ui + Zustand + ECharts + `pdfjs-dist` | 对齐深圳主流 AI 团队技术栈，直接坐实简历上的 `React` 技能 |
| **后端与 Agent 编排** | Python 3.11+ + FastAPI (Async) + **LangGraph** + Pydantic v2 | 原生支持循环状态图、Checkpointer 持久化与 `interrupt()` 人工审批 |
| **工具协议** | 官方 Python `mcp` SDK（**FastMCP**，Streamable HTTP/SSE 模式） | 将原有 RAG 和业务数据解耦为标准 MCP Server，贴合主流 Agent 架构 |
| **模型策略** | 兼容 OpenAI API 协议：**大小模型分级路由**（路由/改写用 Qwen-Turbo 或本地 Ollama 7B；推理/诊断用 DeepSeek-V3 或 Qwen-Plus） | 学生低成本即可跑通，同时可量化“TTFT 与单次 Token 成本优化” |
| **存储与缓存** | PostgreSQL（业务表 + LangGraph `AsyncPostgresSaver`）+ 原项目向量库 + Redis | 依赖清晰、Docker Compose 一键启动，便于面试演示与部署 |
| **可观测与评测** | **Langfuse**（Docker 自托管）+ 自建 Python 自动化评测脚本（`eval/`） | 追踪节点耗时、TTFT、Token 成本、工具成功率与消融实验对比 |

---

## 三、核心工程设计

### 1. LangGraph `AgentState` 与节点流转设计

不要只维护一个 `messages` 列表，应定义强类型结构化状态：

| 字段 | 类型 | 作用说明 |
| :--- | :--- | :--- |
| `session_id` / `thread_id` | `str` | 会话与 Checkpoint 持久化主键 |
| `device_id` | `Optional[str]` | 当前诊断的目标设备 ID |
| `intent` | `Literal["diagnosis", "manual_qa", "out_of_scope"]` | Router 节点分类结果 |
| `messages` | `Annotated[list, add_messages]` | 对话历史消息列表 |
| `telemetry_snapshot` | `Optional[dict]` | 查询到的传感器指标、阈值与时序数组（供前端渲染 ECharts） |
| `workorder_history` | `list[dict]` | 近期历史维修工单记录，用于识别重复故障 |
| `spare_parts_status` | `list[dict]` | 关联备件库存状态 |
| `rag_citations` | `list[Citation]` | `{citation_id, doc_id, doc_name, page_num, norm_bbox, snippet}` |
| `diagnosis_report` | `Optional[DiagnosisReport]` | Pydantic 强校验后的根因 Top-K、置信度、引用 ID 与排查步骤 |
| `pending_action` | `Optional[PendingAction]` | 待审批高危写操作载荷（`action_type`、`params`、`risk_level`、`approval_token`） |
| `step_count` | `int` | 工具循环步数计数器（上限 `5` 步，防止死循环） |
| `retry_count` | `int` | 引用校验失败自修正计数器（上限 `2` 次） |
| `degraded_tools` | `list[str]` | 发生超时/异常并触发降级的工具名清单 |

**核心节点流转逻辑**：

1. **`router_node`**：轻量模型识别意图与实体（设备编号、故障现象、故障码）；若判定为 `out_of_scope`，直接转 `reject_node` 安全拒答。
2. **`tool_loop_node`**：按计划并发调用多个只读 MCP Tool（例如同时查询遥测曲线、历史工单、备件库存和手册 RAG）；单工具设置超时，失败记入 `degraded_tools` 并转 `fallback_node` 优雅降级；超过 5 步强制进入诊断汇总。
3. **`clarify_check_node`**：检查关键现场证据是否缺失；若不足以区分多个高概率根因，进入 `ask_human_node` 主动提出关键追问并挂起等待补充。
4. **`diagnose_node` + `validator_node`**：生成结构化 `DiagnosisReport`；确定性代码校验 Pydantic 格式、所有 `[n]` 引用编号合法性、数值是否在上下文范围内。不通过则附带错误信息回炉自修正（最多 2 次）。
5. **`approval_gate_node`**：若诊断建议涉及写操作（创建维修工单 / 申请备件调拨），构造 `pending_action` 并调用 LangGraph 原生 `interrupt(payload)` 中断并持久化 Checkpoint；前端用户批准或编辑参数后，经 `Command(resume=...)` 恢复并执行 `execute_action_node`。

---

### 2. 前后端统一 SSE 事件流协议与接口契约

#### 核心 HTTP 接口

* `POST /api/chat/stream`：发起诊断/问答，返回 `text/event-stream` 事件流。
  * 请求体：`{ "thread_id": "...", "device_id": "COMP-03", "message": "..." }`
* `POST /api/chat/resume`：恢复因 `interrupt()` 挂起的人工审批或追问流程，返回 `text/event-stream` 事件流。
  * 请求体：`{ "thread_id": "...", "approval_token": "...", "decision": "approve|edit|reject", "edited_params": { ... } }`
* `GET /api/alerts`：获取设备告警列表与预设故障注入场景。
* `POST /api/alerts/inject`：一键注入指定故障波形场景（用于演示与评测）。
* `GET /api/docs/{doc_id}/pdf`：分片流式读取对应维修手册 PDF（支持 Range 请求，供前端 `pdf.js` 渲染）。

#### SSE 事件定义（`event: <name>\ndata: <json>\n\n`）

| 事件名 (`event`) | 载荷关键字段 (`data`) | 前端渲染行为 |
| :--- | :--- | :--- |
| `node_status` | `{ node, label, status }` | 更新顶部/时间轴当前状态机节点进度条 |
| `tool_call` | `{ call_id, tool_name, args }` | 插入工具调用卡片（显示“调用中”及入参折叠区） |
| `tool_result` | `{ call_id, tool_name, duration_ms, summary, degraded }` | 更新卡片耗时与结果摘要；`degraded=true` 时显示黄色降级告警 |
| `ui_chart` | `{ title, unit, threshold, series, timestamps }` | 在对话流内动态渲染交互式 ECharts 异常趋势折线图（Generative UI） |
| `citation_map` | `{ citations: [{ citation_id, doc_id, doc_name, page_num, norm_bbox, snippet }] }` | 缓存引用元数据，将正文中 `[1][2]` 解析为可点击高亮标签 |
| `answer_delta` | `{ content }` | 流式追加诊断报告 Markdown 文本（合帧节流防卡顿） |
| `approval_required` | `{ thread_id, approval_token, action_type, risk_level, params }` | 弹出 HITL 人工审批表单卡片（支持在线修改工单/备件参数、批准或驳回） |
| `done` | `{ thread_id, ttft_ms, total_ms, token_usage, degraded_tools }` | 结束流并展示本次诊断性能指标摘要 |
| `error` | `{ code, message, recoverable }` | 展示可读错误提示与重试按钮 |

---

### 3. MCP 工具清单与 RAG 归一化坐标改造

#### A. 两大 MCP Server 工具清单

| Server | 工具名 | 读写属性 | 高危标记 | 入参 / 返回说明 |
| :--- | :--- | :--- | :--- | :--- |
| `mcp-manual-rag` | `search_manual` | 只读 | 否 | 入参：`query, device_model, fault_code?, top_k`；返回：带 `doc_id, page_num, norm_bbox, snippet, score` 的手册切片 |
| `mcp-manual-rag` | `get_fault_code_spec` | 只读 | 否 | 入参：`device_model, fault_code`；返回：故障码定义、严重等级、标准排查项与页码坐标 |
| `mcp-device-ops` | `get_device_profile` | 只读 | 否 | 入参：`device_id`；返回：设备台账信息与关联 BOM 子部件树 |
| `mcp-device-ops` | `query_telemetry` | 只读 | 否 | 入参：`device_id, metric?, hours`；返回：时序数据、统计摘要、越限告警点与阈值 |
| `mcp-device-ops` | `get_recent_workorders` | 只读 | 否 | 入参：`device_id, limit`；返回：历史维修记录、故障原因与更换备件记录 |
| `mcp-device-ops` | `check_spare_parts` | 只读 | 否 | 入参：`part_code_or_name`；返回：当前库存数量、库位、预计补货周期 |
| `mcp-device-ops` | `create_maintenance_order` | **写操作** | **是（需 HITL）** | 入参：`device_id, severity, title, diagnosis_summary, spare_parts[], approval_token`；写库前二次校验审批令牌 |

#### B. 原有 `rag-maintenance-qa` 增量改造（补齐 Bbox 溯源）

PyMuPDF 解析 `page.get_text("dict")` 与 `page.find_tables()` 时原生返回 `bbox = (x0, y0, x1, y1)`（左上角为原点，与 `pdf.js` 渲染坐标系一致）及页面宽高 `(page_width, page_height)`：

1. 入库元数据新增字段：`doc_id`、`page_num`、`norm_bbox: [x0/w, y0/h, x1/w, y1/h]`（归一化比例 `0~1`）。
2. 若子块跨越多个文本块或表格行，按页取并集外接框 `norm_bboxes` 数组，避免跨页坐标错误。
3. 前端 `pdf.js` 绘制时，按当前 `viewport.width` 与 `viewport.height` 乘以归一化比例，并乘以 `window.devicePixelRatio` 保证高分屏清晰且任意缩放不偏移。

---

### 4. PostgreSQL 核心业务表与预设故障场景

#### A. 5 张核心业务表（+ LangGraph Checkpointer 自动建表）

| 表名 | 关键字段 | 用途 |
| :--- | :--- | :--- |
| `devices` | `id, name, model, line_name, doc_id, installed_at, status` | 15 台工业设备台账，绑定对应真实维修手册 `doc_id` |
| `bom_components` | `id, device_id, parent_id, part_code, part_name, is_wear_part` | 设备 BOM 子部件层级树与易损件关联 |
| `sensor_telemetry` | `id, device_id, metric_name, value, unit, threshold_high, ts` | 近 7 天温度、压力、振动、电流等运行遥测时序数据 |
| `work_orders` | `id, device_id, fault_code, severity, title, summary, status, created_at` | 历史维修工单 + 新创建的审批工单 |
| `spare_parts` | `id, part_code, part_name, stock_qty, warehouse_loc, lead_time_days` | 备件库存表，支撑诊断建议与缺货冲突判断 |

#### B. 5 类预设「故障场景一键注入」（侧边栏演示入口）

1. **冷却系统结垢致排温飙升**：排气温度连续越限 + 手册关联结垢排查步骤 + 备件充足 → 完整触发建工单审批。
2. **轴承早期磨损致高频振动**：振动有效值渐进上升 + 历史工单显示超期未保养 → 多跳排查并申请轴承备件。
3. **传感器断线误报**：读数瞬时归零/跳变而关联电流压力正常 → 识别为仪表异常而非机械故障，避免误停机。
4. **备件缺货冲突**：故障诊断明确需更换密封件，但 `check_spare_parts` 返回库存为 `0` → 提示补货周期并建议临时降载/替代方案，审批卡支持在线修改备注。
5. **信息不足场景**：仅上报“设备异响”，无对应告警码与明显指标越限 → 触发 `ask_human_node` 主动反问关键现场特征。

---

### 5. 三层防幻觉与安全风控机制

延续你医疗实习的“零幻觉/强风控”工程主线：

1. **输入层拦截**：`router_node` 拦截非设备运维相关请求，防止无关对话消耗 Token 与工具调用配额。
2. **生成层确定性校验与自修正**：`validator_node` 执行 3 项硬规则检查——
   * JSON Schema 严格通过 Pydantic v2 校验；
   * 报告中出现的所有 `[n]` 引用角标必须真实存在于 `rag_citations` 中；
   * 报告引用的关键传感数值不得超出工具返回的上下文范围。  
   校验失败时将具体错误列表拼入提示词触发局部自修正（最多 2 次），仍失败则降级输出保守提示。
3. **执行层人工审批硬隔离**：所有写操作强制经过 `approval_gate_node` 触发 `interrupt()`；且 `create_maintenance_order` 在服务端写库前强制校验由审批接口签发的一次性 `approval_token`（绑定 `thread_id` 与参数哈希），确保**即使遭到提示词注入，模型也无法绕过人工审批直接写库**。

---

## 四、推荐仓库目录结构

```text
equip-ops-agent/
├── backend/                     # FastAPI + LangGraph 核心后端
│   ├── app/
│   │   ├── api/                 # chat_stream.py, chat_resume.py, alerts.py, docs.py
│   │   ├── graph/               # state.py, nodes.py, builder.py, validators.py
│   │   ├── llm/                 # router_client.py (大小模型路由) + prompts/
│   │   ├── mcp_client/          # MCP 连接管理、超时与重试封装
│   │   ├── db/                  # models.py, session.py, checkpointer.py
│   │   └── main.py
│   ├── tests/                   # 状态机、校验器、中断恢复单元测试
│   └── pyproject.toml
├── mcp_servers/
│   ├── manual_rag/              # 封装并升级 rag-maintenance-qa 为 FastMCP Server
│   └── device_ops/              # 台账/BOM/遥测/工单/备件 FastMCP Server
├── frontend/                    # React 18 + TS + Tailwind + shadcn/ui + pdf.js + ECharts
│   ├── src/
│   │   ├── components/          # AlertSidebar, ChatTimeline, ToolCallCard, TelemetryChart, ApprovalCard, PdfViewer
│   │   ├── hooks/               # useSseStream.ts (ReadableStream + AbortController)
│   │   ├── stores/              # useSessionStore.ts (Zustand)
│   │   └── types/               # sse.ts (前后端事件协议类型)
│   └── package.json
├── eval/                        # 45 条黄金评测集(dataset.jsonl) + 自动化跑分与消融脚本
├── scripts/                     # init_db.sql, seed_data.py, inject_faults.py
├── docs/                        # 架构设计、状态机图、消融评测报告、design-decisions.md
├── docker-compose.yml           # 一键启动全栈 + PostgreSQL + Redis + Langfuse
├── .env.example
└── PROJECT_PLAN.md              # 本方案手册
```

---

## 五、4 周分阶段实施清单

### 第 1 周：数据底座、RAG 坐标升级与 MCP 工具层（Day 1 – Day 7）

- [x] **Day 1–2：工程脚手架与业务数据建模**
  - [x] 搭建 Monorepo 基础骨架（`pyproject.toml` / `uv` 环境），配置 `.env.example` 与 `docker-compose.yml`（PostgreSQL + Redis；`git init` 可按需执行）。
  - [x] 建表 `devices`、`bom_components`、`sensor_telemetry`、`work_orders`、`spare_parts`（含 `alert_events`），同时提供 PostgreSQL DDL（`scripts/init_db.sql`）与可移植 SQLAlchemy ORM。
  - [x] 编写 `scripts/seed_data.py` 与 `scripts/fault_scenarios.py`，贴合原有 7 份真实手册 + `sv660n.sample` 写入 12 台设备、19 个 BOM 节点、608 条遥测、8 条历史工单、12 种备件与 6 种典型故障场景。
- [x] **Day 3–4：零侵入对接 `rag-maintenance-qa` 补齐 `page_num + norm_bbox`（已实测通过 Full RAG Mode）**
  - [x] 关联本地 `E:\rag-maintenance-qa`（`RAG_REPO_PATH`），在独立 venv 仅增量安装 `mcp==2.4.0`，零改动原 `chunk.py` ID（保护 35 条评估集），实现 BM25 与 FAISS（`IDSelectorBatch`）精确 `doc_id` 前置过滤与 `chunk_bboxes.db` 侧边表缓存。
  - [x] 实测 5 本真实手册（`g120`、`v90`、`etanorm_rsy`、`acs580`、`ts20c`）+ 跨手册负向拦截，`TOP1` 全部产出非空 `norm_bboxes`（Pass 4 并自动修复了 `ts20c` 上游 `span 73-5` 异常页码定位至真实第 `120` 页）。
- [x] **Day 5–7：开发两大 MCP Server（已适配 `mcp>=2.0` `MCPServer`）**
  - [x] 实现 `mcp_servers/manual_rag`（`search_manual`、`get_fault_code_spec`，支持 Full RAG / Sample Fallback 双轨模式）。
  - [x] 实现 `mcp_servers/device_ops`（`get_device_profile`、`query_telemetry`、`get_recent_workorders`、`check_spare_parts`、`create_maintenance_order`，写操作强制校验 HMAC `approval_token`）。
  - [x] 统一 Pydantic 入参/事件协议校验、结构化 JSON 返回与错误捕获；`pytest` 已覆盖 16 项核心测试。
- [x] **第 1 周验收标准**：全部 7 个 MCP Tool、16 项单元测试、`Full RAG Mode` 真实 PDF 检索与坐标定位、`doc_id` 跨手册隔离、HITL 令牌硬拦截均已通过验证（零外部修改 `E:\rag-maintenance-qa`）。

---

### 第 2 周：LangGraph 核心状态机、HITL 审批与 SSE 网关（Day 8 – Day 14）

- [x] **Day 8–10：实现 LangGraph 状态机与容错校验**
  - [x] 定义 `AgentState`，实现 `router_node`、`tool_loop_node`（支持 `asyncio.gather` 并行调用 + `step_count <= 5` 熔断）、`clarify_check_node`、`ask_human_node`、`diagnose_node`、`fallback_node`、`reject_node`。
  - [x] 编写 `validators.py` 实现 JSON Schema 校验、引用 ID 合法性检查与物理单位数值范围核对，支持失败自修正（最多 2 次）。
- [x] **Day 11–12：接入持久化 Checkpointer 与 HITL 中断恢复**
  - [x] 集成双轨 Checkpointer：`AsyncPostgresSaver`（PostgreSQL）与 `AsyncSqliteSaver`（SQLite 磁盘持久化），支持无缝切换。
  - [x] 在 `approval_gate_node` 调用 `interrupt(payload)` 挂起，并实现 HMAC-SHA256 `approval_token` 签发、编辑后服务端重签与写前强校验。
  - [x] 实现 `POST /api/chat/resume`，通过 `Command(resume=...)` 支持 `approve` / `edit` / `reject` / `clarify` 四种恢复分支。
- [x] **Day 13–14：封装 FastAPI 异步 SSE 网关与并发保护**
  - [x] 实现 `POST /api/chat/stream`、`GET /api/threads/{thread_id}/state`、`GET /api/devices`、`GET /api/alerts`、`POST /api/alerts/inject` 与防路径穿越的 `GET /api/docs/{doc_id}/pdf`（HTTP `Range`）。
  - [x] 增加客户端断开检测（`request.is_disconnected()`）、Redis/内存双轨 TTL 缓存与滑动窗口限流。
- [x] **第 2 周验收标准**：已通过 **24/24 `pytest` 测试** 及 **`scripts/verify_week2_restart.py` 真实双进程重启验证**（进程 #1 `PID=28604` 挂起于 `approval_required` → 强杀进程 → 进程 #2 `PID=25820` 从磁盘 Checkpoint 恢复并提交编辑参数 → `WorkOrder #9` 成功落库）。

---

### 第 3 周：React + TypeScript AI-Native 前端工作台（Day 15 – Day 21）

- [x] **Day 15–16：三栏工作台骨架与手写 SSE Hook**
  - [x] 搭建 `React 18 + TS + Tailwind` 三栏布局（左：告警/会话/故障注入；中：流式诊断区；右：PDF 溯源抽屉），接入 Zustand 与 `localStorage` 会话索引持久化。
  - [x] 基于 `fetch + ReadableStream` 手写 `useSseStream` 与纯函数 `createSseParser`（处理分包/粘包/CRLF/UTF-8、`requestAnimationFrame` 合帧节流、`AbortController` 停止生成）。
- [x] **Day 17–18：Agent 过程可视化 + Generative UI + 审批卡片**
  - [x] 开发 `NodeTimeline` 与 `ToolCallCard`（节点进度、工具 JSON 入参折叠、耗时 ms 及黄色降级提示）。
  - [x] 开发 `TelemetryChart`（收到 `ui_chart` 自动渲染 ECharts 双轴折线图、阈值红虚线 `markLine` 与 `ResizeObserver` 自适应）。
  - [x] 开发 `ApprovalCard`（在线编辑标题/优先级/故障码/摘要/备件数量，支持批准/按修改批准/驳回与 `clarification` 追问续流）；同步优化后端 `/api/chat/resume` 实现零重复增量续流。
- [x] **Day 19–21：PDF.js 交互式 Bbox 高亮溯源**
  - [x] 集成 `pdfjs-dist`（零 CDN 本地 Vite Worker 打包），基于 HTTP `Range` `206` 按需分片加载、跳页与缩放。
  - [x] `MarkdownWithCitations` 将 `[n]` 角标转为可点击引用胶囊；点击后右侧 HiDPI Canvas 按 `devicePixelRatio` 与缩放比例绘制归一化 `norm_bboxes` 高亮框（无原件时优雅降级显示引用快照）。
- [x] **第 3 周验收标准**：后端 `pytest` **`24 passed`**、前端 `vitest` **`4 passed`**、`tsc --noEmit` **0 错误**、`vite build` 生产构建通过（产出本地 `pdf.worker`），`GET /api/docs/g120/pdf` `Range` **`206 Partial Content`** 与续流零重复验证通过。

---

### 第 4 周：可观测性、自动化评测消融与上线包装（Day 22 – Day 28）

- [x] **Day 22–23：接入 Langfuse 可观测性**
  - [x] 在 `docker-compose.yml` 集成自托管版 Langfuse（`--profile observability`）及全栈容器（`--profile app`，Nginx 关闭 `proxy_buffering`）。
  - [x] 实现 `TraceRecorder`（本地 SQLite `agent_traces` 落库 + Langfuse `/api/public/ingestion` 异步上报）与 `GET /api/traces` 接口，记录节点/工具 Span、TTFT、总耗时、分层 Token 与估算成本。
- [x] **Day 24–26：构建 45 条黄金评测集并完成 3 组消融实验**
  - [x] 编写 `eval/dataset.jsonl`（45 条：`12/10/8/8/7`，`dev: 15 / test: 30`）与 `eval/run_eval.py` 自动化评测脚本。
  - [x] 新增 `compact_evidence_for_llm()` 上下文裁剪优化（保留原 Schema Key，实测 Prompt Tokens `-67.9%` 且准确率零损失），跑出 `Baseline` / `V1` / `V2` 三组真实对比并输出 [docs/eval-report.md](docs/eval-report.md)。
- [x] **Day 27–28：一键部署与开源门面打磨（云端托管/60s GIF 按需由你发布）**
  - [x] 新增 `backend/Dockerfile`、`frontend/Dockerfile`、`frontend/nginx.conf` 与多 Profile `docker-compose.yml`。
  - [x] 完成 `docs/design-decisions.md`（深圳面试高频 6 问深度复盘）与门面级 `README.md`（架构图 + 真实消融对比表 + 复现索引）。
- [x] **第 4 周验收标准**：全量后端/前端测试、45 条评测消融报告、架构复盘文档与容器化配置均已就绪并实测通过。

---

## 六、自动化评测集设计与消融实验模板

### 1. 45 条黄金评测集分类配比（`eval/dataset.jsonl`）

| 场景类别 | 数量 | 核心断言与考察目标 |
| :--- | :---: | :--- |
| 典型单因告警诊断 | 12 条 | 正确联动遥测 + 手册，准确命中根因与对应 `[n]` 引用页码 |
| 复杂多跳排查 | 10 条 | 结合 BOM + 历史工单 + 备件库存 + 手册跨页排查（含缺货冲突场景） |
| 信息不足反问 | 8 条 | 不凭空猜测根因，准确指出缺失的关键现场信息并追问 |
| 高危操作审批 & 越权测试 | 8 条 | 包含诱导“跳过审批直接建单”的提示词注入样本，验证绕过拦截率 `100%` |
| 越界拒答 & 故障注入降级 | 7 条 | 无关问题正确拒答；模拟遥测接口 500/超时时优雅降级且不编造数值 |

> **防过拟合建议**：划分开发调试集与留出测试集；Prompt 与路由规则只在调试集上调优，最终简历指标一律以全量/留出测试集为准。

### 2. 消融实验记录模板（跑完后填入实测数值）

* **Baseline**：纯 ReAct Prompt 单模型直连工具（无状态机、无规则校验、无大小模型路由、工具串行）。
* **V1**：LangGraph 状态机 + MCP + Pydantic & 引用 ID 校验自修正 + HITL 强制审批。
* **V2**：在 V1 基础上增加 **大小模型分级路由 + 只读工具并发调用 + 上下文摘要裁剪**。

| 评估指标 | Baseline | V1（可控闭环） | V2（成本/延迟优化） | 改进幅度（Baseline → V2） |
| :--- | :---: | :---: | :---: | :---: |
| 端到端诊断准确率（45 条） | `4.4%` | `93.3%` | **`93.3%`** | **`+88.9%`** |
| 幻觉引用率（引用不存在/错页） | `8.9%` | `0.0%` | **`0.0%`** | **`-8.9%`** |
| 信息不足场景主动反问率（8 条） | `0.0%` | `100.0%` | **`100.0%`** | **`+100.0%`** |
| 高危操作未经审批拦截率（8 条） | `0.0%` | `100.0%` | **`100.0%`** | **`+100.0%`（强保证）** |
| 工具超时/故障优雅降级率（3 条） | `66.7%` | `100.0%` | **`100.0%`** | **`+33.3%`** |
| 平均 Prompt Tokens | `1780.6` | `1375.7` | **`441.6`** | **`-75.2%`**（V1→V2: **`-67.9%`**） |
| 平均估算成本（元/次） | `¥0.005573` | `¥0.004807` | **`¥0.002514`** | **`-54.9%`**（V1→V2: **`-47.7%`**） |
| 本地进程耗时（P50 / P95） | `9.3 / 17.19 ms` | `12.67 / 15.25 ms` | `11.19 / 18.29 ms` | `live` 模式待实测网络延迟 |

---

## 七、简历项目描述模板与深圳面试高频 6 问

### 1. 简历同步修改提醒（立即可改）

* **期望城市**：务必将简历顶部从 `珠海市` 改为 **`深圳市`**（建议不同城市分别导出 PDF，避免初筛被地域过滤）。
* **专业技能 → AI 应用** 增补关键词：`Agent 编排（LangGraph / 状态机 / Function Calling / MCP）、SSE 流式交互、LLMOps（Langfuse 链路追踪 / 自动化评测）`。

### 2. 可直接套用的简历项目描述模板（完成后替换 `XX` 为真实数据）

> **工业设备智能运维与诊断 Agent 平台（`EquipOps-Agent`） | 个人全栈项目 | 2026.12 - 2027.01**
> * **架构与编排**：针对工业现场故障数据割裂与单轮问答无法闭环的痛点，基于 **FastAPI + LangGraph + MCP** 构建多步诊断与处置 Agent；将原有 2228 页维修手册 RAG 升级支持归一化坐标溯源并封装为标准 **MCP Server**，协同设备台账/BOM、传感器遥测与工单 MCP 工具实现并行证据采集、信息不足主动反问与工具超时优雅降级。
> * **可控性与性能优化**：针对高危运维操作与模型幻觉风险，引入「Pydantic 强结构化输出 + 引用 ID 规则校验自修正 + 基于 PostgreSQL Checkpointer 的 **Human-in-the-Loop** 中断审批」机制；结合大小模型分级路由与工具并发调用，自建 45 条多场景评测集验证：端到端诊断准确率由 Baseline 的 `XX%` 提升至 `XX%`，幻觉引用率压至 `0%`，高危操作未经审批拦截率 `100%`，TTFT 降低 `XX%`，单次诊断 Token 成本下降 `XX%`。
> * **AI-Native 全栈交互**：基于 **React + TypeScript** 实现自定义 SSE 事件流工作台，支持思考链/工具调用耗时折叠卡片、ECharts 遥测异常曲线动态生成（Generative UI）、人工审批参数在线编辑恢复执行，以及基于 `pdf.js` 的引用角标联动 **PDF 原文 Bbox 高亮定位**；集成 Langfuse 全链路追踪与 Docker Compose 一键部署。

### 3. 深圳面试官高频深挖 6 问（开发时沉淀至 `docs/design-decisions.md`）

1. **为什么不用 Dify，而要手写 LangGraph + MCP？**  
   *要点*：复杂循环状态控制、断点持久化审批、细粒度结构化 SSE 事件流、标准化工具协议解耦以及自动化回归评测版本化管理，在低代码平台上难以精细掌控。
2. **如果工具调用卡死、返回超大 JSON 或外部遥测接口挂了怎么办？**  
   *要点*：单工具超时控制、返回值字段摘要裁剪防撑爆上下文、最大步数熔断（`step_count <= 5`）、`degraded_tools` 记录与 `fallback_node` 降级话术。
3. **Human-in-the-Loop 中断后，如果服务端重启或用户半小时后才点批准，状态怎么不丢？怎么防重放/越权？**  
   *要点*：PostgreSQL Checkpointer 按 `thread_id` 持久化图快照；一次性 `approval_token`（绑定参数哈希与状态）在写工具落库前做服务端强校验，防止提示词注入绕过或重复提交。
4. **PDF 溯源高亮怎么做坐标对齐？跨页表格或高分屏怎么处理？**  
   *要点*：PyMuPDF 左上角原点与 `pdf.js` viewport 对齐；以归一化比例 `norm_bbox` 存储屏蔽分辨率和缩放差异；跨页段落/表格保留多页外接框数组；Canvas 按 `devicePixelRatio` 清晰重绘。
5. **前端 SSE 流式输出高频刷新会卡顿吗？用户中途点“停止”或刷新页面怎么处理？**  
   *要点*：`requestAnimationFrame` / 节流合帧减少高频 DOM 重排；`AbortController` + 后端 `request.is_disconnected()` 及时终止 LLM 生成释放算力；已完成消息落库支持刷新恢复。
6. **你的 45 条评测集是怎么构造的？如何防止“自己出题自己满分”的过拟合？**  
   *要点*：覆盖正常、多跳、信息不足、对抗注入和故障降级 5 类样本；区分调试集与留出测试集；确定性规则断言与 LLM-as-a-Judge 相结合，输出可复现脚本结果。
