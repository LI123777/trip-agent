# REST & SSE API 文档

- Base URL：`http://127.0.0.1:8000`（本地开发）；Docker Compose 下前端通过 Nginx `/api/` 反代至后端（`proxy_buffering off` 支持 SSE）。
- 交互式文档：启动后端后访问 `/docs`（Swagger UI）。
- 全局追踪头：所有响应均返回 `X-Request-ID`（若请求头传入则透传，否则自动生成 12 位 hex）。

## 1. 端点总览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（当前模型、Redis 可用性） |
| POST | `/trip/generate?engine=g3\|g2\|g2c\|agent\|hybrid` | 同步生成行程；`g3` 默认（CP-SAT，毫秒级/零成本）；`hybrid`（推荐 LLM 引擎，Agent + CP-SAT 工具）；`g2`/`g2c`（状态机循环）；`agent`（纯 ReAct） |
| POST | `/trip/generate/stream?engine=g3\|g2\|g2c\|agent\|hybrid` | **SSE 流式生成行程**：实时推送 `start` / `step`（LLM 思考与工具调用进度）/ `done` / `error` 事件 |
| GET | `/trip/{trip_id}` | 行程详情（含 `request`/`itinerary`/`violations`/`token_usage`/`agent_trace`/`session_id`/`parent_trip_id`/`diff`/`revisions`） |
| POST | `/trip/{trip_id}/revise` | 多轮对话局部修订，body `{"instruction":"第1天晚点出发","scope":"第1天","engine":"hybrid"}`，返回新版本 trip 及 `diff` |
| POST | `/trip/{trip_id}/revise/stream` | **SSE 流式多轮修订**：实时推送修订过程与最终版本 `diff` |
| GET | `/trip/{trip_id}/revisions` | 查询同一 `session_id` 下的完整多轮修订版本链（含版本号、修订指令、变更摘要） |
| GET | `/trips?page=1&size=20` | 历史行程列表（SQLite） |
| GET | `/trips/stats?engine=hybrid` | **FinOps 可观测性看板**：汇总请求总量、各引擎与状态分布、P50/P95 延迟、累计成本、分阶段 Token 账单（`agent_llm`/`planner_llm`/`rag_embedding`/`rag_rerank`/`query_rewrite`/`cpsat_solver`）及 Redis/Rerank 缓存命中率 |
| DELETE | `/trip/{trip_id}` | 删除单条历史 |
| POST | `/trips/batch-delete` | 批量删除历史，body `{"ids":[1,2,3]}`（最多 200 条），返回 `{"deleted":2,"not_found":[]}` |
| GET | `/trip/{trip_id}/export.md` | 导出 Markdown 行程单（含全费用明细、酒店信息与硬断言结果） |
| GET | `/cities` | **全国 372 城**目录：34 省级分组、`adcode`、`local_data`（本地 58 城）、POI/酒店数；非本地 314 城按需拉取 |
| GET | `/hotels?city=北京&level=舒适型&nights=2&travelers=2` | 城市酒店名录：高德真实名称/评分/地址/电话/照片 + 估算价，支持 `hotel_name` 回显 |
| GET | `/weather?city=北京` | 和风天气 7 日预报（全国 372 城坐标解析，Redis 缓存，不可用自动降级） |
| GET | `/guides/search?q=故宫预约&city=北京` | 工业级 RAG 攻略检索（去噪 274 块，Okapi BM25 + `bge-m3` + RRF + Rerank，含小红书溯源与通用回退） |
| GET | `/integrations/status` | 外部数据源与 MCP 连接池状态：携程/MCP 配置、降级策略、缓存 TTL |
| POST | `/vision/intake` | 截图填表（V1）：GLM-4V-Flash 抽取结构化 request（含 `evidence`/`confidence`/澄清判定） |
| GET | `/eval/summary` | 返回评测主摘要 Markdown + manifest |
| GET | `/eval/rag` | 返回最新 36 题 RAG 检索 5 模式消融评测报告（JSON + Markdown） |
| GET | `/eval/runs` | 历史评测 run 记录（SQLite） |

## 2. 行程生成与 SSE 流式示例

### 同步生成（`engine=g3` 或 `engine=hybrid`）

```powershell
$body = '{"city":"北京","days":2,"budget_cny":2000,"hotel_level":"舒适型","interests":["历史","美食"],"constraints":[{"text":"不早起","kind":"soft"}]}'
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/trip/generate?engine=hybrid' -Method Post `
  -ContentType 'application/json; charset=utf-8' `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

响应关键字段：
```json
{
  "trip_id": 12,
  "session_id": "s_a1b2c3d4e5f6",
  "parent_trip_id": null,
  "engine": "hybrid",
  "status": "success",
  "itinerary": {
    "city": "北京",
    "days": [{"day": 1, "spots": [{"poi_id": "...", "name": "故宫博物院", "start": "10:00", "end": "12:00"}]}],
    "budget_breakdown": {
      "tickets": 120, "hotel": 585, "hotel_level": "舒适型", "hotel_nights": 1, "hotel_rooms": 1,
      "meals": 240, "local_transport": 80, "intercity_transport": 0,
      "total": 1025, "budget_cny": 2000, "within_budget": true,
      "hotel_source": "estimate", "hotel_source_label": "高德酒店名录（估算价）"
    }
  },
  "violations": [],
  "agent_trace": [
    {"step": 1, "node": "tool", "tool": "search_pois", "ok": true},
    {"step": 2, "node": "tool", "tool": "optimize_schedule", "ok": true},
    {"step": 3, "node": "tool", "tool": "submit_itinerary", "ok": true}
  ],
  "token_usage": {
    "prompt_tokens": 3200, "completion_tokens": 410, "total_tokens": 3610,
    "stages": {
      "agent_llm": {"prompt_tokens": 3200, "completion_tokens": 410, "total_tokens": 3610, "calls": 4, "cache_hits": 0, "latency_ms": 5980},
      "cpsat_solver": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "calls": 1, "cache_hits": 0, "latency_ms": 9}
    }
  },
  "cost_cny": 0.0,
  "duration_ms": 6420
}
```

### SSE 流式事件格式（`POST /trip/generate/stream` / `POST /trip/{id}/revise/stream`）

响应头：`Content-Type: text/event-stream; charset=utf-8`、`Cache-Control: no-cache`、`X-Accel-Buffering: no`。

```text
event: start
data: {"engine": "hybrid", "city": "北京", "days": 2}

event: step
data: {"step": 1, "node": "tool", "tool": "optimize_schedule", "ok": true, "latency_ms": 9}

event: done
data: {"trip_id": 13, "session_id": "s_a1b2c3d4e5f6", "parent_trip_id": 12, "status": "success", "diff": {"changed": true, "added_count": 1, "removed_count": 1, "time_changed_count": 2}, "itinerary": {...}}
```

### 多轮修订与版本血缘

```powershell
# 局部修订第 1 天，后端自动注入紧凑日程 + 历史修订摘要，并在完成后计算结构化 Diff
$rev = '{"instruction":"第1天换成轻松一点的室内博物馆，不要太早出门","scope":"第1天","engine":"hybrid"}'
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/trip/12/revise' -Method Post `
  -ContentType 'application/json; charset=utf-8' `
  -Body ([System.Text.Encoding]::UTF8.GetBytes($rev))

# 查看完整版本链
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/trip/13/revisions'
```

## 3. Preflight 护栏、限流与错误模型

1. **Preflight 确定性拦截（HTTP 200，`status="honest_fail"`，0 LLM Token）**：
   - Prompt Injection（试图套取系统提示词/密钥/覆盖角色）→ `violations[].type = "prompt_injection"`；
   - 越界请求（订机票、写论文、写代码等非旅行规划任务）→ `violations[].type = "out_of_scope"`；
   - **省级行政区输入**（传入非直辖市省份如“青海”“云南省”“新疆维吾尔自治区”）→ `violations[].type = "province_requires_city"`，并自动推荐该省优先本地就绪的城市；直辖市与带“市”后缀的合法城市名（如“北京市”）自动规范化放行；
   - 固定费用超预算（酒店+餐饮+交通已高于预算）→ `violations[].type = "budget_infeasible"`。
2. **滑动窗口限流（HTTP 429）**：
   - 当环境变量 `RATE_LIMIT_RPM > 0` 时，仅保护高成本 POST 接口（`/trip/generate*`、`/trip/{id}/revise*`、`/vision/intake`），不影响 `/health`、`/trips`、`/cities` 等只读路由；
   - 超限时返回 HTTP `429`、`Retry-After`、`X-RateLimit-Limit`、`X-RateLimit-Remaining`、`X-Request-ID` 及 JSON：
     ```json
     {"error": "rate_limited", "message": "请求过于频繁（限制 20 次/分钟），请在 12 秒后重试。", "retry_after_sec": 12}
     ```
3. **业务错误（404 / 422 / 500）**：
   ```json
   {"error": {"code": "NOT_FOUND", "message": "trip 999 not found"}}
   ```

## 4. 其他常用接口

- **截图填表**：`curl.exe -X POST http://127.0.0.1:8000/vision/intake -F "file=@screenshot.png"`，必填 `city`/`days`/`budget` 缺失或 `confidence < 0.7` 时返回 `need_clarification=true`。
- **全国城市目录**：`GET /cities` 返回 `backend/data/cities.json`（全国 **372 城**，34 省级区域；其中 58 城标记 `local_data=true`）。
- **RAG 评测结果**：`GET /eval/rag` 直接读取 `backend/results/rag_eval.json` 与 `rag_eval.md`。
