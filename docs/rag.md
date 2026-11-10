# RAG（Chroma + guide_search）

## 语料（小红书来源）

- 来源：`backend/data/xhs_notes.json` —— **小红书公开笔记的摘要整理 + 原文链接**（不做正文抓取：登录/反爬/版权限制；
  链接可能失效，摘要用于检索与提示，版权归原作者）。
- 覆盖：北京、成都、西安、杭州、青岛、厦门、长沙、大理、重庆、上海 10 个热门城市；
  每城 3 节（预约避坑 / 交通路线 / 美食住宿）+ 参考来源链接。
- `backend/data/guides/general.md`：通用指南（交通预约/天气备选/带老人亲子/预算节奏），所有城市可用。
- 生成：`python backend/scripts/import_xhs_guides.py` → `data/guides/xhs_{city}.md`；
  `_meta.json` 记录每份攻略的 `platform / source_url / title`。
- 切块：按 `## ` 小节切分（每节一个主题），过长再按 ~320 字二次切分；当前 **55 个 chunk**
  （10 城 ×5 + 通用 5）。
- 新城市没有专属攻略时，检索自动回退到「通用」指南，结果页不会空卡片。

## 建索引

```powershell
conda activate trip-agent
cd D:\agent_program\trip-agent
python backend/scripts/import_xhs_guides.py
python backend/scripts/ingest_guides.py
```

- Embedding：SiliconFlow `BAAI/bge-m3`（OpenAI 兼容，1024 维；DeepSeek 无 embedding 接口）
- 向量库：Chroma PersistentClient，路径 `CHROMA_DIR`（默认 `backend/data/chroma`，已 gitignore）
- 重建方式：`ingest_guides.py` 通过 Chroma API 删除 collection 再写入（比删目录稳，Windows 下目录可能被进程锁住）

## 检索

`app/rag/retriever.py`：

1. **向量召回**：query embedding → Chroma `where={"city": ...}`（城市过滤）→ top-k*2
2. **词法召回**：中文按字 + 二元组 token 重叠打分（BM25-lite），作为向量不可用时的降级
3. **混合排序**：`score = 0.6 * vector_score + 0.4 * lexical_score`，按 chunk id 去重后取 top_k；
   城市无专属结果时自动用「通用」指南再检索一次
4. **缓存**：`GuideService` 走 Redis（`trip:guide:{city}:{hash}`，TTL 1h；Redis 不可用自动降级）

无 `EMBEDDING_API_KEY` 或无 Chroma 索引时，只走词法检索，API 不会 500。

## 示例

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/guides/search?q=北京 故宫 预约 避坑&city=北京'
```

返回的 `metadata` 里带小红书溯源信息：

```json
{
  "city": "北京",
  "source": "xhs_北京.md",
  "platform": "小红书",
  "title": "北京旅行归来，在小红书找团真的要小心",
  "source_url": "https://www.xiaohongshu.com/discovery/item/6909ae3e00000000050129cd"
}
```

前端结果页会显示「小红书」标签与「原文」链接；同一份攻略只展示一次（不同小节可能命中多个 chunk）。

## 与 Agent 的关系

- RAG 作为**独立检索服务 + 前端展示 + Agent planner 提示**三处使用：
  1. `GET /guides/search`（前端 Result 页展示"攻略引用"）
  2. `app/tools/guide_search.py`（工具层）
  3. **Agent 循环**：`run_agent` 每次规划前检索 top-3 攻略提示注入 planner prompt
     （`planner-v2-rag`），trace 里有 `rag` 节点，结果里有 `guide_hits`；RAG 失败不影响主流程。
- 实测（GLM-4-Flash，1 条北京 2 天请求）：`guide_hits=3`、status=success、latency≈21.6s、prompt tokens≈2008。
- **尚未做 A/B 评测**：主表（G0–G3）仍是未注入 RAG 的 `planner-v1` 旧结果；
  后续用 18 条检索评测（Top1 / MRR / 噪声率 / 延迟）+ 端到端 A/B（G2 vs G2+RAG）验证。
- 纪律：RAG 只提供"建议/提示"，最终可行性仍由 8 类断言 + CP-SAT 决定；攻略摘要不替代官方预约信息。
