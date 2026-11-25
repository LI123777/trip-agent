# Agent 模式（原生工具调用 & 神经符号协同）

系统提供两种 Agent 执行引擎，便于对比消融：

- `engine=agent`：**纯 ReAct function calling 循环**——模型自主调用检索工具并自行手写完整时间表，提交后由 8 类硬校验器返回 `violations` 驱动修复；
- `engine=hybrid`（推荐）：**神经符号协同（Agent + CP-SAT Tool）**——模型负责理解自然语言/软约束、并发检索 POI/天气/攻略，把软约束翻译为结构化参数调用 `optimize_schedule`（CP-SAT 毫秒求解），无解时按求解器返回的结构化 `diagnosis` 松弛约束，求解通过后直接 `submit_itinerary(use_solved=true)` 零抄写幻觉提交。

## 流程

```text
用户请求 -> Preflight 护栏（Prompt Injection / 越界 / 固定预算快速拒绝）
  -> Context Engineering（紧凑行程上下文 + 同会话历史修订摘要 + 早期超长 observation 折叠）
  -> LLM (tools=search_pois/get_weather/search_guides/get_hotels/[optimize_schedule]/[mcp__*]/submit_itinerary)
       -> 并发执行只读工具 (asyncio.gather) -> 实时 SSE 推送每一步事件
       -> hybrid: 调用 optimize_schedule (CP-SAT 毫秒求解 + 不可行诊断)
       -> submit_itinerary (支持 use_solved=true 直接提交求解最优解)
       -> 8 类硬校验全通过 -> 计算结构化 Diff + 持久化会话血缘链 -> SSE done
```

核心文件：

- `backend/app/orchestrator/tool_agent.py`：双模式工具定义、并发执行、动态 MCP 路由、SSE 事件回调；
- `backend/app/orchestrator/context.py`：紧凑上下文、历史 observation 折叠、多轮修订摘要与结构化 Diff；
- `backend/app/optimizer/cpsat_scheduler.py`：支持 `must_visit_ids / exclude_ids / earliest_start / locked_days` 与结构化不可行诊断；
- `backend/app/integrations/mcp_pool.py`：MCP 长连接池、自动重连、熔断器与 `tools/list` 动态发现；
- `backend/app/llm/prompts/hybrid_planner.md` & `agent_planner.md`：双模式规划提示词；
- `backend/app/api/routes/trip.py`：`POST /trip/generate/stream`、`POST /trip/{id}/revise/stream`、`GET /trip/{id}/revisions`。

## 工具

| 工具 | 作用 | 关键返回 |
|---|---|---|
| `search_pois` | 按关键词/类别查 POI | poi_id、名称、类别、评分、门票、营业时间、标签 |
| `get_weather` | 和风天气 | 未来 5 天天气 |
| `search_guides` | RAG 攻略检索 | 攻略摘要/来源 |
| `get_hotels` | 真实酒店名录 | 名称、评分、价格、地址 |
| `optimize_schedule` (`hybrid`) | CP-SAT 精确排程求解器 | 毫秒求解行程、8 类校验状态、无解时返回 `diagnosis` 与松弛建议 |
| `mcp__*`（可选动态挂载） | 外部 MCP Server 工具 | 通过 `MCPConnectionPool` 长连接调用，异常/熔断自动降级 |
| `submit_itinerary` | 提交完整行程（支持 `use_solved=true`） | 8 类校验结果/violations |

## 多轮会话修订与 Diff

`POST /trip/{trip_id}/revise` 与 `POST /trip/{trip_id}/revise/stream`（默认 `engine=hybrid`）：

- 自动继承 `session_id`，记录 `parent_trip_id` 与 `revision_note`；
- 当指定单天范围（如 `scope="第1天"`）时，`hybrid` 自动锁定未修改天传入 CP-SAT，避免破坏其他天或跨天重复；
- 修订后自动计算相对父版本的结构化 `diff`（按天新增/移除/时间变化 + 费用差额），前端展示版本切换条（`v1 → v2 → v3`）与变更对比卡片；
- `GET /trip/{trip_id}/revisions` 可查询同会话完整修订历史。

## 流式可观测（SSE）

- 端点：`POST /trip/generate/stream`、`POST /trip/{id}/revise/stream`（`text/event-stream`，含 15s 心跳与 Nginx 无缓冲配置）；
- 事件类型：`start`、`step`（`preflight`/`mcp_discover`/`context_trim`/`plan`/`tool`/`guardrail`）、`done`、`error`；
- 前端规划页与修订区实时渲染步骤时间线与耗时，支持取消（`AbortController`）。

## 快速验证

```powershell
$body = '{"city":"北京","days":2,"budget_cny":6000,"interests":["历史","美食"],"constraints":[{"text":"不早起","kind":"soft"}],"travelers":2,"hotel_level":"舒适型"}'
curl.exe -X POST "http://127.0.0.1:8000/trip/generate?engine=agent" -H "Content-Type: application/json" -d $body
```

实测（GLM-4-Flash）：2 天北京行程约 30 秒、7 次 LLM 调用、6 次工具调用，`agent_trace` 完整，
8 类硬断言全部通过；修订约 50 秒，含自动补天/去重护栏。

## 当前限制

- 依赖模型 tool calling 能力；GLM-4-Flash 可用，慢模型会拉长时延；
- Agent 不直接预订，不接实时票价/余票；
- 60 条主评测尚未纳入 Agent 配置（当前 G2/G2c/G3 有历史评测）；Agent 目前有单元测试 + 真实冒烟，
  后续建议补 20–60 条对比（硬断言通过率、时延、token 成本、软质量）。
