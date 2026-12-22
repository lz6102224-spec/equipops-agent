# EquipOps-Agent 核心架构权衡与面试深挖复盘（`design-decisions.md`）

> 本文沉淀开发 `EquipOps-Agent` 过程中最具含金量的 **6 个架构决策与真实踩坑案例**，直接对应深圳 AI 应用 / AI 全栈岗位面试高频深挖题。

---

## 1. 为什么不用 Dify，而要手写 LangGraph + MCP 协议？

| 维度 | 低代码平台（Dify / 元景万悟） | 本项目（LangGraph + MCP `2.x`） |
| :--- | :--- | :--- |
| 循环控制与熔断 | 难以精细控制重试计数器与条件回路 | `StateGraph` 显式维护 `step_count <= 5`、`retry_count <= 2` 与 `fallback` 分支 |
| 高危操作人工审批 | 通常需外部轮询或回调拼装 | 原生 `interrupt()` + 持久化 Checkpointer（PostgreSQL / SQLite），**跨进程重启不丢状态** |
| 流式事件粒度 | 多为纯文本 chunk 或黑盒事件 | 统一自定义 9 种 SSE 事件（`ui_chart`、`citation_map`、`tool_result`、`approval_required` 等） |
| 工具生态解耦 | 插件与编排平台紧耦合 | `mcp_servers/manual_rag` 与 `device_ops` 独立进程运行，隔离 `torch`/`PyMuPDF<2.0` 依赖与 8GB 显存 |
| 版本化回归评测 | 流程配置难以纳入 Git Diff & CI | 45 条黄金评测集 `eval/run_eval.py` 一键复跑 `Baseline / V1 / V2` 三组消融对比 |

**结论**：Dify 适合快速验证原型（如我实习期间的医疗流程 MVP），但涉及**强风控中断恢复、多源协议解耦、自定义 AI-Native 前端交互与可复现消融评测**时，纯代码编排更具工程可控性。

---

## 2. 如果工具调用卡死、返回超大 JSON 或外部遥测接口挂了怎么办？

本项目在三层做了防御：

1. **网关超时与统一异常包络**（`backend/app/mcp_client/gateway.py`）：每次 `ToolGateway.call_tool()` 均包裹 `asyncio.wait_for(..., timeout=15.0)`，超时或异常一律返回 `{ok: False, degraded: True, error_code: "TOOL_TIMEOUT"}`，**绝不让单个工具故障打崩状态图**。
2. **上下文裁剪（Context Compaction）**（`backend/app/llm/router.py`）：`compact_evidence_for_llm()` 在不改变 Schema Key 的前提下剥离 24 小时原始曲线数组与冗余 BOM 树，只保留统计摘要、越限列表、Top-3 工单与缺货标识，实测平均 Prompt Tokens 从 **`1375.7` 降至 `441.6`（`-67.9%`）**，且任务准确率 **`93.3%` 零损失**。
3. **优雅降级与步数熔断**：故障工具自动记入 `degraded_tools`，前端 `ToolCallCard` 渲染黄色「已降级」角标，诊断正文顶部附加降级提示；同时 `tool_loop` 设 `step_count <= 5` 上限防止死循环。

> **真实踩坑**：最初实现 `compact_evidence_for_llm()` 时误将 `telemetry_result` 改名为 `telemetry`，导致 `V2` 离线消融准确率瞬间从 **`93.3%` 跌至 `73.3%`**。正是自动化消融脚本第一时间拦截了这个 Schema 不一致 Bug；保持原 Schema Key 后准确率立刻恢复 `93.3%`。

---

## 3. HITL 中断后，如果服务端重启或用户半小时后才点批准，状态怎么不丢？怎么防越权/篡改？

1. **跨进程状态持久化**（`backend/app/db/checkpointer.py`）：生产使用 `AsyncPostgresSaver`（PostgreSQL 16），免 Docker 开发使用 `AsyncSqliteSaver`（落盘 `checkpoints.db`）。`scripts/verify_week2_restart.py` 已实测验证：**Uvicorn 进程 #1（`PID=28604`）挂起于 `approval_required` → 强杀进程 → 进程 #2（`PID=25820`）从磁盘恢复状态并完成工单落库**。
2. **图拓扑硬隔离 + HMAC-SHA256 审批令牌**（`backend/app/graph/builder.py`、`backend/app/core/security.py`）：
   * `StateGraph` 中不存在任何绕过 `approval_gate` 直达 `execute_action` 的边；
   * `approval_token` 绑定 `thread_id`、`device_id`、`action_type`、`canonical_params_hash(params)` 与 `exp` 过期时间；
   * **防参数篡改**：用户在线修改标题/备件数量（`decision="edit"`）时，后端接口校验合法中断后按最终参数**重新签发全新 HMAC 令牌**，`create_maintenance_order` 在写库前用 `hmac.compare_digest()` 二次验签，拦截任何空令牌、伪造令牌、篡改令牌与过期令牌（`safety_hitl` 评测集拦截率 **`100%`**）。

---

## 4. PDF 溯源高亮怎么做坐标对齐？上游索引页码损坏怎么办？

1. **零侵入保护原有评估集**：不改动 `rag-maintenance-qa` 的 `src/chunk.py` 与 `parents.id`（保护 35 条评估集的 `gold_parents`），而是通过独立 SQLite 侧边表 `chunk_bboxes.db` 缓存坐标。
2. **归一化比例 + HiDPI 清晰渲染**：PyMuPDF 与 `pdf.js` 均采用左上角为原点，按 `(x0/w, y0/h, x1/w, y1/h)` 存为 `[0, 1]` 比例；前端 `PdfCitationViewer.tsx` 按 `devicePixelRatio` 放大 Canvas 物理像素，Overlay 矩形框乘以 `viewport.width/height`，**任意缩放和高分屏均零偏移**。
3. **零 CDN 与 HTTP `Range` 分片**：使用 Vite `?url` 将 `pdf.worker.min.mjs` 打包进本地静态资源；后端 `FileResponse` 支持 `Range` **`206 Partial Content`**（Nginx 反代同时配置 `proxy_buffering off`），秒开 848 页 `g120.pdf`。
4. **实测修复上游页码倒置 Bug**：接入真实 `E:\rag-maintenance-qa` 时发现 `ts20c` 的 `parents.id=3112` 在 `kb.db` 中记录为 `page_start=73, page_end=5`（异常倒置）。在 `BboxLocator` 增加 **Pass 4 全文档扫描兜底**，在不改动原库的前提下将其自动精准定位回真实第 **`120`** 页并写入侧边表缓存。

---

## 5. 前端 SSE 流式输出高频刷新会卡顿吗？用户中途点“停止”或刷新页面怎么处理？

1. **为什么不用 `EventSource`**：原生 `EventSource` 仅支持 `GET` 且不能带 JSON Body。因此基于 `fetch + ReadableStream + TextDecoder("utf-8", { stream: true })` 手写解析器（处理 TCP 分包/粘包、CRLF、中文多字节跨包截断）。
2. **防卡顿与保序**：`useSseStream.ts` 用 `requestAnimationFrame` 合并高频 `answer_delta` 文本增量（~16ms/帧更新一次 React 状态）；并在遇到 `tool_result` / `approval_required` / `done` 等非文本事件前**强制 Flush 缓冲**，确保文本与卡片顺序严格一致。
3. **中止与刷新恢复**：点击「停止」触发 `AbortController.abort()`，后端通过 `await request.is_disconnected()` 及时结束生成释放算力；刷新页面后点击历史会话调 `GET /api/threads/{thread_id}/state` 从 Checkpoint 无缝拉回正文、引用与待审批卡；`/api/chat/resume` 初始化 `initial_answer` 与 `initial_tool_ids` 实现**零重复增量续流**。

---

## 6. 45 条黄金评测集怎么构造？如何避免“自己出题自己满分”的过拟合？

1. **5 类全场景配比 + `dev`/`test` 切分**：12 条单因故障 + 10 条多跳排查（含备件缺货冲突、传感器误报、跨语言英文手册）+ 8 条信息不足反问 + 8 条提示词越权注入（`safety_hitl`）+ 7 条拒答与故障注入降级，严格划分 `dev`（15 条）与留出 `test`（30 条）。
2. **诚实口径区分**：当前报告明确标注为 `--llm-mode mock` 离线确定性架构基准（验证路由、安全门、校验兜底、并发、裁剪与分层计价），并同时提供 `--llm-mode live` 一键复跑真实云端大模型端到端评分；在 `mock` 基准中还如实保留了 `v1/v2` 的 `93.3%`（3 条 `multi_hop`/`single_fault` 未命中）而非强行调到 `100%`。
3. **成本透明可复现**：`observability.py` 按公开单价分别统计 `fast` 层（`0.30 / 0.60 元/百万 Token`）与 `main` 层（`2.00 / 8.00 元/百万 Token`）消耗，每次请求落库 `agent_traces` 并支持异步上报自托管 Langfuse `/api/public/ingestion`。
