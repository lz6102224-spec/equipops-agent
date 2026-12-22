# 第 3 周实现详细步骤与复现手册（Milestone 3）

> **对应阶段**：`EquipOps-Agent` 第 3 周（React 18 + TypeScript + Tailwind CSS 三栏 AI-Native 工作台 + 手写 SSE 流式客户端 + ECharts 动态图表 + HITL 可编辑审批卡 + `pdf.js` 原文 Bbox 高亮溯源）  
> **文档目的**：完整记录前端工程搭建、核心交互原理、坐标对齐公式、后端联调微调、可复现启动命令、实测验收结果与踩坑修复。  
> **前置参考**：[PROJECT_PLAN.md](../PROJECT_PLAN.md) · [week1-implementation-guide.md](./week1-implementation-guide.md) · [week2-implementation-guide.md](./week2-implementation-guide.md)

---

## 目录

1. [一、三栏工作台架构与文件清单](#一三栏工作台架构与文件清单)
2. [二、步骤 1：后端续流去重与 CORS Range 响应头微调](#二步骤-1后端续流去重与-cors-range-响应头微调)
3. [三、步骤 2：Vite + React 18 + TS + Tailwind v3 与零 CDN `pdf.js` Worker](#三步骤-2vite--react-18--ts--tailwind-v3-与零-cdn-pdfjs-worker)
4. [四、步骤 3：手写 `fetch + ReadableStream` SSE 客户端与 Zustand 状态归约](#四步骤-3手写-fetch--readablestream-sse-客户端与-zustand-状态归约)
5. [五、步骤 4：Generative UI、HITL 可编辑审批卡与 `pdf.js` Bbox 高亮](#五步骤-4generative-uihitl-可编辑审批卡与-pdfjs-bbox-高亮)
6. [六、步骤 5：本地联调启动、全量验收与踩坑复盘](#六步骤-5本地联调启动全量验收与踩坑复盘)

---

## 一、三栏工作台架构与文件清单

### 1. 三栏布局

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ HeaderBar: EquipOps-Agent | 在线状态(ckpt/llm/RAG) | 降级模拟开关 | 手册溯源 │
├──────────────┬────────────────────────────────────────┬──────────────────────┤
│ AlertSidebar │ ChatWorkspace                          │ PdfCitationViewer    │
│ • 6 个预设   │ • NodeTimeline (LangGraph 节点进度条)  │ • pdfjs-dist Range   │
│   故障注入   │ • ToolCallCard (折叠入参/耗时/降级标)  │   分片按需加载       │
│ • 仅注入 /   │ • TelemetryChart (ECharts 异常阈值线)  │ • HiDPI Canvas 渲染  │
│   注入并诊断 │ • MarkdownWithCitations ([1] 可点击)   │ • norm_bboxes 覆盖层 │
│ • 会话历史   │ • ApprovalCard (可编辑参数 / 追问恢复) │   缩放/高分屏不偏移  │
│   (持久化恢复)│ • 性能尾栏 (TTFT/总耗时/Token/降级)   │ • 缺原件快照兜底     │
│              │ • 底部输入框 (设备选择 / 发送 / 停止)  │                      │
└──────────────┴────────────────────────────────────────┴──────────────────────┘
```

### 2. 第 3 周新增/更新文件清单

| 文件路径 | 核心职责 |
| :--- | :--- |
| `backend/app/api/chat.py` | 为 `_stream_graph_run` 增加 `initial_answer` 与 `initial_tool_ids`，避免 `/api/chat/resume` 重复推送历史正文与工具卡 |
| `backend/app/main.py` | `CORSMiddleware` 增加 `expose_headers`（`Accept-Ranges` / `Content-Range` / `Content-Length`）支持跨域 PDF Range |
| `frontend/package.json` | React 18、TS 5.7、Vite 6、Tailwind 3.4、Zustand 5、ECharts 5.5、`pdfjs-dist` 4.8、Vitest 2.1 |
| `frontend/vite.config.ts` | 开发代理 `/api → http://127.0.0.1:8000` |
| `frontend/vitest.config.ts` | 独立 Vitest 配置（避开 Vite 6 与 Vitest 2 内嵌 Vite 类型冲突） |
| `frontend/src/vite-env.d.ts` | 引入 `vite/client` 类型声明，支持 `*.mjs?url` 静态资源导入 |
| `frontend/src/types/protocol.ts` | 与后端 `protocol.py` 严格对齐的 TS 类型定义 |
| `frontend/src/lib/sseParser.ts` | 纯函数增量 SSE 帧解析器（分包/粘包/CRLF/畸形 JSON 容错） |
| `frontend/src/lib/api.ts` | 封装 REST API 请求与 `getPdfUrl(docId)` |
| `frontend/src/stores/useWorkbenchStore.ts` | Zustand 全局状态管理 + 纯归约函数 `reduceSessionEvent` + `localStorage` 会话列表持久化 |
| `frontend/src/hooks/useSseStream.ts` | 手写 `fetch + ReadableStream` 流式 Hook + `requestAnimationFrame` 合帧节流 + `AbortController` 中止 |
| `frontend/src/components/HeaderBar.tsx` | 顶部状态栏（后端健康徽章、一键“降级模拟”开关、手册抽屉开关） |
| `frontend/src/components/AlertSidebar.tsx` | 6 类故障注入卡片 + 会话历史列表（点击自动调 `/api/threads/{id}/state` 恢复） |
| `frontend/src/components/NodeTimeline.tsx` | LangGraph 状态机节点进度条 |
| `frontend/src/components/ToolCallCard.tsx` | 可折叠工具调用卡片（耗时 ms、JSON 入参、黄色「已降级」角标） |
| `frontend/src/components/TelemetryChart.tsx` | ECharts 动态双轴折线图（红虚线阈值 `markLine`、越限标红点、`ResizeObserver`） |
| `frontend/src/components/MarkdownWithCitations.tsx` | 流式无闪烁 Markdown 渲染 + `[1][2]` 引用胶囊按钮 + 底部来源芯片栏 |
| `frontend/src/components/ApprovalCard.tsx` | 可编辑 HITL 审批卡片（标题/等级/故障码/摘要/备件数量增删）与 `clarification` 追问卡 |
| `frontend/src/components/PdfCitationViewer.tsx` | `pdf.js` 本地 Worker + Range 分片加载 + HiDPI Canvas + `norm_bboxes` 动态高亮层 |
| `frontend/src/components/ChatWorkspace.tsx` | 中间对话诊断主工作区 + 性能/Token 指标尾栏 + 输入栏 |
| `frontend/src/App.tsx` / `main.tsx` / `index.css` | 三栏容器装配、启动拉取健康/设备/告警数据、深色控制室主题样式 |
| `frontend/src/lib/__tests__/sseParser.test.ts` | SSE 解析器单元测试 |
| `frontend/src/stores/__tests__/useWorkbenchStore.test.ts` | SSE 归约与 PDF 抽屉联动单元测试 |

---

## 二、步骤 1：后端续流去重与 CORS Range 响应头微调

1. **续流去重（`backend/app/api/chat.py`）**：
   * 之前调用 `POST /api/chat/resume` 时，`_stream_graph_run` 内的 `last_answer` 从 `""` 开始、`emitted_tool_ids` 为空集，导致批准工单后会把先前的诊断报告和只读工具卡再推一遍。
   * 优化后从持久化 Checkpoint `snapshot.values` 读取 `prior_answer` 和 `prior_tool_ids` 传入 `_stream_graph_run(...)`，续流时**仅推送新产生的 `create_maintenance_order` 工具卡片和审批确认文本增量**。
2. **PDF 分片跨域响应头（`backend/app/main.py`）**：
   * 在 `CORSMiddleware` 增加 `expose_headers=["Accept-Ranges", "Content-Range", "Content-Length", "Content-Disposition"]`，确保 `pdf.js` 在前后端不同域名/端口下也能读取 `206 Partial Content` 字节范围。

---

## 三、步骤 2：Vite + React 18 + TS + Tailwind v3 与零 CDN `pdf.js` Worker

```powershell
cd e:\jianlixiangmu\frontend
npm install
```

### 为什么使用 Vite `?url` 打包本地 `pdf.worker`？

很多教程直接把 `GlobalWorkerOptions.workerSrc` 指到 `unpkg.com` / `cdnjs.cloudflare.com`，在内网、离线答辩或代理波动时会直接白屏失败。本项目改为：

```ts
import * as pdfjsLib from "pdfjs-dist";
import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;
```

生产构建后 Vite 自动将其输出为本地静态文件 `dist/assets/pdf.worker.min-yatZIOMy.mjs`（实测 `1,375.84 kB`），**彻底零外部 CDN 依赖**。

---

## 四、步骤 3：手写 `fetch + ReadableStream` SSE 客户端与 Zustand 状态归约

### 1. 为什么不用浏览器原生 `EventSource`？

原生 `EventSource` 只支持 `GET` 请求且不能自定义 JSON Body 或请求头；而诊断接口 `POST /api/chat/stream` 需要发送 `{ thread_id, device_id, message, simulate_tool_failures }`，因此手写 `fetch + resp.body.getReader() + TextDecoder("utf-8")`：

* **`decoder.decode(value, { stream: true })`**：防止中文多字节 UTF-8 字符被 TCP 分包截断产生乱码 ``；
* **`createSseParser()`**：用内部 `buffer` 缓冲不完整帧，严格按 `\n\n`（兼容 `\r\n`）切分事件块，解析出错时发出可恢复 `error` 事件不中断流；
* **`requestAnimationFrame` 合帧节流**：高频到达的 `answer_delta` 先累加进 `deltaBufferRef`，每帧（~16ms）仅触发一次 Zustand 状态更新，减少高频重排；并在收到非 `answer_delta` 事件（如 `approval_required` / `done`）前**强制 `flushBufferedDelta()`**，保证卡片与文本顺序严格一致；
* **`AbortController` 中止**：点击「停止」按钮立刻 `abort()` 释放 HTTP 流，同步触发后端 `await request.is_disconnected()`。

### 2. 页面刷新恢复（`hydrateThreadFromServer`）

`localStorage` 仅保存轻量会话索引（`threadId` / `title` / `deviceId`）；点击历史会话时调用 `GET /api/threads/{threadId}/state` 从后端持久化 Checkpoint 拉回完整正文、工具卡、引用列表与**尚未处理的 `pending_interrupt` 审批卡片**。

---

## 五、步骤 4：Generative UI、HITL 可编辑审批卡与 `pdf.js` Bbox 高亮

### 1. ECharts Generative UI（`TelemetryChart.tsx`）

* 收到 SSE `ui_chart` 事件后自动在对话流中渲染交互式双轴曲线；
* 根据 `threshold_high` / `threshold_low` 绘制红色/橙色虚线 `markLine`，越限采样点自动标红；
* 绑定 `ResizeObserver`，打开或收起右侧 PDF 抽屉时图表无延迟自适应重绘。

### 2. 可编辑 HITL 审批卡片（`ApprovalCard.tsx`）

* 自动比较当前表单值与初始 `approval.params`：未修改点击发送 `decision="approve"`，修改过标题/优先级/故障码/摘要或增删备件数量后自动切换为 `decision="edit"`（并附带 `edited_params`）；
* 提交后立即锁定按钮，后端按最终参数**重新签发 HMAC `approval_token`** 再写入 `work_orders`；
* 若为 `action_type === "clarification"`，则自动渲染现场信息补充输入框并发送 `decision="clarify"`。

### 3. `pdf.js` HiDPI 渲染与归一化 `norm_bboxes` 对齐公式

后端 `BboxLocator` 已将 PyMuPDF（左上角原点）的像素坐标归一化为 `[x0, y0, x1, y1] ∈ [0, 1]`，前端渲染时只需两步：

```ts
// 1. 高分屏防模糊：物理像素乘 dpr，CSS 逻辑尺寸保持 viewport 大小
const dpr = window.devicePixelRatio || 1;
const viewport = page.getViewport({ scale });
canvas.width = Math.floor(viewport.width * dpr);
canvas.height = Math.floor(viewport.height * dpr);
canvas.style.width = `${viewport.width}px`;
canvas.style.height = `${viewport.height}px`;
ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

// 2. 归一化坐标映射回任意缩放级别下的 Overlay div
const left = x0 * viewport.width;
const top = y0 * viewport.height;
const width = Math.max(4, (x1 - x0) * viewport.width);
const height = Math.max(4, (y1 - y0) * viewport.height);
```

* PDF 加载采用 `rangeChunkSize: 65536, disableAutoFetch: true`，哪怕面对 848 页 `g120.pdf`（5MB）也按需秒开指定页；
* 若当前未配置 `RAG_REPO_PATH` 导致后端返回 `404`，自动切换为优雅快照卡片，展示 `doc_id`、`page_num`、`section`、`norm_bboxes` 与原文片段。

---

## 六、步骤 5：本地联调启动、全量验收与踩坑复盘

### 1. 本地联调启动命令（3 终端模式）

```powershell
# 终端 1：启动 FastAPI 后端（读取 .env，默认连 SQLite + 离线 Mock）
uv run uvicorn backend.app.main:app --reload --port 8000

# 终端 2：启动 React Vite 前端（自动代理 /api -> http://127.0.0.1:8000）
npm --prefix frontend run dev
# 浏览器打开 http://localhost:5173

# （可选）终端 3：连接本地 E:\rag-maintenance-qa 的 Full RAG 检索服务
# 同时将 .env 中 MCP_TRANSPORT_MODE 设为 http 后重启终端 1
powershell -File scripts/run_manual_rag_full.ps1
```

### 2. 全量自动化验收结果

| 验收命令 | 实测结果 |
| :--- | :--- |
| `uv run pytest -v`（根目录） | **`24 passed in 28.99s`**（0 失败、0 警告） |
| `npm --prefix frontend test` | **`2 test files, 4 tests passed`**（`1.37s`） |
| `npm --prefix frontend run typecheck` | **退出码 `0`**（0 TS 错误） |
| `npm --prefix frontend run build` | **退出码 `0`**（`10.54s`，成功产出 `dist/assets/pdf.worker.min-*.mjs`） |
| PDF `Range` 分片 & 续流去重检查 | `status=206`, `len=1024`, `magic=b'%PDF-'`, `content-range: bytes 0-1023/5041153`；`Resume contains heading dup: False`, `tools2: ['create_maintenance_order']` |

### 3. 第 3 周实测踩坑与修复记录

| # | 遇到的真实问题 | 根因分析 | 修复方案 |
| :---: | :--- | :--- | :--- |
| 1 | `tsc -b` 报 `Cannot find module 'pdfjs-dist/build/pdf.worker.min.mjs?url'` | 项目未添加 `vite/client` 全局类型声明 | 新增 `frontend/src/vite-env.d.ts`（`/// <reference types="vite/client" />`） |
| 2 | `tsc -b` 在 `vite.config.ts` 报 `Plugin<any>[] is not assignable to PluginOption` | 将 `test` 配置写进 `vite.config.ts` 并从 `vitest/config` 导入 `defineConfig`，触发了 Vite 6 与 Vitest 2 内嵌 Vite 版本间的 `Plugin` 类型不兼容 | 拆分为纯粹的 `vite.config.ts`（导入 `vite`）与独立的 `vitest.config.ts`（导入 `vitest/config`） |
| 3 | `/api/chat/resume` 续流时重复推送了此前的完整诊断正文与只读工具卡片 | `_stream_graph_run` 每次都从 `last_answer = ""` 和空 `emitted_tool_ids` 启动 | 在 `chat_resume` 中从 Checkpoint `snapshot.values` 初始化 `initial_answer` 与 `initial_tool_ids`，实现零重复增量续流 |

---

## 下一步衔接（第 4 周入口）

前后端全链路已打通并通过构建与自动化验证，接下来进入 **第 4 周（收官冲刺）**：

1. 接入 **Langfuse** 可观测性（在 `docker-compose.yml` 启用自托管 profile + LangGraph Callback 上报 Trace/TTFT/Token）；
2. 构建 **`eval/dataset.jsonl`（45 条黄金评测集）** 与自动化跑分脚本，完成 `Baseline` / `V1` / `V2` 三组消融对比并输出真实指标表；
3. 打磨 `README.md` 开源门面（架构图 + 评测表 + `docs/design-decisions.md` 架构权衡复盘）与一键部署验证。
