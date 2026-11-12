# REST API

Base URL：`http://127.0.0.1:8000`（开发）；Docker Compose 下前端通过 nginx `/api/` 反代。
交互式文档：启动后端后访问 `/docs`（Swagger UI）。

## 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（模型名、Redis 可用性） |
| POST | `/trip/generate?engine=g3\|g2\|g2c\|agent` | 生成行程；`g3` 默认（CP-SAT，毫秒级、免费），`g2`/`g2c` 走状态机 Agent，`agent` 走原生 function calling Agent（较慢、按模型计费） |
| GET | `/trip/{trip_id}` | 行程详情（request/itinerary/violations/token_usage/duration_ms/agent_trace） |
| POST | `/trip/{trip_id}/revise` | Agent 修订当前行程，body `{"instruction":"第1天轻松点","scope":"第1天"}`，返回新 trip |
| GET | `/trips?page=1&size=20` | 历史列表（SQLite） |
| DELETE | `/trip/{trip_id}` | 删除单条历史 |
| POST | `/trips/batch-delete` | 批量删除历史，body `{"ids":[1,2,3]}`，返回 `{"deleted":2,"not_found":[]}` |
| GET | `/trip/{trip_id}/export.md` | 导出 Markdown |
| GET | `/weather?city=北京` | 和风天气 7 日预报（Redis 缓存，不可用自动降级） |
| GET | `/guides/search?q=故宫预约&city=北京` | RAG 攻略检索（Chroma 向量 + 词法混合） |
| GET | `/eval/summary` | 返回 `results/summary_baseline.md` + manifest |
| GET | `/eval/runs` | 评测 run 记录（DB） |
| GET | `/cities` | **全国 372 城**目录：省份分组、adcode、`local_data`（本地 58 城）、POI/酒店数；非本地城市按需抓取 |
| GET | `/hotels?city=北京&level=舒适型&nights=2&travelers=2` | 城市酒店名录：真实名称/档次/评分/地址/电话/照片/估算价，支持 `hotel_name` 回显（非本地城市自动在线抓取） |
| GET | `/guides/search` | 小红书攻略摘要 + 通用指南混合检索（带 platform/source_url 溯源） |
| GET | `/integrations/status` | 费用数据源状态：携程/MCP 是否配置、降级策略、缓存 TTL |
| POST | `/vision/intake` | 截图 intake：GLM-4V-Flash → 结构化 request（含 evidence/confidence/澄清） |

## 示例

```powershell
# 生成（G3：确定性、零 LLM 成本）
$body = '{"city":"北京","days":2,"budget_cny":2000,"interests":["历史","美食"],"constraints":[{"text":"不早起","kind":"soft"}]}'
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/trip/generate?engine=g3' -Method Post `
  -ContentType 'application/json; charset=utf-8' `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

响应（节选）：

```json
{
  "request": {"city": "北京", "days": 2, "budget_cny": 2000, "interests": ["历史", "美食"], "constraints": []},
  "itinerary": {"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "...", "name": "故宫博物院", "start": "09:00", "end": "11:00"}]}], "total_cost_cny": 50},
  "status": "success",
  "violations": [],
  "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
  "cost_cny": 0,
  "duration_ms": 16,
  "trip_id": 1
}
```

`engine=g2`/`g2c`/`agent` 需要 `.env` 里配置 `LLM_*`（GLM 免费或 DeepSeek）；`agent` 走原生 tool calling 并返回 `agent_trace`。

- `hotel_level`：`经济型/舒适型/豪华型`（默认舒适型），影响酒店/餐饮/市内交通估算；
- `hotel_name`：可选，指定具体酒店（来自 `/hotels` 名录）；不传则自动推荐市中心评分最高酒店；
- `origin_city`：出发城市（可选），用于估算城际往返路费；不填则不计路费；
- `travelers`：同行人数（默认 1；餐饮/路费按人计，酒店按 2 人/间）；
- 响应 `itinerary.budget_breakdown` 返回费用明细：

```json
{
  "tickets": 260, "hotel": 1170, "hotel_level": "舒适型", "hotel_nights": 2, "hotel_rooms": 1,
  "meals": 720, "local_transport": 240,
  "intercity_transport": 2136, "intercity_mode": "高铁/飞机", "intercity_distance_km": 1068.1,
  "travelers": 2, "total": 4526, "budget_cny": 6000, "within_budget": true,
  "hotel_source": "ctrip_api", "hotel_source_label": "携程 API", "hotel_options": [...],
  "intercity_source": "amap_route", "intercity_source_label": "高德实时路径+估算",
  "intercity_reference": {"road_distance_km": 1220.9, "road_tolls_cny": 610},
  "assumptions": {"hotel": "...", "intercity": "..."}
}
```

`hotel_source` / `intercity_source` 可能为 `ctrip_api` / `mcp` / `amap_route` / `estimate`，前端费用卡显示来源标签。
配置方式见 `docs/integrations.md`；查询失败会自动降级为估算，不阻塞生成。

预算不足（固定费用 > 预算）时返回 `status=honest_fail`，`violations` 中说明固定费用。

## 截图 intake（V1）

```powershell
curl.exe -X POST http://127.0.0.1:8000/vision/intake -F "file=@C:\path\screenshot.png"
```

返回 `{request, evidence, meta:{need_clarification, missing, required_missing}}`；
必填 city/days/budget 缺失或 confidence<0.7 时 `need_clarification=true`。详见 `docs/multimodal.md`。

## 城市目录

```powershell
curl.exe http://127.0.0.1:8000/cities
```

返回 `{total, provinces:{省份:[城市]}, cities:[{province, city, adcode, poi_count, categories}]}`；
城市清单来自 `backend/data/cities.json`（58 城，覆盖 31 个省级区域）。

## 错误模型

统一返回：

```json
{"error": {"code": "NOT_FOUND", "message": "trip 1 not found"}}
```

- 404：trip 不存在 / POI 数据缺失（先跑 `fetch_pois.py`）
- 501：功能未实现（如 vision intake）
- 调试：`uvicorn app.main:app --app-dir backend --port 8000 --reload`

## 前端联调

- 开发：`cd frontend && npm install && npm run dev`（Vite `:5173`，`/api` 代理到 `:8000`）
- 生产：`npm run build` → `dist` 由 nginx 提供，`/api/` 反代到 `backend:8000`



