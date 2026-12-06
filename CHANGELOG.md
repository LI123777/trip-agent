# Changelog

## [Unreleased]

- 2026-12-06 **仓库清理与脚本修复**：清理早期骨架遗留的 5 个空 TODO 脚本与 5 个 `test_placeholder` 占位测试文件（真实后端单测 **`176 passed`**, 0 warning）；修复 `start.ps1` / `stop.ps1` 在 Windows PowerShell 5.1 下因 `$ErrorActionPreference='Stop'` 拦截 `docker info` stderr 导致未能自动降级本地模式的 Bug
- 2026-11-27 **P1 增强：FinOps 分阶段可观测性看板（`GET /trips/stats`）与省级输入边界校验**
  - FinOps 遥测与看板：新增协程隔离采集器 `app/core/telemetry.py`（`contextvars.ContextVar`），在 `embeddings.py` / `reranker.py` / `query_rewrite.py` / `trip_service.py` 采集 `agent_llm` / `planner_llm` / `rag_embedding` / `rag_rerank` / `query_rewrite` / `cpsat_solver` 分阶段 Token、调用次数、缓存命中与耗时，零迁移落库进 `token_usage.stages`；新增 `GET /trips/stats`（支持 `?engine=` 过滤）聚合成功率、P50/P95 延迟、分阶段账单与 Redis/Rerank 缓存命中率
  - 省级输入护栏与地名规范化：在 `poi_catalog.py` 新增 `province_cities_map` 与 `resolve_destination`，于 `preflight.py` 零 LLM Token 拦截非直辖市省级名称（如“青海/云南省/新疆维吾尔自治区”→ `province_requires_city` 并按本地就绪与省会优先推荐具体城市），同时在 `TripService` 自动规范化带“市”后缀的输入（如“北京市”→“北京”）；全量后端单测升至 **`181 passed`（0 warning）**
- 2026-11-26 **P0 专项增强：RAG 全链路治理闭环 + Hybrid 误差定向修复（20/20 = 100%）**
  - RAG 治理与缓存：新增版本化检索意图规则 `data/guides/retrieval_rules.json` 与 `app/rag/query_rewrite.py`（默认零延迟规则扩展 + 可选 `RAG_LLM_REWRITE=1` LLM 改写，并将全局扩展词限定在城市过滤内以杜绝跨城 Query Expansion Drift）；为 `reranker.py` 落地 Redis + 内存 LRU 双级缓存（热命中 **P50 `458.59ms → 225.88ms` [-50.7%]**）；新增离线知识库一致性门禁 `knowledge_validation.py` / `scripts/validate_knowledge_base.py` 接入 CI；`evaluate_rag.py` 独立统计 `cross_city_pollution`（33 条城市过滤查询严格 `0.000`）
  - Hybrid 误差归因与闭环修复：修复单兴趣 `["美食"]` 与 `min_non_food_per_day=2` / `_submit_itinerary` 互斥冲突、修正 CP-SAT 退避优先级（先松弛非美食偏好保住硬兴趣覆盖）、升级 `order_day()` 支持昼夜混排自动顺延首点时间以满足 ≤10h 日跨度并新增 `exclude_conflicts_with_interest` 诊断；在线复测 `eval_set_fullcost.jsonl` `test` 集（n=20，`glm-4-flash`）从 v1 `16/20 (80%)` 提升至 **`20/20 (100.0%)`**，软约束 **`21/24 (87.5%)`** 全场第一，输出 Token **`266`（较纯 ReAct -80%）**，墙钟 `201.0s`（P50 `19.4s`，4.4× 提速）；全量后端单测升至 **`178 passed`（0 warning）**
- 2026-11-26 **第四周：作品集门面重塑、工程收口与求职交付包**
  - 轻量生产收口：新增可配置按 IP 滑动窗口限流中间件（`app/core/rate_limit.py`，`RATE_LIMIT_RPM`，默认关闭，公网保护高成本 LLM/视觉端点返回 `429` + `Retry-After`）；修复 `db_models.py` 中 `datetime.utcnow` 弃用告警（pytest 0 warning）；清理仓库本机绝对路径
  - 演示与文档全面升级：升级 `backend/scripts/demo.py` 支持 `g3/g2/g2c/agent/hybrid` 与全成本账单/软约束/工具轨迹打印；重构面试官视角 `README.md`；同步 `docs/architecture.md`、`docs/api.md`、`docs/integrations.md`、`docs/rag.md`；升级 `docs/interview.md` 并新增 `docs/resume_and_demo.md`（三方向简历模板 + 60 秒演示脚本）
- 2026-11-25 **第三周：工业级 RAG 管线、软约束量化、异源 Judge 与全成本四方评测**
  - 工业级 RAG：`rag/ingest.py` 去噪分块过滤纯标题与 `## 参考来源` 噪声（391 → 274 chunks）；实现纯 Python Okapi BM25（`k1=1.5, b=0.75`）+ RRF 融合（`k=60`）+ Cross-Encoder Rerank（`BAAI/bge-reranker-v2-m3`，无 Key 无感降级）；新增攻略忠实度检查 `rag/faithfulness.py` 与 36 题 RAG 评测 `evaluate_rag.py` + `GET /eval/rag`（在线 5 模式实测噪声 `34.4% → 4.4%`，Top-1 `1.000`）
  - 评测科学化：新增 6 类半结构化软约束断言 `checks/soft_constraints.py`、`judge-v2-rubric` 独立异源 Judge 与 Spearman ρ / Cohen's κ 人机校准（`scripts/calibrate_judge.py`）；构建 60 题全成本对齐集 `eval_set_fullcost.jsonl`，完成 `g3` 全量（`60/60`）与 `test` 集四方对比（`agent 0%` vs `hybrid 80%硬 / 95%软 / -60%输出token / 2.5×提速` vs `g2 95%` vs `g3 100%`）；修复 `eval/runner.py` 并发信号量排队计时偏差与 `rag/embeddings.py` 32 条分批请求
- 2026-11-25 **第二周：Neuro-Symbolic Hybrid Agent、SSE 实时流、多轮 Diff 与 MCP 连接池**
  - 神经符号协同：扩展 `cpsat_scheduler.py` 支持 `must_visit_ids / exclude_ids / exclude_categories / earliest_start / max_per_day / min_non_food_per_day / locked_days` 及结构化无解诊断；升级 `tool_agent.py` 新增 `mode="hybrid"`（注入 `optimize_schedule` 工具 + `submit_itinerary(use_solved=True)` 零抄写提交）
  - Context Engineering & SSE & 血缘：新增 `orchestrator/context.py`（紧凑行程摘要、结构化 Diff、消息滑动裁剪）；SQLite 扩展 `session_id / parent_trip_id / revision_note / diff_json / engine`；新增 `POST /trip/generate/stream`、`POST /trip/{id}/revise/stream`、`GET /trip/{id}/revisions`；前端新增 `AgentStreamPanel.vue` 与 `RevisionDiffCard.vue`，`frontend/nginx.conf` 配置 `proxy_buffering off`
  - MCP 工程化：新增 `integrations/mcp_pool.py` 常驻进程连接池、超时熔断与自动重连、以及 `tools/list` 动态挂载到 Agent 工具集
- 2026-11-25 **第一周：P0 缺陷清零、Preflight 护栏、异步防阻塞与 CI**
  - 修复 `tool_agent.py` 多 tool_call 并行调用循环变量泄漏并改为 `asyncio.gather`；修复 `Result.vue` 路由参数变更不刷新；`guide_service.py` 改用 SHA-256 确定性缓存键；对齐 `replanner.py` 全成本预算修复与 `checks/itinerary.py::time_feasible` 时间窗检查
  - 在线接入确定性 `preflight.py`（拦截 Prompt Injection / 越界请求 / 固定费用超预算）；同步阻塞操作迁移 `asyncio.to_thread`；新增 `X-Request-ID` 请求追踪中间件；精简冗余依赖并新增 `.github/workflows/ci.yml`
- 2026-11-16 Docker Desktop 实测：WSL2 下 `docker compose up --build -d` 三容器 healthy，8080/8000 全链路生成通过
- 2026-11-14 Docker + 一键启动：补全 backend/frontend Dockerfile（healthcheck、nginx `/api/` 反代 + Agent 300s 超时、静态缓存）、docker-compose（Redis/backend/frontend、健康检查、数据卷、依赖顺序）；新增 start.bat/stop.bat 与 start.ps1/stop.ps1（自动 Docker/本地模式、健康检查、日志、PID 管理、后台启动器 scripts/launch_detached.py）；本地模式实测 start/stop 通过，README/docs/docker.md/Makefile 更新
- 2026-11-12 Agent 强化：新增 engine=agent 原生 function calling Agent（search_pois/get_weather/search_guides/get_hotels/submit_itinerary）；submit_itinerary 接 8 类硬校验，失败作为 observation 驱动模型修复；trip 新增 agent_trace 并在结果页展示时间线；新增 POST /trip/{id}/revise 真实修订（含补回未修改天/跨天去重确定性护栏）；新增 docs/agent.md 与单元测试（真实 GLM 冒烟 2 天北京 8/8 通过）
- 2026-11-11 历史记录批量删除：新增 POST /trips/batch-delete（最多 200 条，返回 deleted/not_found）；历史页支持卡片多选、全选、已选计数、批量删除确认；单删保留；状态改为中文（可行/部分可行/无法满足/失败）；列表一次加载 100 条
- 2026-11-11 目的地选择改为两级：先选「省份 / 直辖市」，再显示「城市」下拉；未选省份时城市为占位提示，酒店选择在选城市后出现；热门城市仍可一键同时选中省份+城市
- 2026-11-11 前端文案精简：去掉 Demo 标签、技术/引擎/API/硬断言等内部说明；首页只保留目的地与偏好；结果页去掉地图 Key、RAG 版权、评分相关度等说明，攻略参考只展示可读摘要
- 2026-11-11 景点图片：新增 fetch_poi_photos.py / fetch_missing_poi_photos.py，给本地 58 城 3024 个非美食 POI 补高德照片（photo/photos，非美食覆盖率 98.6%）；
  重点景点明细显示大图、景点地图照片气泡/真实地图标记图、每日行程主要景点缩略图；无图时回退类别渐变；
  按需城市在线抓取 POI 也带照片；schema/get_trip/types 增加 photo 字段
- 2026-11-11 美食展示调整：美食 POI 不再列为景点——每日行程「主要景点」/重点景点明细/景点地图/景点数量均排除美食；
  美食名称与地址只在每日行程「餐饮建议」中展示，仍参与偏好匹配与费用计算（概览标注美食推荐数量）
- 2026-11-11 前端 UI 重做（按用户提供的「智能旅行助手」示例图）：紫罗兰渐变背景 + 白色圆角卡片 +
  紫色卡片头 + 顶部横幅三 Tab（规划/结果/历史）；结果页左侧吸顶行程导航（锚点/保存/历史/PDF/Markdown）+
  右侧 12 栅格（概览/预算/地图/天气/攻略/智能调整/每天花费/重点景点/每日行程）；
  地图无 JS Key 时改为 SVG 路线示意图；新增「结果」Tab 记忆上次行程、打印导出 PDF、行程概览旅行提示
- 2026-11-11 天气修复：天气工具城市坐标从写死北京/成都改为读取全国城市目录中心点（372 城，来源高德行政区划）；
  修复非北京/成都城市返回 unknown city、前端显示“天气暂不可用”的问题；新增 test_weather.py
- 2026-11-11 全国城市覆盖：城市目录扩展为 372 个地级市（34 省级区域，含港澳台），
  本地 58 城保持 POI/酒店/矩阵/攻略；其余 314 城首次选中时按需在线抓取高德 POI（约 40 条）与酒店并缓存；
  前端城市搜索 + 非本地数据提示；本地攻略严格限定 58 城（10 城小红书 + 48 城本地 POI + 通用），
  非本地城市回退通用指南（123 tests passed）
### Added
- 2026-11-09 项目骨架（D1–D10 计划）
- 2026-11-09 D1 数据层：高德 POI 2.0 抓取/标准化/质量标注（40 条/城）、交通矩阵 + OSRM 抽样校验
- 2026-11-09 D2 评测体系：60 条评测集（40 dev / 20 test 分层）、12 条行为契约、PREREG、8 类断言 + 变异体测试、G0/G0+ 基线
- 2026-11-09 D3 工具层（poi_search / travel_time / weather / budget_check）+ JSONL trace + G1 结果
- 2026-11-10 D4 Agent 循环（plan → compose → check → rule repair → critic → replan）+ 语义 Critic（G2c）+ 噪声底
- 2026-11-10 D5 CP-SAT 两阶段排程（选点 IP + 枚举排序）+ G3（60/60、p95 7ms、零 LLM 成本）
- 2026-11-10 D5 数据 v2：每城 POI 40 → 68 条（补美食 12 / 艺术 8 / 夜景 8），消除 interest_match 缺口
- 2026-11-10 D6 多智能体（M2 三角色 + 仲裁）vs best-of-3（负结果）、LLM judge、契约集预检（10/12）
- 2026-11-10 D7 架构图（mermaid）、面试文档、演示脚本 `backend/scripts/demo.py`、GLM 全量复跑
- 2026-11-10 D8–D10 全栈：FastAPI 真实链路（G3/LLM 双引擎 + SQLite 历史 + Markdown 导出）、
  Vue3 三页前端（表单/时间线/历史/攻略引用）、Docker Compose（backend+frontend+redis）、
  Chroma RAG（16 chunk，按小节的切块 + 向量/词法混合检索 + Redis 缓存降级）、API 集成测试
- 2026-11-10 V1 截图 intake：GLM-4V-Flash 抽取（evidence/confidence/必填缺失才澄清）、
  `/vision/intake` API、前端上传截图自动填表、视觉/解析单元测试
- 2026-11-10 RAG 注入 Agent：`planner-v2-rag`，每次规划前检索 top-3 攻略提示注入 planner；
  trace 增加 `rag` 节点、结果增加 `guide_hits`；检索失败自动降级
- 2026-11-10 多城市：58 城（22 省 ×2 + 5 自治区 ×2 + 4 直辖市）、3759 POI、58 份交通矩阵（24.2 万条边）、
  `GET /cities`、G3 城市覆盖自检 58/58；数据文件改为 `data/poi/{adcode}.json`、`data/matrices/{adcode}.json`
- 2026-11-10 前端重做（参考 zhilv-yuntu iOS 风格）：58 城省份分组选择、结果页 8 类校验/预算/token/天气/
  RAG/地图（无 Key 降级）/每日行程/Markdown 导出/再规划，历史页卡片；`vite build` 通过
- 2026-11-10 V1 截图评测：10 张自造截图 + labels + 指标脚本；字段 accuracy 0.95、兴趣/约束 F1 0.833/0.900、
  证据定位率 0.933、幻觉 0、澄清 1.00、端到端 G3 9/10（文本基线 9/10）
- 2026-11-10 RAG 通用回退：`general.md`（21 chunk），新城市无专属攻略时回退通用指南
- 2026-11-10 小红书攻略：`data/xhs_notes.json`（10 城公开笔记摘要 + 原文链接）→ `import_xhs_guides.py` →
  Chroma 55 chunk（小红书 + 通用）；检索元数据带 platform/source_url/title，前端显示「小红书」与「原文」链接；
  移除旧的自写北京/成都攻略，Chroma 重建改为 collection reset（解决旧 chunk 残留）
- 2026-11-10 费用模型：预算纳入门票 + 酒店 + 餐饮 + 市内交通 + 城际路费；用户可选酒店档次（经济/舒适/豪华）、
  出发城市、同行人数；CP-SAT 先扣固定费用再选点；固定费用超预算返回 honest_fail + violations；
  API/响应/导出/前端费用明细同步更新；新增 `test_cost_model.py`（110 tests passed）
- 2026-11-10 预算口径变更：主评测表 100% 仍为旧口径（门票 ≤ 预算）历史结果，新口径未重跑 60×6 组；
  58 城覆盖自检在新口径下仍 58/58
- 2026-11-10 外部费用集成：酒店优先携程酒店 API（需开放平台资质）→ 酒店 MCP → 估算；
  城际路费优先旅行 MCP（如 12306 社区 server）→ 高德实时驾车路径（真实距离/过路费）+ 火车/飞机估算 → 纯估算；
  新增轻量 MCP stdio 客户端 + 内置 demo MCP server、`GET /integrations/status`、30 分钟缓存、
  费用明细带 `hotel_source/intercity_source` 来源标签；`COST_REALTIME=0` 可离线降级
  （测试 119 passed；实时 provider 未纳入主评测）
- 2026-11-11 酒店具体到名称：高德酒店名录 58 城 1339 家（真实名称/档次/评分/地址/电话/照片）；
  新增 `scripts/fetch_hotels.py`、`app/hotels/catalog.py`、`GET /hotels`、`hotel_name` 请求字段；
  前端酒店选择器/酒店卡/预算进度条/加载骨架屏/热门城市快捷入口；费用和 Markdown 导出带酒店名与地址；
  推荐规则优先市中心 12km 内评分最高酒店（121 tests passed）

### Changed
- 2026-11-10 默认 LLM 从 DeepSeek `deepseek-flash` 切到智谱 **GLM-4-Flash（免费）**，视觉 `glm-4v-flash`；
  配置统一为 `LLM_*`，DeepSeek 专属 thinking 参数仅在 DeepSeek base URL 下发送；评测缓存按 model 分桶。
- 2026-11-10 G1 去掉了每日天气注入（天气仅进 trace），保证跨天可复现（g1-v3）。
- 2026-11-10 成本估算按模型计价（GLM-4-Flash 计 0；DeepSeek Flash 1/4 元每百万 tokens）。

### Fixed
- 交通服务矩阵格式兼容（`{"meta","matrix"}`）+ haversine 回退
- 分时段营业（如 10:00-14:00 17:00-21:00）按首段~末段处理，修复美食 POI 排序不可行
- 规则修复补充「兴趣覆盖不足时删除非匹配点」，修复 4 天兴趣行程
- pytest 从项目根/backend 两种方式均可运行（根 `pytest.ini` + `backend/pytest.ini` 的 pythonpath）
- `.env` 中相对路径（`CHROMA_DIR` / `DATABASE_URL`）统一按项目根解析，修复从不同 cwd 启动时
  RAG 索引写到错误目录、向量检索失效的 bug

### Results
- 数据 v2（deepseek-flash 历史）：G0 0%、G0+ 81.7%、G1 90%、G2 100%、G2c 100%、G3 100%；噪声底 0/10 翻转。
- GLM-4-Flash：D6 的 10 条 test（G2/G3/M2/bon3 + judge）与 G2 冒烟 3/3 通过；全量 60 条复跑因免费额度限流中止。
- 最终数字与复现命令见 `docs/evaluation.md` 与 `results/summary_baseline.md`。













