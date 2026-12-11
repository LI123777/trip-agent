# 关键决策记录（ADR 风格）

1. **为什么 LLM 只管语义、求解器管可行性**：可验证性。CP-SAT 保证预算/时间/营业时间可行（G3 60/60、p95 7ms、¥0）；
   LLM 负责偏好/文案，出错可被断言兜住。
2. **为什么 Critic 用程序化断言而不是 LLM 自评**：确定性/可归因/成本。G2c（语义 Critic）硬指标无增量、p95 18s、成本 4×，
   印证“LLM 自评不适合做硬约束”。
3. **为什么单 Agent + 局部修复，而不是 supervisor-worker**：任务耦合、成本、归因。
   D6 实测 M2（3 角色 + 仲裁）与 best-of-3 judge 均分相同（3.70 vs 3.70），
   配对比较 10 条 0 胜 1 负 9 平、换序一致率仅 1/10（judge 位置偏置）——**多智能体在本任务上没有可测收益**。
4. **为什么两阶段排程（选点 IP + 枚举排序）**：规模小（≤15 候选/天 2–3 点）、可解释、7 天可交付；
   枚举排序能精确处理营业时间与日时长。
5. **为什么缓存 LLM 响应（fixtures/cache_key）**：评测可审计、可复现；cache_key 含 model/prompt/thinking/seed，
   换模型（DeepSeek→GLM）不会误用旧缓存。
6. **为什么产品层只做薄壳**：能力证据 > 产品功能；前端/Docker/RAG 是后续阶段。
7. **模型切换（2026-11-10）**：DeepSeek 成本偏高 → 默认 GLM-4-Flash（免费），视觉 GLM-4V-Flash；
   历史 DeepSeek 结果保留为对照，后续实验必须记录实际模型名。
8. **契约集 C001/C002 口径演进**：旧口径（仅门票 ≤ 预算）下 C001/C002（300/100 元）可用免费景点满足，曾导致契约评测 10/12；
   升级全费用口径（门票+酒店+餐饮+交通）后，这两条因固定费用超预算已自然成为真实不可行用例，并由在线 `preflight` 零成本拦截。
9. **“100% 硬断言”不是产品可用**：8 类断言只覆盖结构约束；偏好质量、真实门票/交通、软约束仍需人工/judge，
   judge 当前也受位置偏置与区分度限制。
10. **原生编排 vs LangGraph 双引擎并存策略**：生产提供两套契约完全等价的神经符号协同引擎——默认 `hybrid`（`tool_agent.py`）采用原生 OpenAI function calling + `asyncio` 轻量循环以最小化框架抽象与调试成本；同时提供可切换引擎 `langgraph`（`langgraph_agent.py`），使用 `LangGraph StateGraph`（6 节点 + 2 条件边 + `operator.add` trace reducer）与 `MemorySaver` Checkpointer（以 `session_id` 作为 `thread_id` 保存跨轮快照）实现同等能力，支持在线 API、SSE 流式推送、多轮修订与评测 Runner 一键切换对照。
