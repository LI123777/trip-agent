# 预注册（PREREG）

- 日期：2026-11-09
- commit：no-git（工作区尚未初始化 git；后续每个消融 run 建议打 tag）
- **主指标**：test 集 **strict pass**（8 类硬断言全部通过）的成功率，Wilson 95% CI。
- **结果四分类**：
  - `success`：8 类断言全过
  - `partial`：能解析但至少 1 条断言失败
  - `honest_fail`：契约集里明确拒绝/说明冲突（不计入成功，单独统计）
  - `silent_fail`：输出不是合法 JSON 或静默硬编（不计入成功）
- **次指标**：分断言通过率、LLM-judge 分数（D6 加入）、token 成本、P50/P95 延迟、缓存命中率。
- **对照配置**（本文件先定义，后续按需扩展）：
  - `G0`：单次生成，不给 POI 列表（弱基线）
  - `G0+`：单次生成，注入候选 POI 列表（强基线）
  - `G1`：工具 + 断言只报告（D3）
  - `G2`：Agent 循环（plan-critic-replan，D4）
  - `G2c`：G2 + 语义 Critic（M1，D4）
  - `G3`：CP-SAT 兜底（D5）
  - `G2-bon3` / `G4`：多候选对照与多智能体实验臂（D5–D6）
- **统计口径**：Wilson 95% CI；组间差值用配对 bootstrap；McNemar exact（单向不一致 ≥6 对才显著）；成本按模型与日期记录。
- **噪声底**：D4 抽 10 条 × 3 次重跑，报翻转率；若 >10%，先固定 seed / 降低 temperature，再谈提升。
- **评测协议**：
  - 模型：`deepseek-flash`；thinking = `disabled`；temperature = 0.1（基线阶段）
  - Prompt 版本：`g0-v1` / `g0plus-v1`（写入 cache key 与 manifest）
  - 缓存：`sha256(model + prompt_version + messages + thinking + seed)`，命中即复用
  - dev 集用于调试，test 集只在最终确认时使用；本文件先定义，避免事后改口径
- **次要假设（探索性，不作主结论）**：
  1. 多候选多智能体（G4）相对 best-of-3 同 prompt 采样是否有额外收益
  2. 多模态截图输入的字段抽取 F1 与端到端影响
  3. 语义 Critic（M1）对软约束满足率的影响

## 修订记录

- 2026-11-10（数据 v2）：POI 数据从每城 40 条扩到 **68 条**（补美食/艺术/夜景，消除 `interest_match`
  覆盖缺口）。数据集版本记录于 `backend/data/README.md`；v1 与 v2 结果都保留在 `docs/evaluation.md`。
- 2026-11-10（模型切换）：默认 LLM 从 `deepseek-flash` 切到智谱 **GLM `glm-4-flash`（免费）**，
  视觉 `glm-4v-flash`；`docs/evaluation.md` 的 60 条结果仍是 deepseek-flash 历史记录，
  后续实验必须记录实际模型名（manifest / cache key 已含模型名）。
- 主指标与统计口径未变（test 集 8 类硬断言 strict pass + Wilson 95% CI）。
- 2026-11-10（D6 次要假设结果）：M2 多智能体 vs best-of-3 在 10 条 test 上**无显著差异**
  （judge 3.70 vs 3.70；配对比较 9/10 平局且换序一致率仅 1/10，judge 位置偏置）；
  契约集 10/12（2 条失败为标签问题）。详见 `docs/multi_agent.md`。
