# 基线摘要（g3）

- 模型: glm-4-flash｜thinking: disabled｜预算口径: full_cost
- 指标说明: strict success = 8 类硬断言全过；soft_rate = 软约束半结构化满足率；partial = 部分通过；silent_fail = 非法 JSON

## 主表

| 配置 | n | success | 硬成功率 | Wilson 95% CI | 软约束满足率 | 平均 LLM 步数 | 平均工具调用 | 平均成本(¥) | p50(ms) | p95(ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| g3 | 60 | 60 | 1.000 | [0.940, 1.000] | 57/72 (0.79) | 0.00 | 0.00 | 0.0000 | 7 | 11 |

## dev / test 拆分

| 配置 | split | n | success | 成功率 | Wilson 95% CI |
|---|---|---|---|---|---|
| g3 | dev | 40 | 40 | 1.000 | [0.912, 1.000] |
| g3 | test | 20 | 20 | 1.000 | [0.839, 1.000] |

## 分断言通过率

| 断言 | g3 |
|---|---|
| schema_valid | 60/60 (1.00) |
| city_consistency | 60/60 (1.00) |
| poi_exists | 60/60 (1.00) |
| day_count_ok | 60/60 (1.00) |
| no_duplicate | 60/60 (1.00) |
| budget_ok | 60/60 (1.00) |
| interest_match | 60/60 (1.00) |
| time_feasible | 60/60 (1.00) |

## 成本与缓存

| 配置 | 总成本(¥) | 平均成本(¥) | 缓存命中率 | 平均输入 tokens | 平均输出 tokens |
|---|---|---|---|---|---|
| g3 | 0.0000 | 0.0000 | 0.00 | 0 | 0 |

> 成本按每个模型的价格估算：GLM-4-Flash 免费（0），DeepSeek Flash 空闲时段 1/4 元每百万 tokens（高峰约 2 倍）；
> 当前默认模型见 `.env` 的 `LLM_MODEL`。原始记录见 `backend/results/baseline.jsonl` 与 `manifest_baseline.json`。
