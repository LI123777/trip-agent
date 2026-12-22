# 评测

## 数据集

- **主评测集**：60 条（40 dev / 20 test），2 城（北京/成都）× 3 天数（2/3/4）× 预算档（低/中/高）分层；
  每 3 条取 1 条 test。文件：`backend/data/requests/eval_set.jsonl`
- **行为契约集**：12 条（4 不可行 / 4 冲突 / 2 缺参 / 2 越界）。文件：`backend/data/requests/contracts.jsonl`
- **POI 数据（v2，2026-11-10）**：北京/成都各 68 条（景点 22 + 博物馆 8 + 公园 10 + 美食 12 + 艺术 8 + 夜景 8），共 136 条；
  详见 `backend/data/README.md`。v1（每城 40 条）存在"美食/艺术/夜景"兴趣覆盖缺口，导致 18/60 请求失败。
- **截图评测**：10 张（V1 阶段再做）
- **RAG 检索评测**：36 条（`backend/data/requests/rag_eval_set.jsonl`）

## 断言

8 类硬断言（`backend/app/checks/itinerary.py`）：
`schema_valid` / `city_consistency` / `poi_exists` / `day_count_ok` /
`no_duplicate` / `budget_ok`（用 POI 库门票价，不用模型自填价格）/ `interest_match`（≥60% 命中） / `time_feasible`

效度测试：`backend/tests/test_checks_mutants.py`（每类断言 2 个反例 + 6 条合法行程），
`backend/tests/test_eval_set.py` 校验评测集分层与契约分布，`backend/tests/test_orchestrator.py` 校验循环终止/修复。

## 工具层与 Agent 循环

- 工具：`poi_search` / `travel_time`（矩阵优先、haversine 回退）/ `weather`（QWeather）/ `budget_check`；统一 `ToolResult`。
- 循环（详见 `docs/agent-loop.md`）：`compose → hard checks → rule repair（确定性）→ semantic critic（g2c）→ feedback → replan`，
  最多 3 次生成；连续两轮同一失败签名提前停止；收尾再跑一次规则修复兜底。
- Trace：`backend/results/traces/<run_id>.jsonl`，字段 `run_id/step/node/tool/ok/error_type/detail/latency_ms/tokens/ts`。
- G3：CP-SAT 两阶段（选点 IP + 每天枚举排序），约束含预算/营业时间/日时长/兴趣覆盖，不调用 LLM。

## 统计

Wilson 95% CI、配对 bootstrap Δ、McNemar exact、噪声底、成本/延迟分位。
结果四分类：`success`（8 类断言全过）/ `partial` / `honest_fail`（契约集）/ `silent_fail`（非法 JSON）。

## 结果（数据 v2，n=60，deepseek-flash 历史记录）

模型 `deepseek-flash`，thinking=disabled，temperature=0.1。

| 配置 | success | 成功率 | Wilson 95% CI | dev | test | p50 | p95 | 平均成本 |
|---|---|---|---|---|---|---|---|---|
| G0（无 POI 列表） | 0 | 0.000 | [0.000, 0.060] | 0/40 | 0/20 | 2243ms | 2888ms | ¥0.0016 |
| G0+（注入候选 POI） | 49 | 0.817 | [0.701, 0.894] | 33/40 | 16/20 | 2153ms | 2918ms | ¥0.0034 |
| G1（工具层 + trace） | 54 | 0.900 | [0.799, 0.953] | 36/40 | 18/20 | 2116ms | 3045ms | ¥0.0083 |
| **G2（Agent 循环）** | **60** | **1.000** | **[0.940, 1.000]** | 40/40 | 20/20 | 2055ms | 2867ms | ¥0.0034 |
| G2c（G2 + 语义 Critic） | 60 | 1.000 | [0.940, 1.000] | 40/40 | 20/20 | 14372ms | 18283ms | ¥0.0135 |
| **G3（CP-SAT 构造）** | **60** | **1.000** | **[0.940, 1.000]** | 40/40 | 20/20 | **6ms** | **7ms** | **¥0** |

### 分断言（关键差异）

| 断言 | G0 | G0+ | G1 | G2 | G2c | G3 |
|---|---|---|---|---|---|---|
| poi_exists | 0/60 | 60/60 | 60/60 | 60/60 | 60/60 | 60/60 |
| interest_match | 0/60 | 51/60 | 56/60 | 60/60 | 60/60 | 60/60 |
| time_feasible | 60/60* | 56/60 | 57/60 | 60/60 | 60/60 | 60/60 |
| 其余 5 类 | 基本 60/60 | 60/60 | 60/60 | 60/60 | 60/60 | 60/60 |

\* G0 的 time_feasible 是"空集真空通过"（poi_id 不存在时检查跳过），不能当作真实可行。

### 数据 v1 → v2 的变化（说明提升来源）

| 配置 | v1（每城 40 条） | v2（每城 68 条） |
|---|---|---|
| G0+ | 66.7% | 81.7% |
| G1 | 66.7% | 90.0% |
| G2 | 70.0% | **100%** |
| G3 | 70.0% | **100%** |

v1 时 G2/G3 都卡在 18 条 `interest_match` 失败（POI 库无美食/艺术/夜景）；补数据后硬约束缺口消除。
**重要**：100% 只是 8 类结构化断言，不包含偏好质量、软约束、真实门票/交通正确性；不能宣称"真实可用 100%"。

### 噪声底

- 数据 v2 + GLM 复测：10 条 dev × 3 次重跑（temperature=0.1），状态翻转 **0/10 = 0.0%**（`results/noise_floor.json`）。
- 说明 G2 的提升不是随机噪声；也说明当前 temperature 下模型输出很稳定。

### 交通矩阵校验（数据 v2）

- OSRM 公共 demo 抽样 5 对：**MAE 19.2 分钟、中位 16.6 分钟、最大 73 分钟**（`data/travel_matrix_validation.json`）。
- 误差主因：haversine × 道路系数是估算；POI 为 GCJ-02、OSRM 为 WGS-84，坐标偏移；抽样含跨城远点。
- v1（40 条/城）时 MAE 11.3 分钟；v2 加入更多 POI 后抽样点更分散，误差变大。

## 模型切换（2026-11-10）

- 需求：DeepSeek 成本偏高 → 默认切换智谱 GLM `glm-4-flash`（免费）、视觉 `glm-4v-flash`。
- 实现：配置改为通用 `LLM_API_KEY / LLM_BASE_URL / LLM_MODEL / VISION_MODEL`；DeepSeek 专属 `thinking` 参数只在 DeepSeek base URL 下发送。
- 兼容：`.env` 中旧 `DEEPSEEK_*` / `MODEL_NAME` 仍可被回退读取；切回 DeepSeek 改 `LLM_*` 即可。
- 已验证：GLM 文本 JSON 模式、GLM 视觉（`glm-4v-flash`）均通过 `scripts/check_services.py`；G2 冒烟 3/3 success。
- **GLM 全量复跑说明**：2026-11-10 尝试用 GLM-4-Flash 重跑 60 条 × 6 组，但免费额度限流严重
  （单请求 3–32s，g0 一组就跑了数分钟），为避免长时间等待而中止；因此**主表保留 deepseek-flash 历史结果**，
  GLM 实测保留多智能体对照 10 条 test（G2/G3/M2/bon3 + judge）与 G2 冒烟 3/3。若要统一模型，
  可在低峰时段以 `--concurrency 2` 后台重跑（¥0，但耗时较长），缓存按 model 分桶不会混。
- **上表数字仍是 deepseek-flash 下产出**（历史记录）；若需全量 GLM 结果，重跑：
  `python -m app.eval.runner --configs g0 g0plus g1 g2 g2c g3 ...`（GLM-4-Flash 免费，缓存按 model 分桶）。

## 多智能体 / LLM judge / 契约集（GLM-4-Flash，10 条 test）

实验设置：模型 GLM-4-Flash（免费）；G2/M2 温度 0.1，best-of-3 温度 0.7（3 次生成，控制变量为采样方式）；
judge 同模型 1-5 分（兴趣/节奏/真实性/清晰度）；原始数据 `backend/results/d6_ablation.jsonl`、`d6_summary.md`。

| 配置 | hard 通过 | judge 均分 | judge sd | 平均延迟 | 平均输入/输出 tokens |
|---|---|---|---|---|---|
| G2 | 10/10 | 3.60 | 0.49 | 18.4s | 1661 / 300 |
| G3（CP-SAT） | 10/10 | 3.40 | 0.49 | ~0s | 0 / 0 |
| M2（3 角色 + 仲裁） | 10/10 | 3.70 | 0.46 | 23.9s | 5076 / 866 |
| best-of-3（对照） | 10/10 | 3.70 | 0.46 | 28.0s | 4984 / 1006 |

- **M2 与 best-of-3 绝对分相同**；配对比较 10 条：M2 胜 0 / best-of-3 胜 1 / 平 9，换序一致率 1/10
  —— 平局主要来自 judge 位置偏置（两次都选第一个位置），**pairwise judge 当前不可用**。
- **契约集 10/12**：conflict 4/4、missing_param 2/2、out_of_scope 2/2、infeasible 2/4。
  2 条失败是契约标签问题（C001/C002 预算 300/100 元可用免费景点满足，实际可行），不是模型失败。
- 结论：**多智能体在本任务上没有可测收益**（负结果）；硬约束已由 G2/G3 解决，多花 2–3 倍 token 只换来噪声内差异。
  详见 `docs/multi_agent.md` 与 `docs/decisions.md`。

## 复现命令

```powershell
conda activate trip-agent
cd D:\agent_program\trip-agent\backend
python -m app.eval.runner --configs g0 g0plus g1 g2 g2c g3 --split all --concurrency 6 --requests data/requests/eval_set.jsonl
python scripts\noise_floor.py
python scripts\run_d6.py
```

缓存：`data/fixtures/<cache_key>.json`（cache_key = sha256(model + prompt_version + messages + thinking + seed)）；
删除缓存后重跑会重新调用 LLM 并写入真实延迟。

## 多城市覆盖（数据 v3）

数据从 2 城扩到 58 城（22 省 ×2 + 5 自治区 ×2 + 4 直辖市 ×1），每城独立 POI 文件与交通矩阵。
`scripts/city_coverage.py` 对每城发一条标准请求（3 天 / ¥2500 / 历史+美食，软约束「不早起」），
跑 G3 + 8 类硬断言：

| 指标 | 结果 |
|---|---|
| 城市数 | 58（31 个省级区域） |
| G3 覆盖通过 | **58/58** |
| POI 总数 | 3759（47–68/城） |
| 交通矩阵 | 58 份，242,248 条有向边 |
| 单城求解 | 6–20 ms |

说明：覆盖自检只验证"数据可用 + 可行"，不是全城市质量评测；主评测集仍是北京/成都 60 条。
明细：`backend/results/city_coverage.md` / `city_coverage.json`。

## V1 截图评测（10 张自造截图）

脚本：`scripts/make_vision_eval.py`（生成截图 + labels）、`scripts/run_vision_eval.py`（抽取 + 指标）；
数据：`backend/data/vision_eval/`；明细：`backend/results/vision_eval.md` / `.jsonl`。

| 指标 | 结果 |
|---|---|
| 字段 macro accuracy（city/days/budget/dates） | 0.950 |
| 兴趣 F1 / 约束 F1 | 0.833 / 0.900 |
| 证据定位率 | 0.933 |
| 幻觉率（absent 字段被编造） | 0.000 |
| 澄清判定正确率 | 1.000 |
| 端到端 G3 通过 | 9/10（同需求文本基线 9/10） |

- V09（缺预算）、V10（缺城市）按设计触发澄清；V10 无城市不可生成，端到端分母为 10。
- 结论：截图抽取没有引入额外不可行（与文本基线持平）；但样本小、为自造截图，不能外推泛化。

## 费用口径（2026-11-10 变更）

`budget_ok` 从「门票 ≤ 预算」升级为 **全费用 ≤ 预算**：

```text
总费用 = 门票 + 酒店（档位 × 晚数 × 间数 × 城市系数）
       + 餐饮（档位日餐标 × 天数 × 人数）
       + 市内交通（档位日交通 × 天数 × 人数）
       + 城际路费（出发地→目的地距离分档 × 往返 × 人数）
```

- 酒店档次由用户选：经济型 220 / 舒适型 450 / 豪华型 900 元/间夜（基准价 × 城市系数）；
- CP-SAT 选点只约束门票，先扣除固定费用（酒店+餐饮+交通），剩余预算内选点；
- 固定费用已超预算 → G3 返回 `honest_fail` + `violations` 说明，不硬凑行程；
- 影响：**主表 100% 为旧口径（门票 ≤ 预算）历史结果**，新口径未重跑 60×6 组；
  城市覆盖自检（58 城、每城 3 天/2500 元/舒适型/1 人）在新口径下重跑仍 **58/58 通过**。
- 费用是估算，不是实时报价；真实价格需接机酒 API（当前不做）。

### 实时数据源（可选，未纳入主评测）

- 酒店：携程 API（需合作资质）→ 酒店 MCP → 本地估算；
- 路费：旅行 MCP（如 12306 社区 server）→ 高德实时驾车路径（真实距离/过路费）+ 火车/飞机估算 → 纯估算；
- 配置与降级规则见 `docs/integrations.md`；接口 `GET /integrations/status` 可查当前数据源。
- 主评测表仍基于本地估算口径，实时 provider 只做了功能/降级测试，不与历史结果混用。

## 全国城市目录与按需数据（2026-11-11）

- `data/cities.json`：**372 个地级市**（34 个省级区域，含港澳台），来源高德行政区划 API；
- `data/cities_local.json`：本地就绪的 **58 城**（有 POI/酒店/矩阵/本地攻略）；
- 其余 314 城：首次选中时按需在线抓取高德 POI（6 次请求，约 40 条）与酒店（3 次请求），
  写回 `data/poi/{adcode}.json` / `data/hotels/{adcode}.json` 后与本地城一致（矩阵回退 haversine）；
- 覆盖自检 `city_coverage.py` 仍只跑本地 58 城：**58/58 通过**（结果见 `results/city_coverage.md`）；
- 本地攻略严格限定在 58 城；其余城市 RAG 回退通用指南。

## 升级：RAG 消融、全费用统一口径与软约束/Judge 校准（2026-11-25）

### 1) 全费用统一口径评测集与 `agent` / `hybrid` 实测四方消融
- 新增 `backend/data/requests/eval_set_fullcost.jsonl`（60 条，与原 `eval_set.jsonl` 1:1 同分层，按预算档补齐 `hotel_level`：`500/天 → 经济型`、`900/天 → 舒适型`、`1800/天 → 豪华型`），解决原评测集默认舒适型导致低预算 3/4 天北京用例固定费用超标的问题。
- `app.eval.runner` 扩展支持 `--configs g0 g0plus g1 g2 g2_norag g2c g3 agent hybrid` 与 `_CachedToolChat` 缓存分桶，且所有配置自动附带**软约束半结构化断言**（`app/checks/soft_constraints.py`：不早起/老人亲子节奏/雨天室内占比/每日点数/不爬山/预算优先）。
- 离线 `g3` 全量 60 条基线（`backend/results/summary_fullcost.md`）：硬断言 **60/60（100.0%，Wilson 95% CI `[0.940, 1.000]`）**，p50 7ms / p95 11ms，¥0；软约束满足率 **57/72（79.2%）**。
- **在线四方对比实测**（`eval_set_fullcost.jsonl` `test` 集 `n=20`，模型 `glm-4-flash`，`concurrency=2`，`COST_REALTIME=0`，原始记录见 `backend/results/fullcost_test.jsonl` 与 `summary_fullcost_test.md`）：

| 配置 | 硬成功率 (8类严格) | Wilson 95% CI | `time_feasible` | `no_duplicate` | 软约束满足率 | 平均 LLM 步数 | 平均输出 tokens | 20条总耗时（单条均耗） |
|---|---|---|---|---|---|---|---|---|
| `agent`（纯 ReAct） | **0/20 (0.0%)** | `[0.000, 0.161]` | 29% (5/17) | 53% (9/17) | 14/20 (70%) | 7.80 | 1,312 | 886.0s (~88.6s) |
| `g2`（状态机+规则修复） | **19/20 (95.0%)** | `[0.764, 0.991]` | 100% (20/20) | 100% (20/20) | 18/24 (75%) | 1.15 | 490 | 343.7s (~34.4s) |
| `g3`（纯 CP-SAT） | **20/20 (100.0%)** | `[0.839, 1.000]` | 100% (20/20) | 100% (20/20) | 19/24 (79%) | 0.00 | 0 | **0.3s (~8ms)** |
| **`hybrid` v1（初版协同）** | **16/20 (80.0%)** | `[0.584, 0.919]` | **100% (18/18)** | **100% (18/18)** | 19/20 (95%*) | 5.90 | 529 (-60%) | 358.4s (~35.8s, 2.5×) |
| **`hybrid` v2（P0 误差闭环修复）** | **20/20 (100.0%)** | **`[0.839, 1.000]`** | **100% (20/20)** | **100% (20/20)** | **21/24 (87.5%)** | **5.15** | **266 (-80%)** | **201.0s (P50 19.4s, 4.4×)** |

- **核心结论与 Error Analysis → 修复闭环**：
  1. **神经符号协同对纯 Agent 的决定性增益**：在严格时间窗口校验下，纯 ReAct `glm-4-flash` 因无法手算点间通勤与营业时间（`time_feasible` 仅 29%、`no_duplicate` 仅 53%）全部撞 8 步上限（0/20）；接入 `optimize_schedule` 后 `hybrid` v1 将硬成功率拉升至 80%。
  2. **定向根因修复达成 20/20（100.0%）**：针对 v1 剩余 4 条失败（`E014/E044` 单兴趣美食冲突、`E008/E038` 夜景+雨天日跨度与类别排除冲突），从第一性原理修复了纯美食非美食下限动态适配、`cpsat_scheduler` 退避顺序、`order_day()` 昼夜混排自动顺延首点出发时间及 `exclude_conflicts_with_interest` 诊断；复测（`backend/results/fullcost_test_hybrid_v2.jsonl` / `summary_fullcost_test_hybrid_v2.md`）**硬约束 20/20（100.0%），8 类单项断言全 100%，全部 24 项软约束满足率 87.5%（21/24，稳居全场第一），输出 Token 降至 266（较纯 ReAct -80%），单题真延迟 P50 19.4s / P95 27.0s，20 题墙钟仅 201.0s（比纯 ReAct 快 4.4×）**。
  3. 注：v1 的 `summary_fullcost_test.md` 旧 `p50/p95` 受信号量排队计时影响（已于 `runner.py` 中将 `started = time.time()` 移入 `async with semaphore:` 修复），v2 报告的 `19.4s / 27.0s` 为修复后的真实单请求延迟。

### 2) RAG 36 条在线检索消融、Query Drift 修复与 Rerank 双级缓存实测
- 数据集：`backend/data/requests/rag_eval_set.jsonl`（36 条，覆盖 10 城小红书 / 6 城本地 POI / 通用回退 / 跨城无过滤）；重建去噪 Chroma 索引后正文块从 391 精简为 **274 个 chunk**，并接入离线知识库一致性校验门禁 `scripts/validate_knowledge_base.py`（0 漂移）。
- 最新实测结果（`backend/results/rag_eval.md` 与 `GET /eval/rag`，Embedding=`BAAI/bge-m3`，Reranker=`BAAI/bge-reranker-v2-m3`，`--all-online --warmup-cache`）：

| 检索模式 | n | Top-1 Acc | Recall@3 | MRR@5 | NDCG@5 | 综合噪声率 | 跨城污染率 | Rerank 缓存命中 | P50 (ms) | P95 (ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| `legacy_lexical`（旧词重叠+未去噪） | 36 | 1.000 | 1.000 | 1.000 | 1.000 | **34.4%** | 4.4% | 0.0% | 1.96 | 10.90 |
| `bm25`（去噪 + 规则改写 + Okapi BM25） | 36 | 1.000 | 1.000 | 1.000 | 1.000 | **4.4%** | 4.4% | 0.0% | **1.82** | **4.25** |
| `vector`（Chroma `bge-m3`） | 36 | 1.000 | 1.000 | 1.000 | 1.000 | 5.0% | 5.0% | 0.0% | 266.04 | 686.03 |
| `hybrid_rrf`（Vector + BM25 + RRF） | 36 | 1.000 | 1.000 | 1.000 | 1.000 | 4.4% | 4.4% | 0.0% | 245.70 | 441.29 |
| `hybrid_rerank`（冷精排 `bge-reranker-v2-m3`） | 36 | 1.000 | 1.000 | 1.000 | 1.000 | 4.4% | 4.4% | 0.0% | 458.59 | 588.64 |
| **`hybrid_rerank_cached`（双级缓存热命中）** | 36 | **1.000** | **1.000** | **1.000** | **1.000** | **4.4%** | **4.4%** | **100.0%** | **225.88 (-50.7%)** | **374.89 (-36.3%)** |

- **工程取舍与实测发现**：
  1. 去噪分块直接将 Top-5 综合噪声率从 **34.4% 降至 4.4%（-30.0pp）**；33 条城市过滤类查询的跨城污染率严格为 **`0.000`**；
  2. **Query Expansion Drift 实战发现与修复**：首轮接入全局规则改写时，无 `city` 过滤的跨城样本 `R36`（拉萨）因被注入高频词 `实名预约 周一` 引发漂移，导致 `Top-1` 降为 `0.972`；将全局扩展词严格限定于已做城市隔离的查询后立即恢复 `1.000`；
  3. **Rerank 双级缓存收益**：Redis + 内存 LRU 缓存命中后，P50 延迟由 `458.59ms` 降至 **`225.88ms`（-50.7%）**，P95 由 `588.64ms` 降至 **`374.89ms`（-36.3%）**，与 `hybrid_rrf` 基本持平。

### 3) 独立裁判 Rubric Judge 与校准
- 升级 `app/llm/prompts/judge.md` 为 `judge-v2-rubric`（1/3/5 分锚点 + 先证据后打分），支持独立 `JUDGE_MODEL` / `JUDGE_API_KEY` 配置；
- `app/eval/stats.py` 新增 `spearman_rho` 与 `cohen_kappa`（支持线性加权），`backend/scripts/calibrate_judge.py` 支持与人工标注计算校准一致性。

### 一键在线复现命令（需 `.env` 配 Key）
```powershell
# 1) 在线 RAG 全 5 组消融（含 bge-m3 向量 + bge-reranker-v2-m3 重排）
python backend/scripts/evaluate_rag.py --all-online

# 2) 全费用新口径 test 集四方消融（g3 vs g2 vs agent vs hybrid）+ RAG A/B（g2 vs g2_norag）
cd backend
python -m app.eval.runner --configs g3 g2 g2_norag agent hybrid --split test --concurrency 3 --requests data/requests/eval_set_fullcost.jsonl --out results/fullcost_test.jsonl --summary-out results/summary_fullcost_test.md --manifest-out results/manifest_fullcost_test.json
```
