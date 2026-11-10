# 多模态

## V1 输入（截图 → 结构化 request）

### 设计

```text
前端上传截图 ──> POST /vision/intake（multipart，≤5MB，png/jpg/webp）
   └─ VisionService 保存到 data/vision/images/ ──> GLM-4V-Flash（VISION_MODEL）
        └─ JSON 抽取（每字段 value/evidence/confidence）
             ├─ 必填 city/days/budget 缺失或 confidence<0.7 → need_clarification=true，不猜
             └─ 通过 → TravelRequest → 复用同一套硬断言/求解器
```

- 视觉模型：智谱 `glm-4v-flash`（免费），OpenAI 兼容 `image_url`（base64 data URL）；
- Prompt：`app/llm/prompts/vision_intake.md`；解析/校验：`app/intake/vision.py`；
- 纠错纪律：只抽图中明确出现的信息；`evidence` 必须引用图中文本；低置信度/缺必填补 `missing`；
  `dates`/`group` 等可选字段缺失**不**触发澄清。
- 注意：抽取结果不直接信任——仍然走 `poi_exists`/预算/时间等硬断言，VLM 只负责把截图变成 request。

### API

```powershell
curl.exe -X POST http://127.0.0.1:8000/vision/intake -F "file=@C:\path\screenshot.png"
```

响应（真实测试，`backend/results/vision_demo.png`）：

```json
{
  "request": {"city": "北京", "days": 3, "budget_cny": 2500, "interests": ["history", "food"],
               "constraints": [{"text": "no early start", "kind": "soft"}]},
  "evidence": {"city": "Beijing", "days": "3 days", "budget_cny": "budget 2500 CNY"},
  "meta": {"need_clarification": false, "missing": [], "required_missing": []}
}
```

- 前端：Home 页上传截图后自动填表，并提示缺失字段；仍可手动修改后生成。

### 已知局限

- VLM 对中文手写/复杂表格/低分辨率截图不稳定；价格、日期建议人工确认；
- 英文数字识别较稳；中文字段可能出现空格合并（如 "no early start" → "noearlystart"），前端可手工修正；
- 当前评测集为 **10 张自造聊天截图**，不是真实用户截图；结论只能说明链路可用与量级；
- 单 prompt、单模型，无多图投票/二次校验。

## 评测（10 张自造截图）

数据集：`backend/data/vision_eval/`（图片 + `labels.jsonl`），生成脚本 `scripts/make_vision_eval.py`；
推理 + 指标脚本 `scripts/run_vision_eval.py`，明细 `backend/results/vision_eval.md` / `.jsonl`。

指标定义（`app/intake/vision_eval.py`）：

- 字段匹配：city/days/budget/dates 精确匹配（规范化城市别名、数字、日期）；兴趣/约束先做
  「英文/长句 → 标准词表」规范化，再算集合 F1；
- 证据定位率：`evidence` 能在截图源文本中直接找到，或二元组覆盖率 ≥ 0.5；
- 幻觉率：截图中不存在的字段（V09 预算、V10 城市）被抽取出非空值的比例；
- 澄清正确性：`need_clarification` 与人工标签一致；
- 端到端：截图 → 规范化 request → G3 规划 → 8 类硬断言是否全过；同时跑同需求的文本基线对照。

结果（GLM-4V-Flash）：

| 指标 | 结果 |
|---|---|
| 字段 macro accuracy | 0.950 |
| 兴趣 F1 / 约束 F1 | 0.833 / 0.900 |
| 证据定位率 | 0.933 |
| 幻觉率 | 0.000 |
| 澄清判定正确率 | 1.000 |
| 端到端 G3 通过 | 9/10（文本基线 9/10） |

结论：V1 的价值是**输入便利性**；9/10 与文本基线持平，说明截图抽取没有引入额外不可行；
但样本小（10 张自造），不能外推为真实用户截图上的泛化结论。

## V2 输出（行程渲染）

matplotlib 离线路线图/日历 PNG，用于 README 与 demo（未实现，列为后续）。

## 结论

V1 打通了"截图 → 结构化 request → 同一套断言/求解器"的链路，并完成 10 张截图的量化评测；
当前定位是**输入便利性**，不改变主指标；真实截图泛化与多图/多字段冲突处理是后续工作。
