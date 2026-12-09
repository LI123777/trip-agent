# trip-agent（智旅云图）— Neuro-Symbolic Hybrid 旅行规划 Agent 平台

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-Async%20%2B%20SSE-009688?logo=fastapi&logoColor=white)](backend/app/main.py)
[![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-4285F4)](backend/app/optimizer/cpsat_scheduler.py)
[![Vue 3](https://img.shields.io/badge/Vue%203-TypeScript%20%2B%20Vite-4FC08D?logo=vuedotjs&logoColor=white)](frontend/)

> **核心理念**：面向复杂时空与预算硬约束的旅行规划场景，采用 **Neuro-Symbolic Hybrid（神经符号协同）架构**——让 LLM 负责自然语言意图理解、软约束翻译、攻略引用与多轮对话修订，把时间窗/去重/全费用预算/地理顺序等硬约束交给 **OR-Tools CP-SAT 求解器工具**毫秒级精确求解，并通过完整离线/在线消融评测验证每一层架构的真实收益与边界。

---

## 核心实测亮点（全部可复现）

| 维度 | 核心结果 | 证据文件 |
|---|---|---|
| **Neuro-Symbolic Hybrid vs 纯 ReAct** | 同模型（`glm-4-flash`）全成本 `test` 集（n=20）：硬约束通过率 **`0% → 80% (v1) → 100% (v2, 20/20)`**，软约束 **`87.5%`（21/24，全场最高）**，输出 Token **`-80%`（1,312→266）**，提速 **`4.4×`** | [`summary_fullcost_test_hybrid_v2.md`](backend/results/summary_fullcost_test_hybrid_v2.md) |
| **CP-SAT 确定性引擎（G3）** | 60 题全成本评测集 **`60/60 (100.0%)`**，P50 **`7ms`** / P95 **`11ms`**，零 LLM 成本；本地 58 城覆盖自检 **`58/58`** | [`summary_fullcost.md`](backend/results/summary_fullcost.md) |
| **工业级 RAG 治理与缓存消融** | 36 题评测集实测：去噪分块 + 规则改写 + BM25 + RRF + 双级缓存 Rerank，综合噪声 **`34.4% → 4.4%`（-30.0pp）**，城市过滤跨城污染 **`0.000`**，Rerank 热缓存 **P50 `-50.7%`（458.6→225.9ms）** | [`rag_eval.md`](backend/results/rag_eval.md) |
| **反直觉负向实验** | 实证 **M2 多智能体（3 角色+仲裁）与 best-of-3 打平（3.70 vs 3.70）** 且多花 2–3× Token，果断淘汰伪多智能体；披露 Judge 位置偏置并补齐异源校准 | [`docs/multi_agent.md`](docs/multi_agent.md) |
| **生产级全栈与工程闭环** | 浅色极简 × 深空氛围双主题 UI（[`design.md`](design.md)）+ 高德 JS 2.0 实景路线地图 + 实时出行 MCP（铁路车次/公交地铁/12306/OTA）+ SSE 流式工具时间线 + 多轮版本 Diff 血缘 + Context 裁剪 + Preflight 护栏 + FinOps `/trips/stats` 看板 + 滑动窗口限流 + 离线知识库门禁 + **`181` 后端单测 & CI** | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

---

## 系统架构

```mermaid
flowchart LR
    UI["Vue 3 + TS 前端<br/>浅色/深空双主题 · 高德 JS 2.0 地图 · 实时车次/地铁 · SSE 时间线 / Diff"] -->|POST SSE / REST| GW["FastAPI 网关<br/>X-Request-ID · 滑动窗口限流 · Preflight 护栏"]

    GW -->|"engine=hybrid (推荐)"| HA["Neuro-Symbolic Hybrid Agent<br/>并行 Tool Calling + 上下文压缩裁剪"]
    GW -->|"engine=g3 (0成本)"| CPSAT["OR-Tools CP-SAT 求解器<br/>两阶段精确排程 + 不可行诊断"]
    GW -->|"engine=g2 / agent"| LEG["状态机修复 (G2) / 纯 ReAct (Agent)"]

    HA <-->|"optimize_schedule / use_solved"| CPSAT
    HA --> TOOLS["工具层 (asyncio.gather 并行)"]
    TOOLS --> POI["POI / 酒店名录<br/>全国372城 · 本地58城"]
    TOOLS --> RAG["工业级 RAG 管线<br/>去噪274块 · BM25 + bge-m3 + RRF + Rerank"]
    TOOLS --> MCP["MCP 常驻连接池 + 实时出行 Server<br/>铁路车次 · 市内公交地铁 · 12306/OTA 适配 · 熔断"]
    GW --> COST["全成本与实时交通模型<br/>cost_model + providers (30m 缓存 + 降级)"]
    COST --> MCP
    TOOLS --> EXT["和风天气 / 高德路径 / GLM-4V 视觉"]

    GW --> DB[("SQLite (WAL)<br/>行程 / session_id 血缘 / Diff")]
    GW --> CACHE[("Redis 缓存<br/>失败自动无感降级")]
```

> 详细分层架构、Hybrid 状态机、SSE 推送、RAG 管线与 MCP 连接池见 [`docs/architecture.md`](docs/architecture.md)。

---

## 核心实验结果

### 1. 同口径全成本四方引擎对比（`eval_set_fullcost.jsonl`）

统一预算口径：**总费用 = 门票 + 酒店 + 餐饮 + 市内交通 + 城际路费 ≤ `budget_cny`**；`hotel_level` 与预算档位显式对齐（500/天→经济型，900/天→舒适型，1800/天→豪华型）。

| 引擎配置 | 测试集 | 8 类硬断言通过率 | Wilson 95% CI | 软约束满足率 | 平均 LLM 步数 | 平均输出 Token | 20 题墙钟耗时（单题均耗 / P50） | `time_feasible` / `no_duplicate` |
|---|---|---|---|---|---|---|---|---|
| `g3`（纯 CP-SAT） | test (n=20) | **20/20 (100.0%)** | `[0.839, 1.000]` | 19/24 (79.2%) | 0.00 | 0 | **0.3s (P50 8ms)** | 100% / 100% |
| `g2`（状态机 + 规则修复） | test (n=20) | 19/20 (95.0%) | `[0.764, 0.991]` | 18/24 (75.0%) | 1.15 | 490 | 343.7s (~34.4s) | 100% / 100% |
| `agent`（纯 ReAct） | test (n=20) | 0/20 (0.0%) | `[0.000, 0.161]` | 14/20 (70.0%) | 7.80 | 1,312 | 886.0s (~88.6s) | 29% / 53% |
| `hybrid` v1（初版协同） | test (n=20) | 16/20 (80.0%) | `[0.584, 0.919]` | 19/20 (95.0%*) | 5.90 | 529 (-60%) | 358.4s (~35.8s, 2.5×) | 100% / 100% |
| **`hybrid` v2（误差闭环修复）** | test (n=20) | **20/20 (100.0%)** | **`[0.839, 1.000]`** | **21/24 (87.5%)** | **5.15** | **266 (-80%)** | **201.0s (P50 19.4s, 4.4×)** | **100% / 100%** |
| `g3`（全量 60 题） | all (n=60) | **60/60 (100.0%)** | `[0.940, 1.000]` | 57/72 (79.2%) | 0.00 | 0 | P50 **7ms** / P95 **11ms** | 100% / 100% |

> **关键洞察与 Error Analysis 闭环**：
> 1. 纯 ReAct（`agent`）在免费轻量模型 `glm-4-flash` 下几乎无法手工算对营业时间与交通窗口（`time_feasible` 仅 29%、跨天重复 47%），长 JSON 抄写还导致输出 Token 高达 `1,312`；
> 2. 初版 `hybrid` v1 引入 `optimize_schedule` + `submit_itinerary(use_solved=True)` 后将硬成功率拉到 `16/20 (80%)`；对其余 4 题做逐例归因，定位出两大第一性原理问题：① `E014/E044` 单兴趣 `["美食"]` 与默认 `min_non_food_per_day=2` 及提交校验互斥；② `E008/E038`「夜景 + 雨天备选」在 `order_day()` 贪心 09:00 出发下触发 `>10h` 日跨度冲突与类别排除冲突；
> 3. 定向修复纯美食非美食下限动态适配、`order_day()` 昼夜混排自动顺延首点时间与 `exclude_conflicts_with_interest` 诊断后，**`hybrid` v2 在 20 题测试集达到 `20/20 (100.0%)` 硬约束全过、全量 24 项软约束 `87.5%` 全场第一、输出 Token 直降 80%（`266`）、墙钟提速 `4.4×`（`201.0s`，真单题 P50 `19.4s`）**（注：v1 的 19/20 软约束分母因 2 题无解未计入，v2 覆盖全部 24/24 软约束）。完整分析见 [`docs/evaluation.md`](docs/evaluation.md)。

### 2. 工业级 RAG 检索、Query Rewrite 与 Rerank 缓存消融（36 题）

语料覆盖 58 城本地攻略（10 城小红书公开摘要 + 48 城高德本地 POI 攻略 + 通用指南），去噪分块过滤标题/参考来源头尾噪声块后由 `391` 块压缩至 **`274` 个高质量语义块**，并纳入离线一致性门禁（[`validate_knowledge_base.py`](backend/scripts/validate_knowledge_base.py)，0 漂移）：

| 检索模式 | n | Top-1 Acc | MRR@5 | NDCG@5 | 综合噪声率 | 跨城污染率 | Rerank 缓存命中 | P50 (ms) | P95 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| `legacy_lexical`（升级前词重叠） | 36 | 1.000 | 1.000 | 1.000 | 34.4% | 4.4% | 0.0% | 1.96 | 10.90 |
| **`bm25`（去噪 + 规则改写 + Okapi BM25）** | 36 | **1.000** | **1.000** | **1.000** | **4.4% (-30.0pp)** | **4.4%** | 0.0% | **1.82** | **4.25** |
| `vector`（`bge-m3` 语义召回） | 36 | 1.000 | 1.000 | 1.000 | 5.0% | 5.0% | 0.0% | 266.04 | 686.03 |
| `hybrid_rrf`（BM25 + 向量 RRF） | 36 | 1.000 | 1.000 | 1.000 | 4.4% | 4.4% | 0.0% | 245.70 | 441.29 |
| `hybrid_rerank`（冷精排 `bge-reranker-v2-m3`） | 36 | 1.000 | 1.000 | 1.000 | 4.4% | 4.4% | 0.0% | 458.59 | 588.64 |
| **`hybrid_rerank_cached`（双级缓存热命中）** | 36 | **1.000** | **1.000** | **1.000** | **4.4%** | **4.4%** | **100.0%** | **225.88 (-50.7%)** | **374.89 (-36.3%)** |

> **工程权衡与真实踩坑**：
> 1. 所有带城市隔离过滤的 33 条查询（预约/路线/避坑/本地 POI/通用回退）**跨城污染率严格为 `0.000`**；`4.4%` 全部来自无显式 `city` 过滤的 3 条跨城开放查询；
> 2. 实测中发现无 `city` 过滤的跨城查询若盲目追加全局高频扩展词（如 `实名预约 周一`），会触发 **Query Expansion Drift（查询扩展漂移）** 使 `R36` 误召回其他城市（Top-1 由 `1.000` 跌至 `0.972`）；将全局扩展严格限定于城市隔离查询后重回 `1.000`；
> 3. 双级 Rerank 缓存（Redis + 进程内 LRU，`sha256(model+query+ids)`）将热查询 P50 延迟由 `458.59ms` 压降至 **`225.88ms`（-50.7%）**，几乎完全抵消 Cross-Encoder 的网络开销。

### 3. 历史演进对照与多模态/多智能体实验

- **渐进消融（历史旧口径门票预算，DeepSeek `deepseek-flash`，n=60）**：`G0 (0%)` → `G0+ (81.7%)` → `G1 (90.0%)` → `G2 (100%)` → `G2c (100%, 4× 成本/p95 18.3s)` → `G3 (100%, p95 7ms, ¥0)`；噪声底 10 条×3 次重跑状态翻转 `0/10`。
- **多智能体负向实验（D6，GLM-4-Flash，10 条 test）**：M2（3 角色+仲裁）与 best-of-3 Judge 均分完全打平（`3.70 vs 3.70`，配对 9/10 平局，换序一致率 1/10），证明该场景不应盲目堆砌多 Agent。
- **多模态截图填表（V1，10 张评测截图，`glm-4v-flash`）**：字段宏准确率 `0.95`、兴趣 F1 `0.833`、约束 F1 `0.900`、证据定位率 `0.933`、幻觉率 `0.000`、澄清判定 `1.000`、端到端 G3 `9/10`。

---

## 界面预览

| 首页规划（浅色极简画廊风 · 372 城 / 酒店 / 截图填表） | 首页规划（深空暗黑主题 · 衬线标题与暮蓝画框） |
| :---: | :---: |
| ![浅色首页](backend/results/ui_home.png) | ![深空暗黑首页](backend/results/ui_home_dark.png) |

| 结果页总览（预算 / G28 实时铁路 MCP / 路线地图 / 天气） | 每日行程（MCP 高德实时地铁换乘路线与票价） |
| :---: | :---: |
| ![结果页总览](backend/results/ui_result.png) | ![每日实时地铁换乘](backend/results/ui_result_transit.png) |

| Agent 规划过程与工具调用轨迹（CP-SAT 硬校验 8/8） | 历史行程管理与批量操作 |
| :---: | :---: |
| ![Agent 轨迹](backend/results/ui_result_agent.png) | ![历史页](backend/results/ui_history.png) |

> 最新版本已完成 **浅色极简 × 深空氛围双主题 UI 升级**（统一视觉规范见 [`design.md`](design.md)），并集成 **高德 JS API 2.0 实景路线地图**（[`AmapTripMap.vue`](frontend/src/components/AmapTripMap.vue)，含按天切换、智能气泡密度与离线防重叠示意图降级）、**实时城际车次与市内公交/地铁换乘卡片**（[`CostPanel.vue`](frontend/src/components/CostPanel.vue) / [`DayPlanCard.vue`](frontend/src/components/DayPlanCard.vue)）、**SSE 实时工具调用时间线**（[`AgentStreamPanel.vue`](frontend/src/components/AgentStreamPanel.vue)）与 **多轮对话局部修订 Diff 对比卡**（[`RevisionDiffCard.vue`](frontend/src/components/RevisionDiffCard.vue)）。

---

## 3 步快速开始

### 方式一：零 API Key 离线体验（1 分钟跑通）

```powershell
# 1) 创建并激活 Python 3.12 环境
conda env create -f environment.yml
conda activate trip-agent

# 2) 运行 CP-SAT 端到端命令行演示（输出全成本账单 + 8 类硬断言 + 软约束校验）
python backend/scripts/demo.py --config g3

# 3) 运行全量后端离线测试（零外部 Key、零 DeprecationWarning）
python -m pytest backend/tests -q
```

### 方式二：全栈一键启动（Docker 或本地热重载）

```powershell
copy .env.example .env          # 填入 LLM_API_KEY（推荐免费智谱 GLM-4-Flash）即可开启 Hybrid / SSE / 修订
.\start.bat                     # 自动优先 Docker Compose（8080/8000），无 Docker 自动退回本地模式（5173/8000）
.\stop.bat                      # 一键停止
```

可选实时能力配置（均支持在根目录 `.env` 一步配置，缺失自动优雅降级）：
- **真实铁路车次 & 市内公交/地铁 MCP**：配置 `AMAP_API_KEY` 且保持 `COST_REALTIME=1`、`USE_LIVE_TRAVEL_MCP=1`，即可通过内置 [`mcp_travel_server.py`](backend/app/integrations/mcp_travel_server.py) 获取真实城际铁路车次/席别票价与市内公交地铁换乘方案；还可热插拔 `RAILWAY_MCP_CMD=npx -y 12306-mcp`（12306 实时余票）、`HOTEL_MCP_CMD` / `TICKET_MCP_CMD`（OTA 实时房价与动态门票），或设 `AGENT_ENABLE_LIVE_MCP=1` 供 Agent 动态挂载调用。
- **高德前端实景路线地图**：配置 `VITE_AMAP_JS_KEY` 与 `VITE_AMAP_SECURITY_CODE`（见 [`frontend/.env.example`](frontend/.env.example)），未配置时自动降级为双主题防重叠交互示意图。

手动分别启动：
```powershell
# 后端 API（Swagger: http://127.0.0.1:8000/docs）
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# 前端（http://127.0.0.1:5173）
npm --prefix frontend install
npm --prefix frontend run dev
```

### 方式三：复现全部实验与评测

```powershell
# 1) 知识库一致性校验 + RAG 在线消融与 Rerank 缓存热命中测试
python backend/scripts/validate_knowledge_base.py
python backend/scripts/evaluate_rag.py --all-online --warmup-cache

# 2) 全成本四方引擎评测（g3 / g2 / agent / hybrid）
cd backend
python -m app.eval.runner --configs g3 g2 agent hybrid --split test --concurrency 2 --requests data/requests/eval_set_fullcost.jsonl --out results/fullcost_test.jsonl --summary-out results/summary_fullcost_test.md --manifest-out results/manifest_fullcost_test.json

# 3) Hybrid Agent 命令行演示
python backend/scripts/demo.py --config hybrid
```

---

## 诚实边界与已知局限

1. **实时交通与估算边界**：配置 `AMAP_API_KEY` 后已通过内置实时出行 MCP 接入**真实跨城铁路车次/席别票价**与**市内公交/地铁换乘线路及票价**（并可热插拔 `npx -y 12306-mcp` 查实时余票）；但高德公开接口通常不返回酒店实时房态价与景区动态门票，未接入外部 OTA MCP（`HOTEL_MCP_CMD` / `TICKET_MCP_CMD`）或携程合作 API 时，酒店与门票自动诚实降级为高德实名名录/本地 POI 门票库并显式标注来源；CP-SAT 排程内部仍使用本地交通矩阵（OSRM 抽样 MAE 7.6 分钟）以保证毫秒级确定性求解。
2. **评测样本规模**：全成本四方对比 `test` 集为 `n=20`（北京/成都两城，`glm-4-flash`），RAG 消融为 36 题，V1 截图评测为 10 张自造截图；本地 58 城完成了 G3 覆盖自检（58/58），全国其余 314 城按需在线拉取高德 POI 并回退通用攻略。
3. **小红书攻略来源边界**：为遵守反爬与版权规范，10 城攻略基于公开笔记人工摘要 + 原文链接（`backend/data/xhs_notes.json`），链接可能随时间失效。
4. **单进程限流与缓存边界**：当前滑动窗口限流与 Rerank 内存 LRU 适用于单 Worker 部署；多 Worker 水平扩展时可将限流迁移至 Redis Lua 脚本（Rerank 已支持优先读写 Redis 缓存）。

---

## 文档导航

| 类别 | 文档链接 | 内容摘要 |
|---|---|---|
| **架构与设计** | [`docs/architecture.md`](docs/architecture.md) · [`docs/decisions.md`](docs/decisions.md) · [`design.md`](design.md) | 端到端架构、Neuro-Symbolic 决策 ADR、SSE/Context/MCP 与前端双主题设计规范 |
| **Agent 与 RAG** | [`docs/agent.md`](docs/agent.md) · [`docs/agent-loop.md`](docs/agent-loop.md) · [`docs/rag.md`](docs/rag.md) | Hybrid/ReAct 工具循环、G2 状态机、BM25+RRF+Rerank 检索管线 |
| **评测与多模态** | [`docs/evaluation.md`](docs/evaluation.md) · [`docs/multi_agent.md`](docs/multi_agent.md) · [`docs/multimodal.md`](docs/multimodal.md) | 全成本四方对比、RAG 消融、M2 负结果、V1 截图评测与 Judge 校准 |
| **接口与部署** | [`docs/api.md`](docs/api.md) · [`docs/integrations.md`](docs/integrations.md) · [`docs/docker.md`](docs/docker.md) · [`docs/frontend.md`](docs/frontend.md) | REST/SSE 接口契约、MCP 连接池、Docker Compose 与前端说明 |
| **面试与作品集** | [`docs/interview.md`](docs/interview.md) · [`docs/resume_and_demo.md`](docs/resume_and_demo.md) | 20+ 高频面试深挖问答、三方向简历模板与 60 秒现场演示脚本 |
