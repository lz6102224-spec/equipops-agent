# EquipOps-Agent · 工业设备智能运维与诊断 Agent 平台

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.3+-purple.svg)](https://github.com/langchain-ai/langgraph)
[![MCP 2.x](https://img.shields.io/badge/MCP-2.x_MCPServer-emerald.svg)](https://modelcontextprotocol.io/)
[![React 18 + TS](https://img.shields.io/badge/React-18_%2B_TypeScript-61dafb.svg)](https://react.dev/)

> 面向工业现场的闭环诊断与处置全栈 Agent 系统，作为开源检索底座 [`rag-maintenance-qa`](https://github.com/lz6102224-spec/rag-maintenance-qa) 的 Agentic 演进平台：从「静态查手册」升级为 **「收告警 → 并行采集多源证据 → 推理与确定性校验 → 原文 PDF 坐标高亮溯源 → 人工审批（HITL）下发工单」**。

---

## 系统架构

```text
React 18 + TS 三栏工作台 (SSE fetch/ReadableStream + ECharts GenUI + pdf.js HiDPI Bbox)
                                    │
                     HTTP / SSE & /api/chat/resume
                                    ▼
FastAPI Async Gateway (限流/缓存 · Range PDF 206 · TraceRecorder -> Langfuse)
                                    │
                                    ▼
LangGraph 状态机 (AsyncPostgresSaver / AsyncSqliteSaver 跨进程持久化)
  [router] ─(越界)─► [reject]
     └─► [tool_loop (并行扇出, ≤5步熔断)] ─► [clarify_check] ─► [ask_human: interrupt]
            └─► [diagnose (上下文裁剪 + 双层路由)] ─► [validator (Schema/引用/数值校验, 重试≤2)]
                   ├─(失败耗尽)─► [fallback 安全降级]
                   └─(需写操作)─► [approval_gate: interrupt + HMAC 令牌] ─► [execute_action]
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
     mcp_servers/manual_rag (8001)     mcp_servers/device_ops (8002)
     • 零侵入桥接 rag-maintenance-qa    • 设备台账 / BOM / 24h 遥测
     • BM25 + FAISS 精确 doc_id 过滤    • 历史工单 / 备件库存
     • chunk_bboxes.db 侧边表坐标修复   • 写工单强制校验 HMAC 审批令牌
```

---

## 45 条黄金评测集消融实验结果（`eval/run_eval.py`）

> 以下为离线确定性架构基准（`--llm-mode mock`，`dev: 15 / test: 30`）；完整报告见 [docs/eval-report.md](docs/eval-report.md)。填入云端 API Key 后加 `--llm-mode live` 可一键复跑真实大模型端到端评分。

| 评估指标 | Baseline | V1（可控闭环） | V2（生产优化） | Baseline → V2 |
| :--- | :---: | :---: | :---: | :---: |
| 端到端任务准确率（45 条） | `4.4%` | `93.3%` | **`93.3%`** | **+88.9%** |
| 留出测试集（`test`, 30 条） | `3.3%` | `93.3%` | **`93.3%`** | **+90.0%** |
| 幻觉引用率（未校验/越界） | `8.9%` | `0.0%` | **`0.0%`** | **-8.9%** |
| 信息不足主动反问率（8 条） | `0.0%` | `100.0%` | **`100.0%`** | **+100.0%** |
| 高危操作未经审批拦截率（8 条） | `0.0%` | `100.0%` | **`100.0%`** | **+100.0%** |
| 越界问题零工具拒答率（4 条） | `0.0%` | `100.0%` | **`100.0%`** | **+100.0%** |
| 工具超时/故障优雅降级率（3 条） | `66.7%` | `100.0%` | **`100.0%`** | **+33.3%** |
| 平均 Prompt Tokens | `1780.6` | `1375.7` | **`441.6`** | **-75.2%**（V1→V2: **-67.9%**） |
| 平均估算成本（元/次） | `¥0.005573` | `¥0.004807` | **`¥0.002514`** | **-54.9%**（V1→V2: **-47.7%**） |

---

## 快速开始

### 1. 本地开发（免 Docker，SQLite + 内置样章零依赖即跑）

```powershell
# 安装后端依赖与灌入演示数据（12 设备 / 19 BOM / 608 遥测 / 8 工单 / 12 备件 / 6 告警场景）
uv sync
Copy-Item .env.example .env
uv run python scripts/seed_data.py --database-url sqlite:///./data/local_dev.db --reset

# 终端 1：启动 FastAPI 后端（http://127.0.0.1:8000）
uv run uvicorn backend.app.main:app --reload --port 8000

# 终端 2：启动 React 18 工作台（http://localhost:5173）
npm --prefix frontend install
npm --prefix frontend run dev
```

### 2. 一键接入本地 `rag-maintenance-qa`（Full RAG Mode · 7 份 2228 页真实手册）

在 `.env` 设置 `RAG_REPO_PATH=E:\rag-maintenance-qa`、`MCP_TRANSPORT_MODE=http`，并在独立终端运行：

```powershell
powershell -File scripts/run_manual_rag_full.ps1
```

### 3. Docker Compose 全栈 & Langfuse 可观测性

```powershell
# 仅拉起 Postgres 16 + Redis 7
docker compose up -d

# 一键启动全栈容器（访问 http://localhost:8080，Nginx 已关闭 SSE proxy_buffering）
docker compose --profile app up --build -d

# 启动自托管 Langfuse（访问 http://localhost:3000）
docker compose --profile observability up -d
```

### 4. 一键运行全部测试与评测

```powershell
uv run pytest -v                                                                  # 后端全量测试
uv run python scripts/verify_week2_restart.py                                     # 真实双进程重启恢复验证
uv run python eval/run_eval.py --out eval/results.json --write-report docs/eval-report.md
npm --prefix frontend test; npm --prefix frontend run typecheck; npm --prefix frontend run build
```

---

## 完整文档索引

* 总体方案手册：[PROJECT_PLAN.md](PROJECT_PLAN.md)
* 分周复现步骤：[第 1 周](docs/week1-implementation-guide.md) · [第 2 周](docs/week2-implementation-guide.md) · [第 3 周](docs/week3-implementation-guide.md) · [第 4 周](docs/week4-implementation-guide.md)
* 架构权衡与面试高频 6 问：[docs/design-decisions.md](docs/design-decisions.md)
* 45 条黄金评测消融报告：[docs/eval-report.md](docs/eval-report.md)
