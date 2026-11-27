# 系统架构

> 覆盖全栈能力层（Neuro-Symbolic Hybrid Agent / CP-SAT 求解器 / 工业级 RAG / 多模态 V1）、工程保障层（Preflight 护栏 / 滑动窗口限流 / SSE 实时流 / 多轮版本血缘 / MCP 常驻池）与离线/在线评测体系。

## 1. 整体分层架构

```mermaid
flowchart TB
    subgraph FE["前端展示层 (Vue 3 + TypeScript + Vite / Nginx)"]
        Home["Home.vue<br/>372城两级选择 · 酒店 · 截图填表"]
        Result["Result.vue<br/>AgentStreamPanel SSE · RevisionDiffCard · 预算/地图/攻略"]
        History["History.vue<br/>历史检索 · 批量删除 · 版本回溯"]
    end

    subgraph GW["FastAPI 接入与防护层 (app/main.py)"]
        MW["X-Request-ID 追踪 · 滑动窗口 IP 限流 (RATE_LIMIT_RPM)"]
        PF["Preflight 确定性护栏 (app/orchestrator/preflight.py)<br/>拦截 Prompt Injection / 越界请求 / 省级行政区 / 固定费用超预算"]
        ROUTES["REST & SSE 路由<br/>/trip/generate[/stream] · /trip/{id}/revise[/stream] · /trips/stats<br/>/guides/search · /vision/intake · /eval/rag"]
    end

    subgraph CORE["核心编排与求解层"]
        HYBRID["Neuro-Symbolic Hybrid Agent (tool_agent.py, mode=hybrid)<br/>并行 Tool Calling · Context 裁剪 · use_solved 零抄写提交"]
        CPSAT["OR-Tools CP-SAT 求解器 (cpsat_scheduler.py)<br/>两阶段精确排程 (选点 IP + 枚举排序) + 无解冲突诊断"]
        G2["状态机循环 G2/G2c (loop.py)<br/>RAG 注入 -> 生成 -> 8类断言 -> 全成本规则修复 -> 重规划"]
        CTX["Context Engineering (orchestrator/context.py)<br/>紧凑行程摘要 · 结构化 Diff · 历史轨迹滑动折叠"]
    end

    subgraph CAP["工具与检索能力层"]
        RAG["工业级 RAG (rag/)<br/>去噪274块 · Okapi BM25 + bge-m3 + RRF + bge-reranker-v2-m3"]
        MCP["MCP 常驻连接池 (integrations/mcp_pool.py)<br/>PID 复用 · 超时熔断 · 动态 tools/list 挂载"]
        DATA["POI / 酒店 / 交通矩阵 / 天气 / 视觉<br/>本地58城 + 314城按需高德拉取 · GLM-4V-Flash"]
    end

    subgraph INFRA["持久化与评测基建"]
        SQL["SQLite (WAL)<br/>trips (session_id / parent_trip_id / diff_json) · runs"]
        REDIS["Redis 缓存 (不可用自动无感降级)"]
        EVAL["评测与 CI<br/>60题全成本集 · 36题 RAG 消融 · 独立 Rubric Judge · GitHub Actions"]
    end

    FE -->|HTTPS / SSE| GW
    GW --> CORE
    HYBRID <-->|optimize_schedule| CPSAT
    HYBRID --- CTX
    CORE --> CAP
    CORE --> INFRA
    CAP --> INFRA
```

## 2. Neuro-Symbolic Hybrid Agent 循环（`engine=hybrid`）

`engine=hybrid` 将 LLM 与 OR-Tools CP-SAT 求解器解耦协作：LLM 专注自然语言理解、软约束翻译（如“不早起”→`earliest_start="10:00"`，“带老人”→`max_per_day=2`，“雨天备选”→`exclude_categories=["park"]`）与攻略解读；CP-SAT 专注毫秒级硬约束精确排程。

```mermaid
flowchart TD
    REQ["用户请求 / 多轮修订指令"] --> PF{"Preflight 确定性预检"}
    PF -->|"注入 / 越界 / 固定费用超预算"| HF["零 Token 直接返回 honest_fail"]
    PF -->|"通过"| INIT["构造消息上下文<br/>多轮修订注入紧凑日程 + 历史修订摘要"]
    INIT --> TRIM["Context Engineering<br/>超过字符预算自动折叠早期大型 tool observation"]
    TRIM --> LLM["LLM 决策 (OpenAI Function Calling)"]
    LLM -->|"并行 tool_calls"| PAR["asyncio.gather 并行执行<br/>search_pois / get_weather / search_guides / get_hotels / MCP"]
    PAR -->|"调用 optimize_schedule"| SOLVE["CP-SAT 两阶段求解<br/>支持 must_visit / exclude / locked_days / earliest_start"]
    SOLVE -->|"可行解"| CACHE["缓存 solved_itinerary + 全成本摘要"]
    SOLVE -->|"无解"| DIAG["返回结构化冲突诊断<br/>(fixed_cost_exceeds / insufficient_candidates 等)"]
    DIAG --> TRIM
    CACHE --> SUBMIT["submit_itinerary(use_solved=True)<br/>零 JSON 抄写幻觉 + 8 类硬断言复核"]
    SUBMIT -->|"全部通过"| DONE["落库 (含 session_id / parent_trip_id / diff_json) + SSE done"]
    SUBMIT -->|"仍有硬约束失败"| TRIM
```

## 3. SSE 实时流式推送与多轮修订血缘

- **为什么采用 `POST + fetch ReadableStream` 而非浏览器原生 `EventSource`**：行程生成和修订需要发送复杂 JSON Body（城市/酒店/约束/修订范围），且需要透传自定义头；原生 `EventSource` 仅支持 `GET`。
- **防缓冲链路**：
  - 后端 [trip.py](file:///d:/agent_program/trip-agent/backend/app/api/routes/trip.py) 返回 `StreamingResponse(..., media_type="text/event-stream")` 并附带 `Cache-Control: no-cache` 与 `X-Accel-Buffering: no`，通过 `asyncio.Queue` 将 `tool_agent` 的 `on_event` 实时推送为 `start` / `step` / `done` / `error` 事件，空闲每 15s 发送心跳注释防断连；
  - [nginx.conf](file:///d:/agent_program/trip-agent/frontend/nginx.conf) 对 `/api/` 配置 `proxy_buffering off`、`proxy_cache off`、`proxy_http_version 1.1` 与 300s 超时，确保容器部署下无首包缓冲卡顿；
  - 前端 [AgentStreamPanel.vue](file:///d:/agent_program/trip-agent/frontend/src/components/AgentStreamPanel.vue) 实时渲染每一步思考/工具调用，修订完成后由 [RevisionDiffCard.vue](file:///d:/agent_program/trip-agent/frontend/src/components/RevisionDiffCard.vue) 展示按天新增/删除/时段变更 Diff，并支持在 `GET /trip/{id}/revisions` 版本链间一键切换。

## 4. 工业级 RAG 检索管线

```mermaid
flowchart LR
    RAW["58城攻略 Markdown<br/>10城小红书摘要 + 48城本地POI + 通用指南"] --> ING["去噪分块 (rag/ingest.py)<br/>过滤纯标题头块与 ## 参考来源尾块<br/>391 -> 274 高质量语义块"]
    ING --> BM25["内存 Okapi BM25 倒排索引<br/>k1=1.5, b=0.75 (中文1/2-gram + 英文词)"]
    ING --> CHROMA["Chroma 向量库<br/>BAAI/bge-m3 (1024维, batch_size=32)"]

    Q["用户查询 + city 过滤"] --> R1["BM25 召回 Top-2k"]
    Q --> R2["Chroma 向量召回 Top-2k<br/>(asyncio.to_thread 防阻塞)"]
    R1 --> RRF["RRF 倒数排名融合 (k=60)<br/>消除余弦分与 BM25 量纲差异"]
    R2 --> RRF
    RRF --> RR["Cross-Encoder 精排<br/>BAAI/bge-reranker-v2-m3<br/>无 Key/超时无感降级回 RRF"]
    RR --> FB["无专属攻略自动回退通用指南<br/>+ SHA-256 确定性 Redis 缓存"]
```

- 离线/在线消融：`evaluate_rag.py` 在 36 题评测集上统一评测 `legacy_lexical` / `bm25` / `vector` / `hybrid_rrf` / `hybrid_rerank`（实测噪声率 `34.4% → 4.4%`，Top-1 `1.000`）。
- 攻略忠实度：`rag/faithfulness.py` 校验行程是否落地检索到的攻略建议，以及是否存在“攻略提醒周一闭馆却在周一排博物馆”等冲突。

## 5. 并发安全、工程防护与 CI

- **非阻塞事件循环**：Chroma 向量检索、CP-SAT 求解、SQLite 读写、本地 POI 文件 I/O 与 MCP 子进程通信均通过 `asyncio.to_thread` 卸载至线程池，避免阻塞 FastAPI 主事件循环。
- **确定性护栏、FinOps 遥测与限流**：
  - `preflight.py` 在消耗任何 LLM Token 之前拦截 Prompt Injection、越界指令、非直辖市省级输入（自动推荐省内本地就绪城市）与固定费用超预算；
  - `core/telemetry.py` 基于 `contextvars.ContextVar` 实现协程隔离的分阶段 Token/延迟采集（`agent_llm / planner_llm / rag_embedding / rag_rerank / query_rewrite / cpsat_solver`），零迁移落库并通过 `GET /trips/stats` 暴露 FinOps 看板；
  - `rate_limit.py` 提供按 IP 滑动 60 秒窗口限流（`RATE_LIMIT_RPM`，默认 `0` 关闭，公网演示开启后仅拦截高成本 POST 路由并返回 `429` + `Retry-After`）；
  - `X-Request-ID` 中间件贯穿所有 REST / SSE / 429 日志与响应头。
- **持续集成**：[`.github/workflows/ci.yml`](file:///d:/agent_program/trip-agent/.github/workflows/ci.yml) 在每次 Push/PR 自动运行后端全量离线 `pytest` 与前端 `vue-tsc --noEmit` + `vite build`。
- **容器化实测**：Docker Desktop + WSL2 下 `docker compose up --build -d` 已实测通过，三容器（`backend:8000` / `frontend:8080` / `redis:6379`）均 `healthy`。
