# 外部集成（携程酒店 / MCP 路费）

费用估算默认是「本地估算」，但预算模块支持**实时/半实时数据源**，按优先级自动选择，失败自动降级。

## 数据源优先级

| 项目 | 优先级 | 配置 | 说明 |
|---|---|---|---|
| 酒店价格 | 1. 携程酒店 API | `CTRIP_HOTEL_API_URL` + `CTRIP_HOTEL_API_KEY` | **携程没有公开免费酒店 API**，需开放平台/合作资质；URL 可带 `{city}` 等占位符，也支持固定 URL + query |
| | 2. 酒店 MCP | `HOTEL_MCP_CMD` + `HOTEL_MCP_TOOL`（默认 `search_hotels`） | 任意 MCP stdio server，返回 `total`/`hotels[].price_per_night` 即可 |
| | 3. 高德酒店名录 | 无需配置（`AMAP_API_KEY` 已用于抓取） | **真实酒店名称/评分/地址/照片** + 档次估算价；58 城 1339 家（`data/hotels/{adcode}.json`） |
| | 4. 本地估算 | 无需配置 | 档次基准价 × 城市系数 × 晚数 × 间数 |
| 城际路费 | 1. 旅行 MCP | `TRAVEL_MCP_CMD` + `TRAVEL_MCP_TOOL`（默认 `travel_cost`） | 如 12306/携程/自建 MCP server；返回 `cost` 即可 |
| | 2. 高德实时路径 | `AMAP_API_KEY`（已有） | 真实驾车距离/时长/过路费 + 火车/飞机价格估算 |
| | 3. 本地估算 | 无需配置 | 直线距离分档 × 往返 × 人数 |

总开关：`COST_REALTIME=1`（默认）；测试/离线时设 `0`。

## 酒店名录（高德，默认数据源）

- 抓取：`python backend/scripts/fetch_hotels.py`（本地 58 城；非本地城市首次选中时按需抓取 3 次请求）；
- 覆盖：本地 **58 城 / 1339 家酒店** + 全国其余城市按需抓取；字段含真实名称、档次、评分、地址、电话、坐标、照片；
- 房价：没有免费实时价时按「档次基准价 × 城市系数（×评分微调）」估算，并标注 `高德酒店名录（估算价）`；
- 推荐规则：同档次内优先**距市中心 ≤12km** 的评分最高酒店，避免远郊度假村被默认选中；
- 前端：Home 可选「自动推荐」或指定具体酒店；Result 酒店卡显示名称/星级/地址/电话/照片/同档备选；
- API：`GET /hotels?city=北京&level=舒适型&nights=2&travelers=2`。

## 配置示例（.env）

```ini
COST_REALTIME=1

# 携程酒店 API（示例；实际 URL/参数以你的合作方文档为准）
CTRIP_HOTEL_API_URL=https://openapi.example-ctrip.com/hotel/price
CTRIP_HOTEL_API_KEY=your_key

# 内置 demo MCP server（无需外部服务，便于验证 MCP 链路；返回估算并标注 source）
TRAVEL_MCP_CMD=C:\Users\92896\.conda\envs\trip-agent\python.exe -m app.integrations.mcp_demo_server
HOTEL_MCP_CMD=C:\Users\92896\.conda\envs\trip-agent\python.exe -m app.integrations.mcp_demo_server
TRAVEL_MCP_TOOL=travel_cost
HOTEL_MCP_TOOL=search_hotels
```

> 换成真实 MCP server（如 12306/携程聚合 MCP）时，只要命令能启动、工具名与返回字段兼容即可，无需改业务代码。

## MCP 工具约定

内置 demo server 暴露两个工具：

- `travel_cost(origin, destination, travelers, date)` → `{cost, mode, distance_km, source, note}`
- `search_hotels(city, nights, level, guests)` → `{total, price_per_night, hotels[], source}`

外部 MCP server 只要返回包含 `cost`/`total` 的 JSON（放在 `content[0].text` 或 `structuredContent`）即可被适配。

## 状态查询

```powershell
curl.exe http://127.0.0.1:8000/integrations/status
```

返回当前是否配置了携程/MCP、工具名、降级策略、缓存 TTL（不返回密钥）。

## 降级与缓存

- 外部查询超时/报错 → 自动回退高德/本地估算，日志打到 stderr，不影响行程生成；
- 结果进程内缓存 30 分钟（key = 城市/档次/人数/日期），避免每次生成都打外部接口；
- `source` 字段随费用一起返回：`ctrip_api` / `mcp` / `amap_route` / `estimate`，前端费用卡显示来源标签。

## 已知限制

- 携程**没有公开免费酒店查询 API**；本适配器需要合作方提供的 URL/Key（不同接口字段可能不同，已做通用价格提取）；
- 内置 demo MCP server 返回的是估算（`mcp:demo_estimate`），只用于演示协议；真实车次/酒店价格需接真实 MCP/API；
- 12306 社区 MCP 依赖公开查询接口，可能触发风控；生产建议用有 SLA 的数据源；
- 实时结果未纳入 60 条主评测（评测口径仍是本地估算），只做功能与降级测试。
