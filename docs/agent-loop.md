# Agent 循环（D4）

## 配置

| 配置 | 说明 |
|---|---|
| `g2` | 生成 → 硬断言 → 规则修复 →（失败时）LLM 重规划；最多 3 次生成（initial + 2 repairs） |
| `g2c` | `g2` + M1 语义 Critic（软约束：不早起/带老人/节奏/雨天），软约束失败也触发重规划 |

## 状态机

```text
        ┌──────────────┐
        │  candidates  │  poi_search / select_candidates（工具层）
        └──────┬───────┘
               ▼
        ┌──────────────┐
        │  rag hints   │  guide_search top-3（可选；失败不影响主流程）
        └──────┬───────┘
               ▼
        ┌──────────────┐
        │   compose    │  planner.md（+ guide_hints），带 feedback（上一轮 violation）
        └──────┬───────┘
               ▼
        ┌──────────────┐
        │ hard checks  │  8 类断言（checks/itinerary.py）
        └──────┬───────┘
     fail ─────┤
               ▼
        ┌────────────────────┐
        │  rule repair       │  确定性局部修复（不调用 LLM）
        └──────┬─────────────┘
   仍有 fail   │ 全过 → 终止
               ▼
        ┌──────────────┐
        │ semantic     │  g2c 且硬约束全过时调用
        │ critic       │  软约束 violation（evidence 必填，high ≤3）
        └──────┬───────┘
               ▼
        ┌──────────────┐
        │ build        │  violation → 可执行修复提示
        │ feedback     │
        └──────┬───────┘
               ▼
          replan（回到 compose，最多 2 次）

终止：全过 / 连续两轮同一失败签名（无进展）/ 达到最大轮次
```

## 规则修复（replanner.apply_rule_repair，确定性）

1. 删除不在 POI 库 / 跨城市的点
2. 删除重复景点
3. 天数对齐请求
4. 超预算：从最贵门票开始删，直到不超预算
5. 兴趣不匹配：用候选里同兴趣、未使用的点替换
6. 时间超限：反复删当天最挤的最后一个点

## 终止条件

- 8 类硬断言全过（g2c 若启用了语义 Critic，还需无 high 软约束 violation）→ 成功
- 连续两轮失败签名相同（同一组 error_type / soft type）→ 提前停止，避免无意义重试
- 达到 `max_repairs=2`（共 3 次生成）→ 停止

## Trace

每请求写 `backend/results/traces/<run_id>.jsonl`，记录：
`rag(guide_search) → plan(candidates) → compose → rule_repair → check → semantic_critic → replan`，
含每步 `ok/error_type/detail/latency_ms/tokens/cache_hit`，可按 run 还原。

- RAG 注入：`planner-v2-rag` 起，规划前检索 top-3 攻略提示（`guide_hints`）注入 planner；
  结果里 `guide_hits` 记录命中数；检索异常自动降级为空，不影响生成。

## 结果（数据 v2，2026-11-10，n=60，deepseek-flash 历史记录）

| 配置 | success | dev / test | attempts 分布 | 失败断言 | p50 / p95 | 单次成本 |
|---|---|---|---|---|---|---|
| G1 | 54/60 (90.0%) | 36/40 / 18/20 | 1 次 | interest 4 / time 3 | 2.1s / 3.0s | ¥0.0083 |
| **G2** | **60/60 (100%)** | 40/40 / 20/20 | 1 次:60（无需 replan） | 无 | 2.1s / 2.9s | ¥0.0034 |
| G2c | 60/60 (100%) | 40/40 / 20/20 | 1 次:14，2 次:10，3 次:36 | 无 | 14.4s / 18.3s | ¥0.0135 |
| G3 | 60/60 (100%) | 40/40 / 20/20 | 无 LLM | 无 | 6ms / 7ms | ¥0 |

结论：

1. **数据 v2 补美食/艺术/夜景后，G2 第一轮就全部通过**（60/60），规则修复 + 收尾兜底把可修复硬约束清零；
   v1 时 G2 卡在 18 条 `interest_match`，说明之前是数据覆盖上限而非循环能力。
2. **G2c 硬指标同样 100%，但没有增量**：语义 Critic 让 36/60 跑到第 3 次生成、p95 18.3s、成本约 4×，
   软约束判定仍不稳定——当前 prompt 级 critic 性价比低，后续应规则化或升级 judge。
3. **G3 CP-SAT 100%（60/60）、零 LLM 成本、p95 7ms、strict_time 60/60**：可行性由求解器保证，
   LLM 只负责偏好/文案，这是最稳的兜底路径。
4. **噪声底 0/10 翻转**（10 条 dev × 3 次，数据 v2 + GLM 复测）：提升不是随机噪声。
5. **注意**：100% 仅指 8 类结构化断言；偏好质量、软约束、真实门票/交通正确性仍需人工与 judge（`docs/evaluation.md`）。

原始数据：`backend/results/baseline.jsonl`、`summary_baseline.md`、`noise_floor.json`、`traces/`。

## 模型切换（2026-11-10）

- 默认 LLM 切到智谱 GLM `glm-4-flash`（免费），视觉 `glm-4v-flash`；配置项 `LLM_*`。
- 上表为 deepseek-flash 历史记录；切回 DeepSeek 只需改 `.env` 的 `LLM_BASE_URL / LLM_MODEL / LLM_API_KEY`。
- 缓存 key 含 model 名，换模型后旧缓存不会被误用；GLM 全量重跑成本≈0。

## 复现命令

```powershell
conda activate trip-agent
cd D:\agent_program\trip-agent\backend
python -m app.eval.runner --configs g0 g0plus g1 g2 g2c g3 --split all --concurrency 6 --requests data/requests/eval_set.jsonl
python scripts\noise_floor.py
```

缓存：`data/fixtures/<cache_key>.json`；G2/G2c 的 planner / semantic-critic 调用分别以 `planner-v1` / `semantic-critic-v1` 分桶，可复现。
