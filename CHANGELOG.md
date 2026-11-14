# Changelog

## [Unreleased]

- 2026-11-14 Docker + 一键启动：补全 backend/frontend Dockerfile（healthcheck、nginx `/api/` 反代 + Agent 300s 超时、静态缓存）、docker-compose（Redis/backend/frontend、健康检查、数据卷、依赖顺序）；新增 start.bat/stop.bat 与 start.ps1/stop.ps1（自动 Docker/本地模式、健康检查、日志、PID 管理、后台启动器 scripts/launch_detached.py）；本地模式实测 start/stop 通过，Docker 配置通过 YAML/结构校验（本机未安装 Docker，镜像构建未实测）；README/docs/docker.md/Makefile 更新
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













