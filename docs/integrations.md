# 外部集成与 MCP 连接池

本项目包含两类外部能力集成：
1. **费用实时查询数据源**（携程酒店 API / 酒店与城际交通 MCP / 高德酒店名录与路径 / 本地估算降级）；
2. **Agent 动态 MCP 工具挂载**（常驻 stdio 连接池、超时熔断与自动重连、通过 `tools/list` 自动转 OpenAI Function Schema）。

---

## 1. 费用数据源优先级与降级策略

| 项目 | 优先级 | 环境变量 | 说明 |
|---|---|---|---|
| 酒店价格 | 1. 携程酒店 API | `CTRIP_HOTEL_API_URL` + `CTRIP_HOTEL_API_KEY` | 携程无公开免费酒店 API，需开放平台/合作资质；支持 `{city}` 等占位符或固定 URL + query |
| | 2. 酒店 MCP | `HOTEL_MCP_CMD` + `HOTEL_MCP_TOOL`（默认 `search_hotels`） | 任意 MCP stdio server，返回含 `total` 或 `hotels[].price_per_night` 即可 |
| | 3. 高德酒店名录 | 默认就绪（`data/hotels/{adcode}.json`） | **本地 58 城 1,339 家真实酒店**（名称/评分/地址/电话/照片）+ 档次估算价；非本地城市按需抓取 |
| | 4. 本地估算 | 无需配置 | 档次基准价 × 城市系数 × 晚数 × 间数 |
| 城际路费 | 1. 旅行 MCP | `TRAVEL_MCP_CMD` + `TRAVEL_MCP_TOOL`（默认 `travel_cost`） | 如 12306/携程/内置 demo MCP server；返回 `cost` 即可 |
| | 2. 高德实时路径 | `AMAP_API_KEY` | 真实驾车距离/时长/过路费 + 高铁/飞机分档估算 |
| | 3. 本地估算 | 无需配置 | 直线距离分档 × 往返 × 人数 |

总开关：`COST_REALTIME=1`（默认开启）；离线测试与评测集复现可设为 `COST_REALTIME=0`。

---

## 2. MCP 常驻连接池、熔断器与动态工具发现（`app/integrations/mcp_pool.py`）

早期 stdio MCP 客户端每次调用都会 `fork/spawn` 新子进程再销毁，冷启动开销高且无故障隔离。`MCPConnectionPool` 将其升级为生产可用的连接管理层：

```mermaid
flowchart LR
    AGENT["Hybrid / ReAct Agent"] -->|discover_openai_tools| POOL["MCPConnectionPool (线程安全锁)"]
    COST["费用服务 (providers.py)"] -->|call_tool| POOL
    POOL -->|"复用已初始化子进程 (同 PID)"| PROC["常驻 MCP Server 子进程<br/>(initialize -> notifications/initialized)"]
    POOL -->|"连续失败 >= 3 次"| CB["熔断器 OPEN (默认冷却 60s)<br/>直接快速失败并走本地降级"]
    POOL -->|"进程崩溃 / EOF / 超时"| RE["销毁僵尸进程 + 自动重连一次"]
    PROC -->|"tools/list JSON Schema"| SCHEMA["转为 OpenAI function tool<br/>命名空间 mcp__{server}__{tool}"]
```

### 核心机制
- **常驻进程复用**：按启动命令 `cmd` 维度缓存已握手的常驻子进程，连续调用复用同一 PID，消除重复解释器冷启动延迟；应用退出时通过 FastAPI `lifespan` 统一调用 `mcp_pool.close_all()` 优雅回收。
- **失败熔断与自动重连**：单次 `tools/call` 超时（`MCP_TIMEOUT_SEC`，默认 `6s`）或管道断开时自动销毁坏进程并重连；连续失败达到阈值（默认 `3` 次）自动进入 `OPEN` 熔断态，冷却期内立即快速返回失败，防止慢外部服务拖垮整个 Agent 请求。
- **动态 `tools/list` 挂载到 Agent**：
  - 在 `.env` 中配置 `AGENT_ENABLE_DEMO_MCP=1`（挂载内置演示 server）或 `AGENT_MCP_SERVERS=srv1=python -m ...;srv2=...`；
  - `run_tool_agent` 启动时调用 `pool.discover_openai_tools()` 执行 `tools/list`，将外部 MCP 的 `inputSchema` 自动转换为 OpenAI Function Calling 格式并加上 `mcp__{server}__{tool}` 命名空间前缀，同时在 `agent_trace` 中记录 `mcp_discover` 节点；
  - 默认关闭（`AGENT_ENABLE_DEMO_MCP=0`），确保离线单测与默认流程零额外延迟。

---

## 3. 配置示例（`.env`）

```ini
COST_REALTIME=1
MCP_TIMEOUT_SEC=6

# 内置 demo MCP server（验证协议与连接池，无需外部服务）
# TRAVEL_MCP_CMD=python -m app.integrations.mcp_demo_server
# HOTEL_MCP_CMD=python -m app.integrations.mcp_demo_server
TRAVEL_MCP_TOOL=travel_cost
HOTEL_MCP_TOOL=search_hotels

# 将 MCP 工具动态挂载给 Hybrid / ReAct Agent（可选）
AGENT_ENABLE_DEMO_MCP=0
AGENT_MCP_SERVERS=
```

内置 demo server（`app/integrations/mcp_demo_server.py`）暴露两个标准工具：
- `travel_cost(origin, destination, travelers, date)` → `{cost, mode, distance_km, source, note}`
- `search_hotels(city, nights, level, guests)` → `{total, price_per_night, hotels[], source}`

## 4. 状态查询与降级保障

```powershell
curl.exe http://127.0.0.1:8000/integrations/status
```

- 返回携程/MCP 配置状态、降级策略与缓存 TTL（绝不泄露密钥）；
- 外部查询异常或熔断时自动无感回退至高德名录或本地估算，并在 `budget_breakdown` 中诚实标注 `hotel_source` / `intercity_source`（`ctrip_api` / `mcp` / `amap_route` / `estimate`）；
- 价格结果进程内缓存 30 分钟；60 题主评测固定使用 `COST_REALTIME=0` 以保证跨日完全可复现。
