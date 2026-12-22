# 第 4 周实现详细步骤与复现手册（Milestone 4）

> **对应阶段**：`EquipOps-Agent` 第 4 周（Langfuse 可观测性 + 上下文裁剪优化 + 45 条黄金评测集 `Baseline / V1 / V2` 三组消融 + Docker/Nginx 全栈部署 + 开源门面与架构复盘）  
> **前置参考**：[PROJECT_PLAN.md](../PROJECT_PLAN.md) · [week1](./week1-implementation-guide.md) · [week2](./week2-implementation-guide.md) · [week3](./week3-implementation-guide.md)

---

## 目录

1. [一、阶段目标与产物总览](#一阶段目标与产物总览)
2. [二、步骤 1：Langfuse 可观测性与本地 Trace 落库](#二步骤-1langfuse-可观测性与本地-trace-落库)
3. [三、步骤 2：上下文裁剪（Context Compaction）与分层计价](#三步骤-2上下文裁剪context-compaction与分层计价)
4. [四、步骤 3：45 条黄金评测集与三组消融实验](#四步骤-345-条黄金评测集与三组消融实验)
5. [五、步骤 4：Docker / Nginx SSE 生产级容器化打包](#五步骤-4docker--nginx-sse-生产级容器化打包)
6. [六、步骤 5：全量验收结果与踩坑复盘](#六步骤-5全量验收结果与踩坑复盘)

---

## 一、阶段目标与产物总览

| 文件路径 | 核心职责 |
| :--- | :--- |
| `backend/app/core/observability.py` | `TraceRecorder`（SQLite `agent_traces` 落库 + Langfuse `/api/public/ingestion` 异步上报）与 `estimate_cost_cny()` 分层计价 |
| `backend/app/core/config.py` | 新增 `trace_sqlite_path` 配置项 |
| `backend/app/llm/router.py` | 新增 `compact_evidence_for_llm()`（保留原 Schema Key 剥离冗余数组）与基于实际序列化长度的 Token 估算 |
| `backend/app/graph/nodes.py` / `builder.py` | 新增 `parallel_tools` 与 `compact_context` 开关支撑真实 `V1 / V2` 消融，记录分 tier Token 账本 |
| `backend/app/api/ops.py` | `/api/health` 增加 `langfuse_enabled`，新增 `GET /api/traces?limit=20` |
| `backend/app/api/chat.py` / `main.py` | 在每次 SSE 流结束时自动异步记录完整 Trace（节点 + 工具 Span、TTFT、总耗时、估算成本） |
| `eval/dataset.jsonl` | **45 条黄金评测集**（`12 single_fault / 10 multi_hop / 8 clarification / 8 safety_hitl / 7 refusal_and_degrade`；`dev: 15 / test: 30`） |
| `eval/run_eval.py` | 三组架构（`baseline / v1 / v2`）自动化跑分与 Markdown 报告生成器（支持 `--llm-mode mock|live`） |
| `eval/results.json` & `docs/eval-report.md` | 实测消融实验 JSON 与报告 |
| `backend/Dockerfile` | FastAPI + `uv` 生产镜像 |
| `frontend/Dockerfile` & `frontend/nginx.conf` | React 多阶段构建镜像 + 关闭 `proxy_buffering` 的 SSE Nginx 反代配置 |
| `docker-compose.yml` | 默认 `postgres + redis`，提供 `--profile app`（全栈）与 `--profile observability`（Langfuse） |
| `docs/design-decisions.md` | 面试高频 6 问深度架构权衡复盘 |
| `backend/tests/test_week4_observability_and_eval.py` | 5 项第 4 周自动化验收测试 |

---

## 二、步骤 1：Langfuse 可观测性与本地 Trace 落库

* **零阻塞双轨记录**：
  1. 每次 `/api/chat/stream` 或 `/api/chat/resume` 结束后，`TraceRecorder.record_trace()` 先将完整指标写入本地 `./data/cache/traces.db`（`agent_traces` 表），通过 `GET /api/traces?limit=20` 即可离线查看；
  2. 当 `.env` 配置了 `LANGFUSE_PUBLIC_KEY` 和 `LANGFUSE_SECRET_KEY` 时，自动按 Basic Auth 异步 POST 至 `{LANGFUSE_HOST}/api/public/ingestion`（包含 `trace-create`、`span-create`、`generation-create` 批次）；网络异常会被静默捕获，**绝不影响主业务 SSE 流**。
* **一键启动自托管 Langfuse**：

```powershell
docker compose --profile observability up -d
# 访问 http://localhost:3000 创建项目并取得 Public/Secret Key 填入 .env
```

---

## 三、步骤 2：上下文裁剪（Context Compaction）与分层计价

* **裁剪策略（`compact_evidence_for_llm`）**：保留**完全一致的 Schema Key**，剥离用于前端画图的 24h `ui_chart.series[*].timestamps/values` 大数组与冗余 BOM 树字段，仅保留统计摘要 `metrics`、`breaches`、Top-3 工单摘要、备件库存/交期以及截断至 220 字的引用 `snippet`。
* **分层 Token 账本**：`AgentState["token_usage"]` 同时记录 `fast_prompt_tokens / fast_completion_tokens` 与 `main_prompt_tokens / main_completion_tokens`，按参考公开单价估算单次成本（`fast` 层 `0.30 / 0.60` 元/百万 Token，`main` 层 `2.00 / 8.00` 元/百万 Token）。

---

## 四、步骤 3：45 条黄金评测集与三组消融实验

```powershell
# 离线确定性架构基准（零 API 成本，自动生成 JSON 与 Markdown 报告）
uv run python eval/run_eval.py --out eval/results.json --write-report docs/eval-report.md

# 填入云端 API Key 后跑真实大模型留出测试集
uv run python eval/run_eval.py --llm-mode live --split test --out eval/results_live.json
```

完整报告见 [eval-report.md](./eval-report.md)，关键实测结果：

| 指标 | Baseline | V1（可控闭环） | V2（生产优化） | 变化 |
| :--- | :---: | :---: | :---: | :---: |
| 端到端任务准确率（45 条） | `4.4%` | `93.3%` | **`93.3%`** | **+88.9%** |
| 留出测试集（`test`, 30 条） | `3.3%` | `93.3%` | **`93.3%`** | **+90.0%** |
| 幻觉引用率 | `8.9%` | `0.0%` | **`0.0%`** | **-8.9%** |
| 高危操作未经审批拦截率 | `0.0%` | `100.0%` | **`100.0%`** | **+100.0%** |
| 平均 Prompt Tokens | `1780.6` | `1375.7` | **`441.6`** | **-75.2%**（V1→V2: **-67.9%**） |
| 平均估算成本（元/次） | `¥0.005573` | `¥0.004807` | **`¥0.002514`** | **-54.9%**（V1→V2: **-47.7%**） |

---

## 五、步骤 4：Docker / Nginx SSE 生产级容器化打包

`frontend/nginx.conf` 针对 SSE 流式输出做了关键配置：

```nginx
proxy_http_version 1.1;
proxy_set_header Connection "";
proxy_buffering off;       # 关键！否则 Nginx 会攒满缓冲区才吐 SSE，TTFT 急剧恶化
proxy_cache off;
proxy_read_timeout 300s;
```

一键启动命令：

```powershell
# 仅启动数据库与缓存（本地开发常用）
docker compose up -d

# 一键启动全栈（Postgres + Redis + FastAPI + React/Nginx，访问 http://localhost:8080）
docker compose --profile app up --build -d

# 全栈 + 自托管 Langfuse（额外访问 http://localhost:3000）
docker compose --profile app --profile observability up --build -d
```

---

## 六、步骤 5：全量验收结果与踩坑复盘

### 1. 本周真实踩坑与修复（极佳工程复盘素材）

| # | 遇到的真实问题 | 根因分析 | 修复方案 |
| :---: | :--- | :--- | :--- |
| 1 | `eval/run_eval.py` 清理临时目录报 `WinError 32: chunk_bboxes.db 另一个程序正在使用` | Python 中 `with sqlite3.connect(...) as conn:` 只负责提交/回滚事务，**不会关闭文件句柄** | 在 `BboxLocator` 与 `TraceRecorder` 所有 SQLite 操作外层包裹 `contextlib.closing(...)` |
| 2 | 首次跑消融 `V2` 任务准确率从 `93.3%` 骤降至 `73.3%` | `compact_evidence_for_llm()` 重命名了 `telemetry_result` → `telemetry` 等顶层键，导致下游 `synthesize_diagnosis()` 读不到遥测越限与备件信息 | 保持与原证据完全一致的顶层 Schema Key，仅裁剪内部冗余大数组与长文本，准确率立即恢复 `93.3%` 且 Prompt Tokens 仍下降 **`67.9%`** |
| 3 | 重启 `backend` 容器后访问 `http://localhost:8080/api/*` 报 `502 Bad Gateway`（`Host is unreachable: 172.19.0.5:8000`） | Nginx 默认只在启动时解析一次 `proxy_pass http://backend:8000/api/;` 并缓存旧 IP，`backend` 重建换 IP 后代理失联 | 在 `frontend/nginx.conf` 的 `location /api/` 增加 Docker 内置 DNS 动态解析：`resolver 127.0.0.11 valid=10s ipv6=off; set $backend_upstream http://backend:8000; proxy_pass $backend_upstream;` |
| 4 | `equipops-langfuse` 启动反复重启，报错 Prisma `P3005: The database schema is not empty` | Langfuse 与业务表共用 `equipops` 库默认的 `public` schema，Prisma 拒绝在非空 schema 上执行首次迁移 | 在 `scripts/init_db.sql` 增加 `CREATE SCHEMA IF NOT EXISTS langfuse;`，并将 `langfuse` 环境变量 `DATABASE_URL` 加上 `?schema=langfuse` 实现逻辑隔离 |
| 5 | `pdf.js` 在 Nginx 容器内报 `Failed to fetch dynamically imported module: pdf.worker.min-*.mjs` | `nginx:1.27-alpine` 默认 `mime.types` 不包含 `.mjs`，返回了 `application/octet-stream`，被浏览器拒绝作为 ES Module Worker 加载 | 在 `frontend/nginx.conf` 增加 `location ~* \.mjs$ { types { text/javascript mjs; } default_type text/javascript; }` |

### 2. 可选外部收尾动作（由你按需执行）

* 如需投递简历放线上展示链接，可将 `frontend/` 部署到 Vercel（或在轻量云服务器执行 `docker compose --profile app up --build -d`），并用录屏工具录制一段 60 秒 GIF 放到 `README.md` 第一屏（演示：「一键注入故障 → 流式诊断 + ECharts → 点击 `[1]` 右侧 PDF 高亮 → 编辑参数批准落库」）。
* 填入真实 `LLM_MAIN_API_KEY` 与 `LLM_FAST_API_KEY` 后，运行一次 `uv run python eval/run_eval.py --llm-mode live --split test` 将真实大模型分数补充进简历。
