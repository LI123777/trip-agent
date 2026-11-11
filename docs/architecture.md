# 架构

## 分层

| 层 | 位置 | 内容 |
|---|---|---|
| 接口层 | `backend/app/api` | FastAPI 路由（生成/历史/天气/导出/评测/截图） |
| 服务层 | `backend/app/services` | 编排门面、历史、POI、交通、天气、预算、导出、统计 |
| 能力层 | `backend/app/orchestrator` | 手写 Agent 状态机（planner / replanner / critic / semantic_critic / loop） |
| | `backend/app/checks` | 8 类硬断言 + 独立严格检查器 + 行为契约 |
| | `backend/app/optimizer` | CP-SAT 两阶段排程（选点 IP + 枚举排序） |
| | `backend/app/tools` | poi_search / travel_time / weather / budget_check（统一 `ToolResult`） |
| | `backend/app/intake` | 截图 → 结构化请求（V1，待实现） |
| | `backend/app/rag` | Chroma 检索 + guide_search（D9，待实现） |
| 数据层 | `backend/data` | 城市目录 `cities.json`（全国 372 城）+ `cities_local.json`（本地 58 城）、POI JSON（`poi/{adcode}.json`）、酒店（`hotels/{adcode}.json`）、交通矩阵、评测集、fixtures 缓存；非本地城市按需在线抓取；SQLite / Redis / Chroma |
| 评测层 | `backend/app/eval` + `backend/scripts` | Runner、judge、统计、报表、数据/评测脚本 |

## 生成主链路

```mermaid
flowchart LR
    U[用户请求<br/>city/days/budget/interests/constraints] --> API[FastAPI /plan]
    API --> ORCH[orchestrator.loop]
    ORCH --> CAND[poi_search<br/>候选 POI 15 个]
    CAND --> COMPOSE[planner LLM<br/>生成行程 JSON]
    COMPOSE --> CHECK[8 类硬断言]
    CHECK -->|全过| DONE[输出 + 断言向量]
    CHECK -->|失败| REPAIR[rule_repair<br/>去重/删点/换点/预算/时间]
    REPAIR --> CHECK2{仍失败?}
    CHECK2 -->|g2c 且硬约束全过| SC[semantic_critic<br/>软约束 violation]
    CHECK2 -->|硬约束失败| FB[feedback<br/>violation→修复提示]
    SC --> FB
    FB --> COMPOSE
    CHECK2 -->|全过/无进展/达上限| DONE
    ORCH -.可选.-> G3[CP-SAT 兜底<br/>保证可行解]
    G3 --> DONE
```

## 评测数据流

```mermaid
flowchart LR
    AMAP[高德 POI 2.0] --> RAW[data/raw 原始响应]
    RAW --> POI[data/poi/{adcode}.json<br/>58 城 · 3759 条]
    POI --> LABEL[label_poi_metadata<br/>open/duration/ticket/兴趣标签]
    LABEL --> MATRIX[data/matrices/{adcode}.json<br/>58 城 · 24.2 万条有向边]
    POI --> EVAL[make_eval_set<br/>60 条 40dev/20test]
    EVAL --> RUN[app.eval.runner<br/>G0/G0+/G1/G2/G2c/G3]
    MATRIX --> RUN
    RUN --> CACHE[data/fixtures<br/>cache_key 含 model/prompt]
    RUN --> RES[results/baseline.jsonl<br/>summary/manifest]
    RES --> D6[run_d6.py<br/>M2 vs best-of-3 + judge + 契约]
```

## 状态机

```mermaid
stateDiagram-v2
    [*] --> Compose
    Compose --> Check
    Check --> [*]: 全过
    Check --> RuleRepair: 硬失败
    RuleRepair --> Check2: 修复后重检
    Check2 --> SemanticCritic: g2c 且硬约束全过
    Check2 --> Feedback: 仍有硬失败
    SemanticCritic --> Feedback: 有软 violation
    SemanticCritic --> [*]: 无软 violation
    Feedback --> Compose: 重规划（≤2 次）
    Feedback --> [*]: 同一失败签名重复 / 达上限
```

终止条件：8 类硬断言全过 / 连续两轮同一失败签名（无进展）/ 达到 `max_repairs=2`；
收尾再跑一次确定性规则修复兜底。

## 关键取舍

- **LLM 只做语义，求解器做可行性**：G3 60/60、p95 7ms、零 LLM 成本；LLM 路径 G2 60/60（数据 v2）。
- **断言确定性优先**：硬约束全用程序化断言；语义 Critic（G2c）无硬指标增量、p95 18s，性价比低。
- **单 Agent + 局部修复**：多智能体实验（M2）与 best-of-3 打平，负结果见 `docs/multi_agent.md`。
- **薄产品层**：前端/Docker/Redis/RAG 为后续阶段，核心证据在能力层与评测。

## 部署拓扑（Docker Compose）

```mermaid
flowchart LR
    U[浏览器] --> F[frontend: nginx :8080]
    F -->|/api/ 反代| B[backend: uvicorn :8000]
    B --> R[(Redis 缓存<br/>不可用则降级)]
    B --> S[(SQLite 历史)]
    B --> C[(Chroma RAG)]
    B --> T[外部工具<br/>高德 / 和风天气 / Embedding]
    D[data 卷] --- B
    D --- C
```

- `docker compose up --build` 起 backend + frontend + redis；
- 本地开发也可直接 `uvicorn` + `npm run dev`（Vite 代理 `/api`）；
- 本机未安装 Docker，compose 配置已做 YAML 校验，未实测构建。

