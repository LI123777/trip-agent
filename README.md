# trip-agent（智旅云图式行程规划 Agent）

> 一句话：LLM 负责偏好与文案，CP-SAT 负责可行性；60 条评测 + 六组对照 + 多智能体/多模态实验臂 +
> 58 城多城市覆盖 + V1 截图评测。

## 状态
- 2026-11-09：骨架 + D1 数据层 + D2 评测体系（G0/G0+ 基线）+ D3 工具层/trace（G1）完成。
- 2026-11-10：D4 Agent 循环（G2/G2c）；D5 CP-SAT 优化器（G3）+ 数据 v2（补美食/艺术/夜景 POI）完成；
  **G2 / G2c / G3 均 60/60（100%）通过 8 类硬断言**。
- 2026-11-10：LLM 默认从 DeepSeek 切到**智谱 GLM `glm-4-flash`（免费）**，视觉用 `glm-4v-flash`；历史评测结果仍为 deepseek-flash 下产出。
- 2026-11-10：D6 多智能体（M2 vs best-of-3）+ LLM judge + 契约集评测完成；结论 **M2 无显著额外收益**（负结果），见 `docs/multi_agent.md`。
- 2026-11-10：D7 收尾：架构图（mermaid）、面试文档、演示脚本；GLM 全量复跑因免费额度限流中止，
  保留 DeepSeek 历史主表 + D6 的 GLM 实测（10 条）+ G2 冒烟 3/3。
- 2026-11-10：D8–D10 全栈补齐：FastAPI 串起真实链路（G3/LLM 双引擎）、SQLite 历史、Markdown 导出、
  Redis 降级缓存、Chroma RAG（391 chunk，向量+词法混合）、Vue3 三页前端、Docker Compose 配置、API 集成测试。
- 2026-11-10：**V1 截图 intake**（GLM-4V-Flash 抽取 + evidence/confidence + 澄清）与 **RAG 注入 Agent planner**
  （planner-v2-rag，每次检索 top-3 攻略提示）完成。
- 2026-11-10：**多城市扩展**：58 城（31 个省级区域，省份/自治区各 2 城）、3759 个 POI、58 份交通矩阵
  （24.2 万条有向边）；G3 城市覆盖自检 **58/58 通过**。前端按 iOS 风格重做并打磨（首页/结果/历史）。
- 2026-11-10：**V1 截图评测**（10 张自造截图）：字段 macro accuracy 0.95、兴趣 F1 0.833、约束 F1 0.90、
  证据定位率 0.933、幻觉率 0、澄清判定 1.00、端到端 G3 9/10（与文本基线持平）。
- 2026-11-10：**攻略改为小红书来源**：10 个热门城市的公开笔记摘要 + 原文链接（`data/xhs_notes.json`），
  RAG 语料 55 chunk（小红书 + 通用），结果页显示「小红书」来源与「原文」链接。
- 2026-11-10：**费用模型**：预算纳入门票 + 酒店 + 餐饮 + 市内交通 + 城际路费；酒店档次（经济型/舒适型/豪华型）、
  出发城市、同行人数由用户选择；预算不足时诚实拒绝并说明固定费用。
- 2026-11-10：**外部费用集成**：酒店优先携程酒店 API（需合作资质）→ 酒店 MCP → 估算；城际路费优先旅行 MCP
  （如 12306）→ 高德实时驾车路径（真实距离/过路费）+ 火车/飞机估算 → 纯估算；费用明细带来源标签，
  查询失败自动降级，`GET /integrations/status` 可查配置。
- 2026-11-11：**景点图片**：58 城 3024 个非美食 POI 补高德照片（非美食覆盖率 98.6%），重点景点/地图/每日行程均展示图片。
- 2026-11-11：**酒店具体到名称**：抓取 58 城 **1339 家高德酒店名录**（经济/舒适/豪华，评分/地址/照片），
  前端可自动推荐或指定具体酒店；行程/费用/导出都显示酒店名；结果页增加酒店卡与预算进度条。
- 2026-11-11：**全国城市覆盖**：城市目录扩展为 **372 个地级市**（31 省级区域 + 港澳台）；
  原有 58 城为“本地就绪”（POI/酒店/交通矩阵/攻略），其余城市首次选中时按需在线拉取高德 POI/酒店并缓存；
  本地攻略仍只覆盖原 58 城（10 城小红书摘要 + 48 城本地 POI 攻略 + 通用指南），其余城市回退通用。
- 2026-11-11：**天气修复**：天气工具原先只写死北京/成都坐标，其他城市返回 `unknown city` 导致前端"天气暂不可用"；现改为从全国城市目录（高德行政区划中心点）解析 372 城坐标，已实测北京/西安/杭州/洛阳/开封/香港/台湾/拉萨均返回 7 日预报。
- 2026-11-12：**Agent 强化**：新增 `engine=agent` 原生 function calling Agent（自主调用搜索/天气/攻略/酒店工具，`submit_itinerary` 走 8 类硬校验）；结果页新增 Agent 过程时间线；新增 `POST /trip/{id}/revise` 基于当前行程真实修改（含补天/去重护栏）。详见 `docs/agent.md`。
- 2026-11-12：**产品化打磨**：目的地改为省份→城市两级选择；历史记录支持多选/全选批量删除；景点补高德图片（非美食覆盖率 98.6%）；前端去除技术说明文案。
- 2026-11-14：**Docker + 一键启动**：补全 backend/frontend 镜像、nginx 反代、Compose 健康检查与数据卷；新增 `start.bat`/`stop.bat`（自动 Docker/本地模式、健康检查、日志、PID 管理），本地模式实测通过。
- 2026-11-16：**Docker Desktop 实测**：WSL2 就绪后 `docker compose up --build -d` 构建成功，backend/frontend/redis 全部 healthy；前端 8080、API 8000、容器内生成行程验证通过。Docker Hub 需镜像加速器，已在 `docs/docker.md` 记录。
- 计划文档：工作区根目录 智旅云图-整合版7天计划.md、智旅云图-全栈工程化扩展（前端·Docker·Redis·Chroma·SQLite）.md

## 环境（conda）

本项目使用 conda 环境 `trip-agent`（Python 3.12），不使用项目内 venv。

```text
# 一次性创建 / 校验（幂等）
powershell -ExecutionPolicy Bypass -File .\scripts\setup_conda_env.ps1

# 之后每次使用
conda activate trip-agent
cd D:\agent_program\trip-agent
python -m pytest backend\tests -q
```

- 依赖：`backend/requirements.txt`；锁定版本：`backend/requirements.lock.txt`
- 完整复现：`conda env create -f environment.yml`
- 强制重建：`powershell -ExecutionPolicy Bypass -File .\scripts\setup_conda_env.ps1 -ForceRecreate`
- IDE 解释器：`C:\Users\92896\.conda\envs\trip-agent\python.exe`
- LLM：`.env` 里 `LLM_API_KEY / LLM_BASE_URL / LLM_MODEL`（默认智谱 GLM，OpenAI 兼容）；`VISION_MODEL` 可选。

## 一键启动（推荐）

Windows 下双击 `start.bat`（或 PowerShell 执行 `.\start.ps1`）：

- Docker Desktop 已启动时自动使用 Docker 模式（前端 8080 / API 8000）；
- Docker 不可用时自动退回本地模式（conda + Vite，前端 5173 / API 8000）；
- 自动创建 `.env`、构建依赖、等待健康检查并打开浏览器；
- 停止：双击 `stop.bat`（或 `.\stop.ps1`）。

```powershell
.\start.bat                    # 自动选择
.\start.bat -Mode docker       # 强制 Docker
.\start.bat -Mode local        # 强制本地
.\start.bat -NoBrowser         # 不打开浏览器
.\stop.bat                     # 停止
```

未安装 Docker Desktop 时，双击项目根目录的 `install-docker.bat`（会请求 UAC），安装完成后运行 `.\start.bat -Mode docker`。详见 `docs/docker.md`。

## 快速开始（数据/评测）

```powershell
conda activate trip-agent
cd D:\agent_program\trip-agent

# 1) 外部服务自检（LLM/视觉/高德/和风天气/Embedding）
python scripts\check_services.py

# 2) 城市目录（全国 372 城；本地 58 城标记 local=true）
python backend\scripts\build_city_catalog.py

# 3) 本地数据（已跑过；重跑会覆盖本地 58 城 POI / 酒店 / 交通矩阵；约 8–12 分钟）
python backend\scripts\build_all_cities.py
# 或只重建单城：python backend\scripts\fetch_pois.py --cities 青岛

# 4) 攻略索引（58 城本地攻略 + 通用指南，Chroma）
python backend\scripts\import_xhs_guides.py       # 小红书摘要（10 城）
python backend\scripts\build_local_guides.py      # 其余 48 城本地 POI 攻略
python backend\scripts\ingest_guides.py

# 5) 评测集 + 六组对照（G0/G0+/G1/G2/G2c/G3）
python backend\scripts\make_eval_set.py
cd backend
python -m app.eval.runner --configs g0 g0plus g1 g2 g2c g3 --split all --concurrency 6 --requests data/requests/eval_set.jsonl

# 6) 噪声底（10 条 dev × 3 次重跑）
python scripts
oise_floor.py

# 7) D6 实验：多智能体 vs best-of-3、LLM judge、契约集
python scripts\run_d6.py

# 8) V1 截图评测（10 张自造截图，GLM-4V-Flash）
python scripts\make_vision_eval.py
python scripts\run_vision_eval.py

# 9) 演示一条请求（G3 零 LLM 成本，或 --config g2 走 Agent 循环）
python backend\scripts\demo.py --config g3
```

## 全栈运行（API / 前端 / Docker / RAG）

### 后端 API

```powershell
conda activate trip-agent
cd D:\agent_program\trip-agent
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
# Swagger: http://127.0.0.1:8000/docs
```

核心端点：`POST /trip/generate?engine=g3|g2|g2c`、`GET /trip/{id}`、`GET /trips`、`GET /trip/{id}/export.md`、
`GET /cities`（全国 372 城目录/本地标记/POI 酒店数）、`GET /hotels`（城市酒店名录：真实名称/评分/估算价）、
`GET /guides/search`（RAG）、`GET /weather`、`GET /integrations/status`（费用数据源）、
`GET /eval/summary`。详见 `docs/api.md`。

请求字段（`POST /trip/generate`）示例：

```json
{
  "city": "北京", "days": 3, "budget_cny": 6000,
  "origin_city": "上海", "travelers": 2, "hotel_level": "舒适型",
  "hotel_name": "北京塔河宾馆",
  "interests": ["历史", "美食"],
  "constraints": [{"text": "不早起", "kind": "soft"}]
}
```

- `hotel_level`：经济型 / 舒适型 / 豪华型（影响酒店、餐饮、市内交通估算）；
- `hotel_name`：可选，指定具体酒店（来自 `GET /hotels` 名录）；不传则自动推荐市中心评分最高酒店；
- `origin_city`：用于估算城际往返路费；不填则不计路费；
- `travelers`：人数（餐饮/路费按人计，酒店按 2 人/间）。

- `engine=g3`（默认）：CP-SAT 确定性求解，毫秒级、零 LLM 成本；
- `engine=g2/g2c`：手写状态机 Agent 循环（GLM 免费 / DeepSeek 计费），需要 `.env` 的 `LLM_*`；
- `engine=agent`：**原生 function calling Agent**——模型自主调用搜索/天气/攻略/酒店工具，`submit_itinerary` 通过 8 类硬校验后结束；
  结果页展示 Agent 过程，可用 `POST /trip/{id}/revise` 做真实修订（含补天/去重护栏）。详见 `docs/agent.md`。

### RAG（攻略检索）

```powershell
python backend/scripts/import_xhs_guides.py   # 10 城小红书摘要 + 原文链接 -> guides/xhs_*.md
python backend/scripts/build_local_guides.py  # 其余 48 城本地 POI 攻略
python backend/scripts/ingest_guides.py       # 391 个 chunk（58 城本地 + 通用）-> Chroma（bge-m3 embedding）
```

混合检索：向量（0.6）+ 词法（0.4）+ 城市过滤 + 去重；无 embedding/Chroma 时自动降级词法；
无城市专属攻略的新城市自动回退到「通用指南」。**已注入 Agent**：G2/G2c 每次规划前检索 top-3 攻略提示注入 planner
（`planner-v2-rag`），trace 里有 `rag` 节点、结果里有 `guide_hits`。

- 语料来源：`data/xhs_notes.json` 中的小红书公开笔记摘要（非原文复制，附原文链接；版权归原作者）；
- 检索结果元数据带 `platform / source_url / title`，前端结果页显示「小红书」标签与「原文」链接；
- 详见 `docs/rag.md`。

### V1 截图 intake（多模态）

```powershell
curl.exe -X POST http://127.0.0.1:8000/vision/intake -F "file=@C:\path\screenshot.png"
```

- GLM-4V-Flash 读取截图 → 输出带 `evidence`/`confidence` 的 JSON → 必填字段（city/days/budget）缺失或低置信度时返回
  `need_clarification=true`，不猜；dates/group 等可选字段缺失不打扰。
- 前端 Home 页支持上传截图自动填表；抽取结果仍走同一套硬断言，不直接信任 VLM。详见 `docs/multimodal.md`。
- 评测（10 张自造截图）：字段 macro accuracy 0.95 / 兴趣 F1 0.833 / 约束 F1 0.90 / 证据定位率 0.933 /
  幻觉率 0 / 澄清判定 1.00 / 端到端 G3 9/10（与文本基线 9/10 持平）。

### 前端（Vue3）

```powershell
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173 ，/api 代理到 8000
npm run build    # 产出 dist（生产由 nginx 提供）
npm run typecheck
```

三页（紫罗兰渐变 + 白色卡片 + 紫色卡片头 + 顶部 Tab）：
- **Home**：**省份 → 城市两级选择**（先选省份，再出现城市；全国 372 城，本地 58 城标记，非本地城市首次生成会在线拉取数据）/
  日期 / 预算 / 同行人 / **出发城市、同行人数、酒店档次** /
  **具体酒店选择（自动推荐或指定名称，显示评分/距离/价格）** / 兴趣与约束 chips / 截图自动填表 / 快速·精细规划；
- **Result**：左侧行程导航 + 右侧卡片网格；行程概览、8 类硬断言校验、**预算明细（门票/酒店/餐饮/交通 + 预估总费用）**、**景点图片（高德 POI 照片，重点景点/地图/每日行程展示）**、
  **酒店卡片（名称/星级/地址/电话/照片/同档备选）**、天气、RAG 攻略引用（小红书来源 + 原文链接）、
  地图（无高德 JS Key 时降级点位列表）、每日行程、Markdown 导出、再规划一版；
- **History**：历史列表 / 查看详情 / 单条删除 / **多选+全选批量删除**。

`npm run build` 已验证可产出 `dist/`（Vite 6 + Vue 3 + vue-tsc）；`vite preview` 通过 `/api` 代理到 8000 可全链路联调。
页面截图见 `backend/results/ui_home.png`、`ui_result.png`、`ui_result_agent.png`、`ui_history.png`，设计说明见 `docs/frontend.md`。

### Docker Compose

```powershell
copy .env.example .env
docker compose up --build -d     # backend:8000 + frontend:8080 + redis:6379
docker compose ps
docker compose logs -f backend
docker compose down
```

- backend 镜像：`backend/Dockerfile`（python:3.12-slim + requirements + 基础 data），`/health` 健康检查；
- frontend 镜像：Node 22 构建 → nginx 托管，`/api/` 反代 backend，Agent 长请求超时 300s；
- backend 只暴露 8000，frontend 8080；Redis 不可用时后端自动降级；
- 数据卷：`./backend/data:/app/data`、`./backend/results:/app/results`；
- 一键启动脚本会自动选择 Docker/本地模式；未安装 Docker Desktop 时，双击项目根目录的 `install-docker.bat`（会请求 UAC），安装完成后运行 `.\start.bat -Mode docker`。详见 `docs/docker.md`。

## 结果（数据 v2，n=60）

| 组 | strict 成功率 | Wilson 95% CI | dev / test | p50 / p95 | 单次成本 |
|---|---|---|---|---|---|
| G0（无 POI 列表） | 0.0%（0/60） | [0.000, 0.060] | 0/40 / 0/20 | 2.2s / 2.9s | ¥0.0016 |
| G0+（注入候选 POI） | 81.7%（49/60） | [0.701, 0.894] | — | 2.2s / 2.9s | ¥0.0034 |
| G1（工具层 + trace） | 90.0%（54/60） | [0.799, 0.953] | — | 2.1s / 3.0s | ¥0.0083 |
| **G2（Agent 循环）** | **100%（60/60）** | **[0.940, 1.000]** | — | 2.1s / 2.9s | ¥0.0034 |
| G2c（G2 + 语义 Critic） | 100%（60/60） | [0.940, 1.000] | — | 14.4s / 18.3s | ¥0.0135 |
| **G3（CP-SAT 构造）** | **100%（60/60）** | **[0.940, 1.000]** | — | **6ms / 7ms** | **¥0** |

> 以上为 **deepseek-flash**（thinking=disabled，temp=0.1）历史结果；数据 v1（每城 40 条）时 G2/G3 都是 70%，
> 说明剩余失败来自“美食/艺术/夜景”POI 缺口而非循环/求解能力。
> strict = 8 类硬断言全部通过（schema/city/poi/天数/去重/预算/兴趣/时间可行）。
> 结构化断言全过 ≠ 真实体验好：偏好质量、软约束、真实门票/交通仍需人工与 judge 评测（见 docs/evaluation.md）。
> 噪声底：10 条 dev × 3 次重跑（GLM 复测），状态翻转 **0/10 = 0.0%**。
> 交通矩阵：本轮 5 对 OSRM 抽样 MAE **7.6 分钟**（v2 历史值 19.2；坐标 GCJ-02/WGS-84 有偏移，仅作量级参考）。
>
> **数据说明**：上表为数据 v2 下 **deepseek-flash** 历史结果（评测集 60 条，北京/成都）。本轮扩城把北京/成都
> 也重新抓取为数据 v3（58 城、3759 POI），主评测集与结构断言口径未变，但 POI 集合略有刷新；历史数字用于对照，
> 不宣称 v3 下同样精确到百分比。
>
> **预算口径变更（2026-11-10）**：`budget_ok` 从「门票 ≤ 预算」升级为「门票+酒店+餐饮+市内交通+城际路费 ≤ 预算」。
> 因此上表 100% 是**旧口径**历史结果；新口径下需重新跑主评测（本轮未重跑 60×6 组，避免把历史结果与新规则混用）。

## 费用模型（路费 + 酒店 + 餐饮）

用户可选：**酒店档次**（经济型/舒适型/豪华型）、**出发城市**、**同行人数**；预算硬断言用总费用。

| 项目 | 估算规则 |
|---|---|
| 门票 | 行程所选 POI 的 `ticket_cny`（来自 POI 库，不用 LLM 自填） |
| 酒店 | 具体酒店来自 58 城高德名录（真实名称/评分/地址/照片）；房价按档次基准价 × 城市系数估算，携程 API/MCP 可替换为实时价 |
| 餐饮 | 天数 × 人数 × 档次日餐标（经济 80 / 舒适 120 / 豪华 200 元） |
| 市内交通 | 天数 × 人数 × 档次日交通费（经济 25 / 舒适 40 / 豪华 70 元） |
| 城际路费 | 出发地→目的地直线距离分档：≤700km 高铁（¥0.45/km，最低 60）、700–1600km 高铁/飞机（¥0.5/km，最低 250）、>1600km 飞机（¥0.55/km，最低 450）；**往返 × 人数** |

- 示例：北京 3 天 / 2 人 / 上海出发 / 舒适型 → 门票 260 + 酒店 1170 + 餐饮 720 + 市内交通 240 + 路费 2136 = **¥4526**；
  经济型同行程 ≈ ¥3598，豪华型 ≈ ¥6356。
- 预算不足（固定费用已超预算）时 G3 返回 **honest_fail**，并在 `violations` 里说明固定费用，不硬凑行程。
- CP-SAT 选点时只把「门票」作为变量，先扣除酒店/餐饮/交通固定费用，再在剩余预算内选点。
- 纪律：以上是**可解释估算**，不是实时酒店/机票报价；真实价格需接机酒 API，当前实现不做实时查询。

## 全国城市覆盖（372 城）

- 城市目录：`backend/data/cities.json`，**372 个地级市**（34 个省级区域，含港澳台；直辖市按单城计）；
  来源高德行政区划 API，脚本 `scripts/build_city_catalog.py`。
- **本地就绪 58 城**（`cities_local.json`）：有本地 POI、酒店、交通矩阵、攻略，生成毫秒级；
- **其余 314 城**：首次选中时按需在线抓取高德 POI（6 次请求）与酒店（3 次请求）并缓存到磁盘；
  首次约 5–15 秒，之后与本地城一致（交通矩阵回退 haversine 估算）；
- 城市列表 API `GET /cities` 返回 `local_data / poi_count / hotel_count`；前端支持城市搜索与“非本地”提示；
- 覆盖自检 `city_coverage.py` 仍只对本地 58 城做 G3 硬断言：**58/58 通过**（每城 3 天/2500 元/舒适型）。
- 本地攻略范围：**只有原 58 城**（10 城小红书摘要 + 48 城本地 POI 自动攻略 + 通用指南）；
  其余 314 城没有专属本地攻略，RAG 自动回退通用指南（符合“本地攻略只含之前的 58 个城市”）。

## V1 截图评测（10 张自造截图，GLM-4V-Flash）

| 指标 | 结果 | 说明 |
|---|---|---|
| 字段 macro accuracy | **0.95** | city/days/budget/dates 平均 |
| 兴趣 F1 | **0.833** | 规范化（英文/长句→词表）后比对 |
| 约束 F1 | **0.900** | 同上 |
| 证据定位率 | **0.933** | evidence 能在截图文本中找到依据 |
| 幻觉率 | **0.000** | 图中没有的字段（预算/城市）没有被编造 |
| 澄清判定正确率 | **1.000** | V09 缺预算、V10 缺城市均正确触发澄清 |
| 端到端 G3 通过 | **9/10** | 与文本基线 9/10 持平（V10 缺城市按设计不可生成） |

- 数据集：`backend/data/vision_eval/`（10 张聊天截图 + labels.jsonl），脚本 `scripts/make_vision_eval.py`；
  评测脚本 `scripts/run_vision_eval.py`，明细 `backend/results/vision_eval.md` / `.jsonl`。
- 结论：V1 的价值是**输入便利性**，不改变主指标；截图抽取后仍走同一套 8 类硬断言，不直接信任 VLM。

- 免费/无凭证降级：未配置携程或 MCP 时，用高德实时驾车路径（真实距离/过路费）+ 本地估算；配置后自动切换。
- 详见 `docs/integrations.md`，状态接口 `GET /integrations/status`。

## 模型切换（2026-11-10）

- 默认：智谱 GLM `glm-4-flash`（**免费**），base URL `https://open.bigmodel.cn/api/paas/v4`；视觉 `glm-4v-flash`。
- 切回 DeepSeek：把 `.env` 的 `LLM_BASE_URL` 改为 `https://api.deepseek.com`、`LLM_MODEL=deepseek-flash`、填 `LLM_API_KEY`。
- 评测缓存 key 含 model 名：换模型后旧缓存的复现记录仍保留在 `data/fixtures/`，但新模型会重新调用（GLM-4-Flash 免费）。

## D6 实验（GLM-4-Flash，10 条 test）

| 配置 | hard 通过 | judge 均分 | 平均延迟 | 平均 tokens（入/出） |
|---|---|---|---|---|
| G2 | 10/10 | 3.60 | 18.4s | 1661 / 300 |
| G3（CP-SAT） | 10/10 | 3.40 | ~0s | 0 / 0 |
| M2（3 角色 + 仲裁） | 10/10 | 3.70 | 23.9s | 5076 / 866 |
| best-of-3（对照） | 10/10 | 3.70 | 28.0s | 4984 / 1006 |

- **M2 与 best-of-3 打平**（judge 3.70 vs 3.70；配对比较 10 条 9 平，换序一致率 1/10 —— judge 位置偏置）。
- 契约集 10/12（2 条失败是契约标签有误，不是模型失败）；conflict 4/4、missing 2/2、out_of_scope 2/2。
- 结论：多智能体在这个任务上**没有可测收益**，保留为负结果；硬约束已由 G2/G3 解决，多花 2–3 倍 token 不划算。

## 架构
- 编排：`backend/app/orchestrator/`（planner / replanner / critic / semantic_critic / loop / **tool_agent**），状态机见 `docs/agent-loop.md`，工具调用 Agent 见 `docs/agent.md`
- 求解器：`backend/app/optimizer/cpsat_scheduler.py`（两阶段：选点 IP + 枚举排序）
- 分层：API → services → orchestrator/tools → checks/eval → data；详见 `docs/architecture.md`

## 已知局限
- 交通矩阵为 haversine × 道路系数估算（OSRM 抽样 MAE 7.6 分钟，5 对；坐标偏移只作量级参考），不是真实路径规划
- `duration_min` / `ticket_cny` 为启发式假设（`assumed_fields` 已标注）
- 主评测仍为 60 条、北京/成都两城；本地 58 城只做了 G3 覆盖自检（每城 1 条），未做全城市质量评测
- 全国其余 314 城依赖按需在线抓取：首次生成需要联网 + 高德配额，POI 只取 40 条/城，数据深度弱于本地 58 城
- 本地攻略只有 58 城（10 小红书 + 48 本地 POI + 通用）；其余城市仅通用指南
- 语义 Critic（G2c）成本高（p95 18s）、软约束判定不稳定，当前性价比低
- 多智能体（M2）无显著收益；pairwise judge 位置偏置严重（换序一致率 1/10），当前不可用
- 契约集自动生成，infeasible 类有 2 条标签错误（"预算 300/100 元"其实可行），需人工复核
- Docker Desktop + WSL2 已实测：`docker compose up --build -d`、三容器 healthy、前端 8080 / API 8000、容器内生成行程均通过；本机 Docker Hub 需配置镜像加速器（见 `docs/docker.md`）
- 费用为**估算**：酒店名称来自高德真实 POI，但房价仍是按档次估算；路费为高德实时路径+火车/飞机估算，不是实时报价
- **携程没有公开免费酒店 API**：需开放平台/合作资质；适配器已实现（URL+Key 或 MCP），无凭证时用高德酒店名录 + 估算价
- 实时 provider 未纳入 60 条主评测，只做功能/降级测试；社区 12306 MCP 可能受风控限制
- 小红书攻略为**公开笔记摘要整理**（非正文抓取；登录/版权/反爬限制），链接可能失效；当前覆盖 10 个热门城市，其余城市回退通用指南
- 预算硬断言新口径（门票+酒店+餐饮+交通）尚未重跑 60×6 组主评测；上表 100% 仍为旧口径（门票 ≤ 预算）
- 主评测仍为 60 条、北京/成都两城；本地 58 城只做了 G3 覆盖自检（每城 1 条），未做全城市质量评测
- 全国其余 314 城依赖按需在线抓取：首次生成需要联网 + 高德配额，POI 只取 40 条/城，数据深度弱于本地 58 城
- 本地攻略只有 58 城（10 小红书 + 48 本地 POI + 通用）；其余城市仅通用指南
- 语义 Critic（G2c）成本高（p95 18s）、软约束判定不稳定，当前性价比低
- 多智能体（M2）无显著收益；pairwise judge 位置偏置严重（换序一致率 1/10），当前不可用
- 契约集自动生成，infeasible 类有 2 条标签错误（"预算 300/100 元"其实可行），需人工复核
- V1 截图评测为 **10 张自造截图**，非真实用户截图；中文/手写/复杂表格仍需更多数据验证
- RAG 注入尚未做 A/B 评测；攻略只覆盖 10 城小红书摘要 + 通用指南
- 前端 / Docker / Redis / RAG 是薄产品层，核心证据在能力层与评测

## 文档
- `docs/architecture.md`：分层图 + 生成链路 + 数据流 + 状态机（mermaid）
- `docs/evaluation.md`：评测集/断言/六组结果/D6 judge 与契约
- `docs/agent-loop.md`：Agent 循环、规则修复、终止条件、trace
- `docs/agent.md`：原生 function calling Agent（工具、提交校验、修订护栏、trace）
- `docs/multi_agent.md`：M2 vs best-of-3（负结果）、judge 位置偏置
- `docs/decisions.md`：ADR（为什么求解器管可行性、为什么不用多智能体等）
- `docs/interview.md`：12 + 10 问面试问答 + 2 分钟项目介绍
- `docs/api.md`：REST API 端点与示例
- `docs/rag.md`：小红书攻略语料/切块/建索引/混合检索/注入 Agent/通用回退
- `docs/multimodal.md`：V1 截图 intake + 10 张评测集与指标
- `docs/frontend.md`：前端页面结构、交互与截图（参考 zhilv-yuntu 风格）
- `docs/docker.md`：Docker Compose、镜像、数据卷与一键启动/停止
- `docs/integrations.md`：携程酒店 API / MCP 路费接入、优先级、降级与状态查询
- `docs/evaluation.md`：评测集/断言/六组结果/D6/城市覆盖/截图评测/费用口径
- `docs/` 其余：`docs/api.md`、`docs/architecture.md`、`docs/decisions.md`

## 目录
- backend/  FastAPI + 编排 + 评测 + 数据（58 城：`data/poi/`、`data/matrices/`、`data/cities.json`；
  小红书攻略源 `data/xhs_notes.json`）
- frontend/ Vue3 三页（Home/Result/History，iOS 风格卡片 + 58 城选择 + 费用明细 + 地图/天气/RAG/校验）
- docs/     架构、评测、Agent 循环、RAG、多智能体、多模态、前端、决策与面试


















