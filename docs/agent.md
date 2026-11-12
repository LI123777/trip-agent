# Agent 模式（原生工具调用）

`engine=agent` 是真正的 function calling 循环：由模型自主决定调用哪些工具、根据 observation 继续，
最后一次 `submit_itinerary` 通过 8 类硬校验才结束。它不是把候选 POI 提前塞给模型的一次性生成。

## 流程

```text
用户请求
  -> LLM (tools=search_pois/get_weather/search_guides/get_hotels/submit_itinerary)
       -> 模型决定调用工具
       -> 后端执行工具，observation 回填 messages(tool)
       -> 模型继续规划
       -> submit_itinerary
            -> 8 类硬校验（schema/城市/POI/天数/重复/预算/兴趣/时间）
            -> 有 violations: 作为 tool observation 返回，模型修复后重试
            -> 全部通过: 结束，保存 trip + agent_trace
  -> 最多 8 步；超时/失败返回最后一次可用行程或 honest_fail
```

核心文件：

- `backend/app/orchestrator/tool_agent.py`：工具定义、toolbox、function calling 循环、trace；
- `backend/app/llm/client.py::LLMClient.chat_tools`：OpenAI 兼容原生 tool calling；
- `backend/app/llm/prompts/agent_planner.md`：Agent 规划提示词；
- `backend/app/services/trip_service.py`：`generate(engine="agent")` 与 `revise()`；
- `backend/app/api/routes/trip.py`：`POST /trip/generate?engine=agent`、`POST /trip/{id}/revise`。

## 工具

| 工具 | 作用 | 关键返回 |
|---|---|---|
| `search_pois` | 按关键词/类别查 POI | poi_id、名称、类别、评分、门票、营业时间、标签 |
| `get_weather` | 和风天气 | 未来 5 天天气 |
| `search_guides` | RAG 攻略检索 | 攻略摘要/来源 |
| `get_hotels` | 真实酒店名录 | 名称、评分、价格、地址 |
| `submit_itinerary` | 提交完整行程 | 8 类校验结果/violations |

## Agent 修订

`POST /trip/{trip_id}/revise` 让 Agent 基于已有行程做真实修改：

- body：`{"instruction": "第1天别太早起", "scope": "第1天"}`；
- Agent 会携带当前行程作为上下文，只改指定范围；
- 确定性护栏：若 Agent 漏掉未修改的天，自动补回原行程对应天；若出现跨天重复 POI，自动去重后重新校验；
- 返回新的 `trip_id`，历史里同时保留修改前后版本。

## 可观测

`GenerateResponse.agent_trace` / `GET /trip/{id}` 的 `agent_trace` 记录每一步：

```json
{"step": 1, "node": "plan", "tool": "llm", "ok": true, "detail": {"tool_calls": ["search_pois"]}, "latency_ms": 1200, "tokens": {"prompt": 900, "completion": 60}}
```

结果页会展示「Agent 过程」时间线：规划决策、工具调用、校验失败、修复、最终通过。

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
