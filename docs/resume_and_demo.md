# 简历项目模板与 60 秒现场演示脚本

> **使用说明**：所有数字 100% 源自本仓库真实代码与 `backend/results/` 实测报告，面试官当场翻仓库或要求复现均可一一对上。
> 下面提供 **3 套定向版本**（按投递岗位选用对应版本即可），其中 **方向 A（AI Agent / 大模型应用岗）** 作为主推置顶，并附「3 分钟面试展开提纲」。

---

## 一、三套定向简历模板（可直接复制）

### 方向 A：AI Agent / 大模型应用开发实习（主推置顶）

**智旅云图（trip-agent）｜Neuro-Symbolic Hybrid 旅行规划 Agent 平台**（个人全栈开发 · 2026.11）
> GitHub 仓库：`[填入你的 GitHub 链接]` ｜技术栈：Python 3.12 / FastAPI / OR-Tools CP-SAT / OpenAI Function Calling / RAG / MCP / Vue 3 / Docker

- **神经符号协同 Agent 与误差闭环迭代**：针对纯 ReAct Agent 在复杂时空与预算硬约束下容易算错时间窗和跨天重复的痛点，设计 `Hybrid` 架构将 OR-Tools CP-SAT 两阶段求解器封装为工具（`optimize_schedule`），由 LLM 负责软约束语义翻译与并行工具调度，求解器毫秒级输出可行解并通过 `use_solved=True` 零抄写提交。初版将 `test` 集（n=20，`glm-4-flash`）硬约束全过率由 `0%` 提升至 `80%`；针对剩余 4 例逐一归因并修复纯美食非美食下限互斥与昼夜混排日跨度顺延后，**复测硬约束达 `20/20 (100.0%)`，全量软约束满足率 `87.5%`（21/24，全场最高），平均输出 Token 降低 80%（1,312 → 266），端到端提速 4.4×（P50 19.4s）**；纯求解器全量 60/60（P95 11ms，零成本）。
- **Context Engineering、SSE 流式交互与多轮 Diff**：实现紧凑日程序列化、超预算早期 Tool Observation 滑动折叠与 `locked_days` 局部锁定；基于 `POST + ReadableStream` 与 Nginx `proxy_buffering off` 搭建实时工具调用时间线，并在 SQLite 维护 `session_id` / `parent_trip_id` / 结构化版本 Diff 血缘。
- **MCP 工程化、FinOps 可观测与安全护栏**：实现 stdio MCP 常驻连接池（同 PID 复用、超时熔断与自动重连）及 `tools/list` 动态 Schema 挂载；基于 `ContextVar` 实现协程隔离的分阶段 Token/延迟采集与 `GET /trips/stats` FinOps 看板；上线零 Token Preflight 护栏（拦截 Prompt Injection / 越界 / 省级行政区输入并推荐具体城市 / 超预算）与滑动窗口限流；同步阻塞全量卸载 `asyncio.to_thread`。
- **工业级 RAG 治理与科学负向验证**：落地去噪分块（391→274 块）+ 规则 Query Rewrite（修复跨城 Query Drift）+ BM25/bge-m3/RRF + 双级缓存 Rerank（热命中 P50 `-50.7%`，噪声 `-30.0pp`）+ 离线知识库一致性门禁；通过对照实验实证 **3 角色多智能体与 best-of-3 打平（3.70 vs 3.70）且多耗 2–3× Token**，果断否定伪多 Agent；全项目沉淀 **181 条自动化单测与 GitHub Actions CI**。

#### 方向 A「3 分钟面试展开提纲」
1. **0:00–0:45 抛问题**：先讲自己测出来的反常识数据——纯 ReAct 在 `glm-4-flash` 上 8 类硬约束 0/20，根因是时间窗与跨天去重不该硬塞给 LLM 心算；
2. **0:45–1:45 讲架构与闭环**：画「LLM 语义翻译 + 并行 Tool Calling + CP-SAT 求解器工具 + `use_solved` 零抄写」闭环，重点讲怎么通过 Error Analysis 把 `hybrid` 从 `80% → 100%`（纯美食冲突 + 昼夜混排顺延）、输出 Token 压低 80%；
3. **1:45–2:30 亮工程与 RAG 深度**：点出 2 个真实踩坑——① RAG 规则改写捕获并修复跨城 Query Expansion Drift + Rerank 双级缓存降延迟 50.7%；② SSE 解决 Nginx 缓冲卡顿与 MCP 常驻池熔断；
4. **2:30–3:00 显科学严谨**：主动讲 M2 多智能体负向实验与 Benchmark 信号量排队计时 Bug 排查，把面试官带进你最熟悉的主场。

---

### 方向 B：RAG / 知识检索与评测算法实习

**智旅云图（trip-agent）｜垂类旅行攻略工业级 RAG 与 Agent 评测平台**（个人核心开发 · 2026.11）
> 技术栈：Python / Chroma / BAAI/bge-m3 / bge-reranker-v2-m3 / Okapi BM25 / RRF / FastAPI / Pytest

- **工业级混合检索与双级缓存管线**：重构 58 城攻略去噪分块管线（391 → 274 块），落地版本化规则 Query Rewrite + 纯 Python **Okapi BM25（`k1=1.5, b=0.75`）+ `bge-m3` 向量召回 + RRF（`k=60`）+ `bge-reranker-v2-m3` 精排**，并为 Reranker 设计基于 `sha256(model+query+ids)` 的 **Redis + 内存 LRU 双级缓存**，热查询 P50 延迟由 `458.59ms` 降至 **`225.88ms`（-50.7%）**；修复 `hash()` 随机盐导致的缓存失效。
- **36 题消融、Query Drift 修复与知识库门禁**：构建 36 题评测集独立统计综合噪声率与**跨城污染率**，将噪声由 `34.4%` 压至 **`4.4%`（-30.0pp）**，33 条城市隔离查询跨城污染严格 `0.000`；在线实测捕获无 `city` 过滤跨城查询的 **Query Expansion Drift（Top-1 1.000→0.972）** 并通过城市作用域隔离修复；新增离线知识库一致性校验器纳入 CI 防攻略/规则/评测集漂移，配 `faithfulness.py` 校验攻略忠实度。
- **端到端 Agent & Judge 评测闭环**：设计 60 题全成本分层评测集、8 类硬断言与 6 类软约束断言，驱动 `Hybrid` 经 Error Analysis 从 `80%` 迭代至 **`20/20 (100.0%)` 硬约束全过、软约束 `87.5%` 全场第一、输出 Token `-80%`**；针对 Judge 位置偏置（换序一致率 1/10），实现异源独立 Judge 与 Spearman ρ / Cohen's κ 人机校准脚本。

---

### 方向 C：AI 全栈工程实习（后端 / 全栈方向）

**智旅云图（trip-agent）｜全栈异步 AI 旅行规划与实时流式平台**（个人独立开发 · 2026.11）
> 技术栈：FastAPI / SQLite (WAL) / Redis / Vue 3 + TypeScript / Nginx / Docker Compose / GitHub Actions

- **高并发异步后端与 SSE 实时链路**：基于 FastAPI 设计 REST + SSE 双协议接口，实现 `POST + ReadableStream` 实时推送 Agent 推理与工具调用进度（配合 Nginx `proxy_buffering off` 与 15s 心跳防断连）；将 CP-SAT、Chroma、SQLite 与 MCP 阻塞调用全量卸载 `asyncio.to_thread`，工具并行改用 `asyncio.gather`，消除事件循环卡顿。
- **生产级防护、FinOps 遥测与多源降级**：落地 `X-Request-ID` 全链路追踪、基于 `ContextVar` 的分阶段 FinOps 用量采集与 `GET /trips/stats` 看板、按 IP 滑动窗口限流（`RATE_LIMIT_RPM`，仅保护高成本 POST 端点返回 `429` + `Retry-After`）、零 Token Preflight 护栏（防 Prompt Injection/越界/省级误输入）、Rerank 双级缓存（热命中 P50 `-50.7%`）与 stdio MCP 常驻连接池；Redis/天气/Rerank 均支持故障无感降级。
- **全栈交互与 CI/CD 交付**：基于 Vue 3 + TypeScript 实现全国 372 城两级选择、V1 截图自动填表（GLM-4V-Flash，字段准确率 95%/幻觉率 0%）、实时 Agent 时间线组件与多轮版本 Diff 血缘卡片；完成 Docker Compose 三容器编排实测与 GitHub Actions CI（后端 181 条单测含知识库一致性门禁 0 告警 + 前端 `vue-tsc` & `vite build`）。

---

### 简历避坑对照表（千万别写错）

| ❌ 扣分写法（面试一问就露馅） | ✅ 推荐写法（有数据、有边界、经得起追问） |
|---|---|
| “使用多智能体架构提升行程规划效果 100%” | “对比验证 M2 多智能体与 best-of-3 打平（3.70 vs 3.70），据此放弃冗余多 Agent，转用 Neuro-Symbolic Hybrid” |
| “接入 RAG 大幅提升准确率” | “通过去噪分块 + 规则改写（防跨城漂移）+ BM25/RRF + 双级缓存 Rerank，36 题噪声从 34.4%→4.4%、城市过滤跨城污染 0%、热缓存 P50 降 50.7%” |
| “基于大模型实现 100% 可用旅行规划” | “在全成本 `test` 集（n=20，`glm-4-flash`）上，通过 Hybrid 协同与 4 例失败根因修复，将硬约束由纯 ReAct 0% 提至 80%→100%、软约束达 87.5%、输出 Token 降 80%” |

---

## 二、60 秒现场 / 录屏演示脚本

> **适用场景**：视频面试共享屏幕、简历附带 B 站/GitHub 60 秒演示 GIF/视频。
> **提前准备**：本地提前运行 `.\start.bat`（或前后端分别启动），确认 `.env` 已配置 `LLM_API_KEY`（智谱 `glm-4-flash` 免费即可），浏览器打开 `http://127.0.0.1:5173`。

### 分秒操作与口述脚本

| 时间段 | 页面操作 | 口述核心（说给面试官听） | 镜头焦点 |
|---|---|---|---|
| **00:00–00:10** | 首页选择「北京市」→ 3 天 → 预算 `2700` → 酒店「舒适型」→ 兴趣勾选「历史」「美食」→ 约束输入「**不早起、带老人**」→ 引擎选 **Hybrid** 点击生成 | “这是一条既有全费用预算约束，又有‘不早起、带老人’软约束的真实规划请求，后端走的是 Neuro-Symbolic Hybrid 引擎。” | 表单约束 + 预算输入 |
| **00:10–00:25** | 停留实时流面板，观看 SSE 逐帧弹出 `search_pois` → `search_guides` → `optimize_schedule`（耗时 ~10ms）→ `submit_itinerary` | “前端通过 POST SSE 实时展示工具调用轨迹；注意这一步——LLM 没有自己硬算时间，而是把‘不早起/带老人’翻译成参数调了 CP-SAT 求解器工具，几毫秒算出零冲突排程后直接零抄写提交。” | `AgentStreamPanel` 里的 `optimize_schedule` 步骤 |
| **00:25–00:40** | 向下滚动结果页，依次扫过：① 每日行程出发时间（均 ≥ 09:30 且无爬山高强度点）；② 全成本账单（门票+具体酒店+餐饮+交通 ≤ 2700）；③ 小红书攻略引用卡（带原文溯源链接） | “看结果：每天都是 09:30 以后出发、节奏轻松，总预算覆盖酒店餐饮门票都在 2700 以内，下方附带去噪 RAG 召回的小红书预约避坑攻略与原文溯源。” | 行程时间 + 预算进度条 + RAG 攻略卡 |
| **00:40–00:52** | 在结果页「智能调整」输入框输入：`把第1天换成更轻松的室内博物馆，不要太早出门`，点击流式修订 → 弹出 **RevisionDiffCard** | “支持多轮局部修订：后端通过 Context 压缩 + `locked_days` 锁住后两天不乱动，修订完自动弹出按天增删改的 Diff 对比卡，并可在顶部版本链自由回溯。” | `RevisionDiffCard` 增删改对比 + 版本号 v1/v2 |
| **00:52–01:00** | 切到终端或 README 表格展示 `summary_fullcost_test_hybrid_v2.md` 与 `rag_eval.md` | “这套架构有完整的误差闭环：同模型对比纯 ReAct，硬约束从 0%→80% 再经根因修复做到 20/20（100%）、软约束 87.5% 全场第一、输出 Token 降 80%、提速 4.4 倍；RAG 噪声 34.4%→4.4%、热缓存 P50 降 50.7%，还有 FinOps `/trips/stats` 看板与 181 条 CI 单测和知识库门禁兜底。” | 四方评测与 RAG 缓存对比表 |

---

### 现场断网 / API 限流 30 秒离线兜底方案

万一面试现场遇到网络波动或免费 LLM 接口限流，**千万不要慌**，直接切到终端执行以下 2 条零外网命令即可稳稳展示硬实力：

```powershell
# 1) 毫秒级离线演示（打印完整行程 + 全成本账单 + 8 类硬断言 + 软约束校验）
python backend/scripts/demo.py --config g3 --request '{"city":"北京","days":3,"budget_cny":2700,"hotel_level":"舒适型","interests":["历史","美食"],"constraints":[{"text":"不早起","kind":"soft"}]}'

# 2) 一键跑离线 RAG 消融（展示噪声率 34.4% -> 4.4%）
python backend/scripts/evaluate_rag.py
```

同时口述：“免费模型公网限流时系统可秒级降级到确定性 CP-SAT 求解引擎和本地 BM25 检索，不依赖外网也能给出 100% 满足硬约束的行程和可复现评测。”——这反而会成为展示**工程降级意识**的加分项！

---

## 三、投递前 5 分钟 GitHub 检查清单

- [ ] 仅推送 `trip-agent/` 目录，**不要**把上层目录的 `DockerDesktopInstaller.exe` 或临时文档放进仓库；
- [ ] 确认 `.env`、`backend/data/app.db`、`backend/data/chroma/` 未被 `git status` 追踪（已配置 `.gitignore`）；
- [ ] 把 `README.md` 顶部 GitHub Actions CI Badge 确认指向你推送后的仓库，并打开 GitHub 页面验证 Mermaid 架构图与 4 张 UI 截图正常渲染；
- [ ] 给仓库加上清晰的 GitHub Description 与 Topics：`ai-agent`、`neuro-symbolic`、`rag`、`fastapi`、`or-tools`、`mcp`、`vue3`；
- [ ] 简历上的仓库链接填好后，自己用无痕窗口点开确认可正常访问。
