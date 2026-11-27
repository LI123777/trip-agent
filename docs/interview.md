# 面试深挖宝典（AI 应用 / Agent / RAG 实习版）

> **原则**：所有数字均来自 `backend/results/` 可复现文件与自动化单测；既讲清架构收益，也主动交代实验边界与负向结果——面试官最看重工程判断力而非盲目吹指标。

---

## 1. 2 分钟标准项目陈述（直接背诵骨架）

> “我独立设计并落地了 **trip-agent（智旅云图）**——一个面向复杂硬约束旅行规划场景的 **Neuro-Symbolic Hybrid（神经符号协同）Agent 全栈平台**。
>
> **痛点与核心架构**：旅行规划既有软性的语义意图（不早起、带老人、看小红书避坑攻略、多轮局部修改），又有严格的数学硬约束（营业时间窗、跨天去重、地理动线、门票+酒店+餐饮+路费全费用预算）。实测在免费轻量模型 `glm-4-flash` 上，**纯 ReAct Function Calling Agent 的 8 类硬约束全过率是 0/20（0%）**——模型根本算不对时间窗，还反复抄写长 JSON。所以我把 **OR-Tools CP-SAT 两阶段求解器封装为工具 `optimize_schedule`**，让 LLM 只负责理解自然语言、翻译软约束参数（如 `earliest_start`、`max_per_day`、`locked_days`）与调用工具，求解器毫秒级产出精确排程，最后用 `submit_itinerary(use_solved=True)` 零抄写幻觉提交。
>
> **量化结果**：在 60 题全成本评测集（`eval_set_fullcost.jsonl`）的 `test` 集（n=20）上，相比纯 ReAct，**初版 Hybrid v1 先把硬约束从 0% 拉到 80.0%；随后我对剩余 4 题做逐例 Error Analysis，定位并从第一性原理修复了单兴趣美食与 `min_non_food_per_day` 冲突、以及昼夜混排日跨度冲突，复测 Hybrid v2 达到 `20/20 (100.0%)` 硬约束全过、全量 24 项软约束满足率 `87.5%`（全场最高，超过纯求解器 79% 和状态机 G2 的 75%）、平均输出 Token 直降 80%（1,312 → 266）、端到端提速 4.4 倍（201.0s，真 P50 19.4s）**；纯 CP-SAT 引擎 G3 全量 60/60（100%），P95 11ms、零 LLM 成本。
>
> **RAG 与工程闭环**：攻略检索上，我做了**去噪分块（391 → 274 块）+ 版本化规则 Query Rewrite + 纯 Python Okapi BM25 + bge-m3 向量 + RRF 融合 + 双级缓存 bge-reranker-v2-m3 精排 + 离线知识库一致性 CI 门禁**，36 题实测将**综合噪声率从 34.4% 压到 4.4%（-30.0pp），所有城市过滤查询跨城污染率严格 0.000，双级 Rerank 缓存将热查询 P50 延迟从 458.59ms 降到 225.88ms（-50.7%）**；过程中还现场捕获并修复了无城市过滤下的 Query Expansion Drift。同时我还做了**负向实验**，证明 3 角色多智能体（M2）与 best-of-3 打平（3.70 vs 3.70）却多花 2–3× Token，果断放弃伪多 Agent。工程上补齐了 **SSE 实时工具流、多轮修订 Diff 血缘、Context 滑动裁剪、MCP 常驻连接池+熔断、Preflight 注入与省级输入拦截、基于 ContextVar 的分阶段 FinOps `/trips/stats` 看板、滑动窗口限流、Docker Compose 与 181 条后端 CI 单测**。”

---

## 2. 2026 AI 应用岗必考 8 大深挖题（含连环追问）

### Q1. 为什么做 Neuro-Symbolic Hybrid，而不是纯 ReAct 或纯规则？
- **源码锚点**：`backend/app/orchestrator/tool_agent.py`、`backend/app/optimizer/cpsat_scheduler.py`、`backend/app/llm/prompts/hybrid_planner.md`
- **核心回答**：
  - **纯 ReAct（`agent`）的短板**：实测 `test` 集 `0/20`（`time_feasible` 仅 29%，`no_duplicate` 仅 53%），小模型在多步 tool calling 中做时间加减法和跨天去重极易出错，且每次重新生成完整 JSON 导致平均输出 `1,312 tokens`、单题耗时 ~88.6s。
  - **纯求解器（`g3`）的短板**：虽然硬约束 60/60（100%）且 P95 11ms，但面对自然语言软约束（如“雨天备选”“把第 1 天换成室内博物馆”）和攻略解读泛化能力弱，软约束满足率仅 `79.2%`。
  - **Hybrid 的分工**：LLM 擅长的语义解析与工具调度 + CP-SAT 擅长的离散组合优化。`optimize_schedule` 返回解后缓存于 `AgentToolbox.last_solved_itinerary`，LLM 只需传 `submit_itinerary(use_solved=True)` 即可零抄写幻觉提交，输出 Token 直降 **60%**（`529 tokens`），软约束跃升至 **95.0%**。
- **面试官追问：“初版 Hybrid 只有 80%（16/20），你们是怎么迭代到 100%（20/20）的？”**
  - **王牌答法（完整 Error Analysis 闭环）**：初版 4 题未通过全部做了逐例日志诊断，发现不是模型随机抽风，而是两类结构性缺陷：
    1. `E014` / `E044`：用户兴趣只有单一的 `["美食"]`，但 `tool_agent.py` 默认传了 `min_non_food_per_day=2`（且 `_submit_itinerary` 也硬编码每天 ≥2 非美食点），与硬断言 `interest_match >= 60%` 数学互斥；且 `cpsat_scheduler.py` 退避时先放弃了硬约束 `enforce_interest=False` 而死守软多样性约束。
    2. `E008` / `E038`：用户同时要求 `["夜景"]`、`雨天备选` 与 `带老人`。① `order_day()` 贪心从 09:00 排白天点，与 18:00–20:00 夜景 POI 混排时跨度达 11h > 10h 上限而判无解；② LLM 有时把 `attraction` 误塞进 `exclude_categories` 导致夜景候选耗尽。
  - **第一性原理修复（绝不针对测试集硬编码）**：① 纯美食请求动态允许 `min_non_food_per_day=0`，求解器退避改为先松弛非美食偏好、优先保住硬兴趣覆盖；② `order_day()` 检测到昼夜混排超 10h 时，自动顺延首点出发时间（如 09:00 → 10:00）以满足营业窗与 ≤10h 日跨度；③ `_diagnose_infeasibility()` 新增 `exclude_conflicts_with_interest` 诊断引导 Agent 精准松弛。
  - **复测验证**：在 `eval_set_fullcost.jsonl` `test` 集（n=20，`glm-4-flash`）在线复测 `hybrid v2`，**4 例失败全部一次 PASS，硬约束 20/20 (100.0%)，全部 24 项软约束 21/24 (87.5%) 全场第一，平均输出 Token 降至 266（较纯 ReAct -80%），单题 P50 19.4s，墙钟 201.0s（比纯 ReAct 快 4.4×）**。

### Q2. 多轮对话修订怎么防止 Context 膨胀与“改一天坏三天”？
- **源码锚点**：`backend/app/orchestrator/context.py`、`backend/app/services/trip_service.py`
- **核心回答**：
  1. **紧凑日程序列化（`compact_itinerary_for_context`）**：修订时不把完整 JSON（含大量经纬度、照片 URL、电话）塞进 Prompt，只提取 `Day k: HH:MM-HH:MM Name [poi_id, cat, ¥ticket]` 的紧凑摘要，显著压缩输入 Token；
  2. **历史 Observation 滑动折叠（`trim_agent_messages`）**：当多轮工具调用消息总字符超过 `MAX_CONTEXT_CHARS`（24,000 字符）时，保护系统提示、用户指令与最近 4 条消息，自动将早期超长 `tool` 返回折叠为简短占位摘要；
  3. **多轮血缘与结构化锁定**：SQLite 维护 `session_id` / `parent_trip_id` / `revision_note` / `diff_json`，修订时通过 `format_revision_history` 注入历史修改摘要防止来回覆写，同时对未要求修改的天数传 `locked_days` 给 CP-SAT（并叠加补天/去重确定性护栏），完成后用 `compute_itinerary_diff` 生成按天增删改 Diff 落库展示。

### Q3. SSE 流式推送为什么不用 `EventSource`？容器部署踩过什么坑？
- **源码锚点**：`backend/app/api/routes/trip.py`、`frontend/nginx.conf`、`frontend/src/components/AgentStreamPanel.vue`
- **核心回答**：
  1. 浏览器原生 `EventSource` 只支持 `GET` 且不能带 JSON Body/自定义请求头，而行程生成与修订需传结构化 JSON，因此前端改用 `fetch(POST)` + `response.body.getReader()` 手动解析 `event:` / `data:` 帧；
  2. 后端使用 `asyncio.Queue` 解耦 Agent 回调（`on_event`）与 HTTP 流式生成器，空闲每 15 秒推送 `: ping\n\n` 心跳防止代理断连，响应头强制设置 `Cache-Control: no-cache` 与 `X-Accel-Buffering: no`；
  3. **Nginx 经典坑**：默认开启的 `proxy_buffering on` 会攒满缓冲区才把 SSE 一次性吐给前端，导致“转圈 30 秒然后瞬间出完”。在 `frontend/nginx.conf` 显式配置 `proxy_buffering off`、`proxy_cache off`、`proxy_http_version 1.1`、`proxy_read_timeout 300s` 后实现真·逐帧推送。

### Q4. RAG 检索怎么升级的？怎么做治理、缓存，以及踩过什么真实坑？
- **源码锚点**：`backend/app/rag/ingest.py`、`backend/app/rag/query_rewrite.py`、`backend/app/rag/retriever.py`、`backend/app/rag/reranker.py`、`backend/app/rag/knowledge_validation.py`、`backend/app/rag/faithfulness.py`、`backend/scripts/evaluate_rag.py`
- **核心回答**：
  1. **全链路工业管线**：去噪分块（391 → 274 块）→ 版本化规则 Query Rewrite（`retrieval_rules.json` + 可选 `RAG_LLM_REWRITE=1` LLM 改写，超时降级）→ 纯 Python Okapi BM25（`k1=1.5, b=0.75`）→ Chroma `BAAI/bge-m3` 向量召回 → **RRF 排名融合（`k=60`）** → **双级缓存 Cross-Encoder 精排**（`BAAI/bge-reranker-v2-m3`，Redis + 内存 LRU，无 Key/超时无感降级）；
  2. **为什么选 RRF 而不是线性加权**：余弦分在 `[0, 1]`，BM25 无上界，RRF 只依赖排名倒数 `1/(k + rank)`，尺度无关、免调参；
  3. **真实踩坑（Query Expansion Drift 查询扩展漂移）**：接入全局规则改写后第一轮在线评测时，`Top-1` 意外从 `1.000` 跌到 `0.972`——排查发现无 `city` 过滤的跨城查询 `R36`（`布达拉宫 大昭寺 八廓街 西藏牦牛博物馆`）命中全局规则被注入高频词 `实名预约 周一`，导致 Reranker 把乌鲁木齐的“预约建议”排到了拉萨前面！于是将全局扩展严格限定于已做城市隔离的查询（`if city:`），立刻恢复 `Top-1 = 1.000` 与城市过滤跨城污染 `0.000`；
  4. **双级 Rerank 缓存与离线门禁**：用 `sha256(model + query + candidate_ids)` 缓存全候选精排分数，实测将热查询 P50 延迟从 **`458.59ms` 压到 `225.88ms`（-50.7%）**、P95 从 `588.64ms` 压到 `374.89ms`（-36.3%），几乎抵消 Cross-Encoder 网络开销；同时把 `validate_knowledge_base()` 纳入 pytest/CI，自动检查攻略、元数据、检索规则词与 36 条评测断言零漂移。

### Q5. MCP 连接池解决了什么问题？如何防止外部工具雪崩？
- **源码锚点**：`backend/app/integrations/mcp_pool.py`、`backend/app/integrations/mcp_client.py`
- **核心回答**：
  - 早期 stdio MCP 客户端每次请求都 `subprocess.Popen` 起一个 Python 子进程、跑握手再杀掉，延迟高且易残留僵尸进程；
  - `MCPConnectionPool` 按启动命令缓存常驻子进程（连续调用复用同一 PID），通过线程锁保护并发读写，并在 FastAPI `lifespan` 关闭时统一回收；
  - **熔断与重连**：单次调用超时（默认 6s）或 EOF 自动销毁坏进程并重连一次；连续失败 ≥ 3 次触发熔断器进入 `OPEN` 态（冷却 60s），期间直接快速失败并走本地估算降级，保护主链路；
  - **动态挂载**：通过 `tools/list` 读取外部 server 的 JSON Schema，自动映射为 `mcp__{server}__{tool}` 命名空间下的 OpenAI Tool 暴露给 Hybrid/ReAct Agent。

### Q6. Prompt Injection 与成本失控如何做确定性防护？
- **源码锚点**：`backend/app/orchestrator/preflight.py`、`backend/app/core/rate_limit.py`、`backend/app/main.py`
- **核心回答**：
  - **零 Token Preflight 护栏**：在调用任何 LLM 之前先过确定性规则层，拦截四类高危/无效请求：① Prompt Injection（套取系统提示词、API KEY、角色越狱）；② 越界请求（订机票、写论文、写代码等非规划指令）；③ **非直辖市省级输入**（`province_requires_city`，如传“青海/云南省”直接拦截并优先推荐省内本地就绪城市，同时自动把“北京市”规范化为“北京”放行，给 API 直调与截图 V1 兜底）；④ 固定费用已超预算（直接返回 `honest_fail` 附费用明细，不花 Token 硬编）；
  - **FinOps 成本可观测性与限流**：基于 `contextvars.ContextVar` 实现协程隔离的分阶段用量采集（`agent_llm / planner_llm / rag_embedding / rag_rerank / query_rewrite / cpsat_solver`），零迁移落库进 `token_usage.stages` 并通过 `GET /trips/stats` 聚合全局引擎分布、P50/P95 延迟与缓存命中率；同时在中间件层维护 60 秒按 IP 滑动窗口限流（`RATE_LIMIT_RPM`，仅拦截高成本 POST 端点返回 `429` + `Retry-After`）。

### Q7. FastAPI 异步编程里踩过哪些并发坑？
- **源码锚点**：`backend/app/services/trip_service.py`、`backend/app/orchestrator/tool_agent.py`、`backend/app/rag/retriever.py`
- **核心回答**：
  1. **事件循环阻塞**：CP-SAT 求解、Chroma `PersistentClient` 查询、SQLite 同步读写与本地文件 I/O 都是阻塞调用，直接在 `async def` 里跑会卡死所有并发请求；现全部用 `asyncio.to_thread` 卸载到线程池；
  2. **并行工具调用与 Bug 修复**：早期 `tool_agent.py` 遍历模型单轮返回的多个 `tool_calls` 时串行执行且存在循环变量未隔离的缺陷；重构后先统一解析本轮全部 `parsed_calls`，再用 `asyncio.gather` 并发执行，保持 `tool_call_id` 顺序回填给 OpenAI 协议消息；
  3. **确定性缓存键**：Python 内置 `hash()` 每次进程启动都会加随机盐（`PYTHONHASHSEED`），导致多 worker 或重启后 Redis 缓存全部失效；已将 `guide_service.py` 替换为 `hashlib.sha256` 确定性摘要。

### Q8. 如何保证 LLM-as-a-Judge 与 Benchmark 数据的科学性？
- **源码锚点**：`backend/app/eval/judges.py`、`backend/app/eval/stats.py`、`backend/scripts/calibrate_judge.py`、`backend/app/eval/runner.py`
- **核心回答**：
  1. **防自偏置（Self-Preference）与人机校准**：早期单模型 pairwise 对比出现严重位置偏置（AB/BA 换序一致率仅 1/10）。后续把 Judge 拆出独立配置 `JUDGE_API_KEY` / `JUDGE_BASE_URL` / `JUDGE_MODEL` 支持异源强模型，提示词升级为分维度量表 `judge-v2-rubric`，并用 `calibrate_judge.py` 计算与人工标注的 **Spearman 秩相关 ρ** 与 **Cohen's κ**；
  2. **评测框架自身也要审 Bug**：在跑四方并发对比（`concurrency=2`）时，发现单题 P50 延迟异常高达 155s–532s，排查定位到 `runner.py` 把 `started = time.time()` 写在了 `async with semaphore:` 之前，把排队等待时间误算进了单题延迟！立即修复计时起点，并在 `docs/evaluation.md` 中诚实注明该批次按墙钟均值 `wall * concurrency / n` 折算，不偷偷篡改原始日志。

---

## 3. 核心架构经典 10 问（精简速答）

1. **为什么不用多智能体（Multi-Agent）？**
   实测 M2（culture/value/relaxed 三角色 + 仲裁）与 best-of-3 在 10 条 test 上硬约束均 10/10，Judge 均分 **3.70 vs 3.70**，配对 9/10 平局，多花 2–3× Token 毫无增量。面试时强调“先做对照实验证明不需要，再做减法”。
2. **为什么用两阶段 CP-SAT 而不是完整 VRP？**
   单日只有 2–3 个点、候选 ≤15 个，第一阶段选点 IP（预算/去重/兴趣/锁定天/必去与排除）精确求解，第二阶段全排列枚举排序精确校验营业时间、日时长与交通时间——没有最优性 gap，3 秒上限内实测 P95 仅 **11ms**，无解时还能返回结构化冲突诊断（`fixed_cost_exceeds`、`insufficient_candidates` 等）。
3. **POI 幻觉怎么防？**
   四道防线：候选白名单 → `poi_exists` 断言 → 规则修复/CP-SAT 选点（Hybrid 下直接 `use_solved=True` 杜绝 LLM 抄写 ID）→ 8 类硬断言独立变异体测试（`test_checks_mutants.py`）。
4. **为什么做 6 类半结构化软约束断言（`soft_constraints.py`）？**
   过去软约束只能靠不稳定且昂贵的语义 Critic（G2c 成本 4×、P95 18s）评估；将高频体验需求（不早起 ≥09:30、带老人每日 ≤3 点且无爬山、雨天室内占比 ≥40%、预算留余等）半结构化后，既能零成本复现，又直接量出了 `hybrid (95%) > g3 (79%) > g2 (75%) > agent (70%)` 的真实区分度。
5. **全费用模型怎么估的？预算不够怎么处理？**
   预算 = 门票（POI 真实价）+ 酒店（58 城 1,339 家高德真实名录 + 档次/城市系数估算，或携程/MCP 覆盖）+ 餐饮 + 市内交通 + 城际路费（高德真实驾车路径/MCP/距离分档）。固定费用超预算时 Preflight / CP-SAT 直接返回 `honest_fail` 附明细，绝不胡乱硬凑。
6. **多模态 V1 截图填表怎么防 VLM 幻觉？**
   GLM-4V-Flash 只负责结构化字段抽取并输出 `evidence` 与 `confidence`，必填字段（城市/天数/预算）缺失或置信度 < 0.7 自动触发 `need_clarification=true`，抽取结果仍过全套硬断言。10 张自造截图实测字段宏准确率 `0.95`、幻觉率 `0.000`、澄清正确率 `1.000`。
7. **全国 372 城与本地 58 城怎么协同？**
   本地 58 城预置完整 POI（3,759 条）、酒店（1,339 家）、交通矩阵（24.2 万条边）与 274 块去噪攻略，毫秒级响应（G3 覆盖 58/58）；其余 314 城首次选中按需调高德 API 抓取并落盘缓存，攻略自动优雅回退通用指南。
8. **Redis 挂了、LLM 挂了、Embedding 挂了怎么办？**
   全链路优雅降级：Redis 异常自动回退无缓存不 500；Rerank/Embedding 异常自动无感回退 BM25/RRF；MCP 超时自动熔断回退高德/本地估算；无 LLM Key 时 G3 确定性求解引擎仍完整可用。
9. **测试体系有多扎实？**
   后端 **`181` 条离线单测**（涵盖 8 类断言变异体、CP-SAT 昼夜混排与无解诊断、Hybrid 纯美食与工具调用/Context 裁剪、MCP 连接池与熔断、Query Rewrite 防漂移/BM25/RRF/双级 Rerank 缓存/知识库一致性门禁、SSE 流与版本 Diff、Preflight 注入与省级拦截、FinOps 分阶段遥测与 `/trips/stats`、IP 限流、Runner 缓存与并发计时），Python 3.12 下 0 Warning，接入 GitHub Actions CI（同时跑前端 `vue-tsc` + `vite build`）。
10. **如果给你继续投入 1 个月，下一步优化什么？**
    ① 把小红书/POI 语料扩充到千级以上并用更强异源模型（如 Claude/DeepSeek-R1/Qwen-Max）做人工对齐的 Judge 校准；② 将内存滑动窗口限流迁移至 Redis Lua 脚本以支持多 Worker 水平扩展，并接入 OpenTelemetry 分布式追踪；③ 按需增加服务端 ReportLab 中文 PDF 导出以进一步增强 C 端交付体验。
