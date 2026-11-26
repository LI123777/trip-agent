# RAG（Chroma + guide_search）

## 语料（58 城本地攻略）

- **范围**：本地攻略只覆盖原 58 个本地城市（`cities_local.json`）；全国其余城市不建本地攻略，检索回退通用指南。
- 来源 1（10 城）：`backend/data/xhs_notes.json` —— **小红书公开笔记的摘要整理 + 原文链接**
  （北京、成都、西安、杭州、青岛、厦门、长沙、大理、重庆、上海；不做正文抓取）。
- 来源 2（其余 48 城）：`scripts/build_local_guides.py` 用高德本地 POI 真实名称/评分/地址自动整理
  3 节攻略（必去景点/博物馆艺术/公园美食夜景），标注 `platform=本地数据`。
- `backend/data/guides/general.md`：通用指南（交通预约/天气备选/带老人亲子/预算节奏），所有城市可用。
- 生成：
  ```powershell
  python backend/scripts/import_xhs_guides.py    # 10 城小红书摘要
  python backend/scripts/build_local_guides.py   # 其余 48 城本地 POI 攻略
  python backend/scripts/ingest_guides.py
  ```
- 切块：按 `## ` 小节切分，自动过滤纯标题/免责声明头块与纯链接 `## 参考来源` 尾块，过长再按 ~320 字二次切分；去噪后当前为 **274 个高质量语义 chunk**（升级前未去噪为 391 块；覆盖 10 城小红书 + 48 城本地 + 通用指南）。
- 非本地城市（如开封）没有专属攻略，检索自动回退到「通用」指南，结果页不会空卡片。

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

## 检索管线（Query Rewrite + Okapi BM25 + 向量 + RRF + 双级缓存 Cross-Encoder Rerank）

`app/rag/query_rewrite.py` + `app/rag/retriever.py` + `app/rag/reranker.py` + `app/rag/knowledge_validation.py`：

1. **去噪声分块**（`app/rag/ingest.py`）：按 `## ` 小节切块时自动过滤纯标题/免责声明头块与纯链接 `## 参考来源` 尾块（溯源链接保留在 metadata），同时注入 `section` 小节名；
2. **版本化 Query Rewrite**（`app/rag/query_rewrite.py` + `data/guides/retrieval_rules.json`）：默认零延迟规则意图扩展（可选开启 `RAG_LLM_REWRITE=1` 走 LLM 改写，超时无感回退）；**仅在城市隔离查询下启用全局高频扩展词**，防止无 `city` 跨城检索时触发 Query Expansion Drift；
3. **Okapi BM25 内存倒排索引**（`k1=1.5, b=0.75`）：保留中文单字/二元组与英文词词频，按语料 IDF 与文档长度归一化打分，按文件签名缓存；
4. **向量召回**：query embedding (`bge-m3`) → Chroma `where={"city": ...}` 城市过滤 → top-2k（异步线程池，不阻塞事件循环）；
5. **RRF 排名融合**（`k=60`）：用倒数排名融合消除余弦分与 BM25 分的量纲失配；
6. **双级缓存 Cross-Encoder 精排**（`BAAI/bge-reranker-v2-m3`）：按 `sha256(model + query + candidate_ids)` 优先查 Redis（TTL 6h）+ 进程内 LRU（256 条）缓存精排分数，无 Key 或超时自动无感降级回 RRF；
7. **离线知识库一致性门禁**（`scripts/validate_knowledge_base.py`）：纳入 `pytest` 与 CI，自动校验全部攻略、`_meta.json`、`retrieval_rules.json` 与 `rag_eval_set.jsonl` 断言零漂移。
8. **通用回退与缓存**：城市无专属攻略自动回退「通用」指南；`GuideService` 使用确定性 SHA-256 缓存键。

## 检索消融评测与忠实度校验

- 评测集：`backend/data/requests/rag_eval_set.jsonl`（36 条：10 城小红书预约/路线/避坑 + 6 城本地 POI + 通用回退 + 跨城无过滤）；
- 评测脚本：`python backend/scripts/evaluate_rag.py`（离线对比 `legacy_lexical` vs `bm25`，配 Key 后加 `--all-online` 对比 `vector` / `hybrid_rrf` / `hybrid_rerank`），输出 `Top-1 / Recall@3 / Recall@5 / MRR@5 / NDCG@5 / 噪声率 / P50-P95 延迟` 到 `backend/results/rag_eval.md` 与 `.json`；
- 在线查询：`GET /eval/rag`；
- 攻略忠实度校验：`app/rag/faithfulness.py::evaluate_guide_grounding` 检测攻略覆盖率及“周一闭馆 vs 周一排博物馆”等避坑冲突。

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
- **36 题检索与 Rerank 缓存消融实测（`backend/results/rag_eval.md`，2026-11-26 在线实测）**：
  - `legacy_lexical`：Top-1 `1.000` / MRR@5 `1.000` / 综合噪声 `34.4%` / 跨城污染 `4.4%` / P50 `1.96ms`
  - `bm25`（去噪 + 规则改写 + Okapi BM25）：Top-1 `1.000` / MRR@5 `1.000` / 综合噪声 **`4.4%`（-30.0pp）** / 跨城污染 `4.4%` / P50 **`1.82ms`** / P95 **`4.25ms`**
  - `vector`（`BAAI/bge-m3`）：Top-1 `1.000` / 综合噪声 `5.0%` / 跨城污染 `5.0%` / P50 `266.04ms`
  - `hybrid_rrf`（`k=60`）：Top-1 `1.000` / 综合噪声 `4.4%` / 跨城污染 `4.4%` / P50 `245.70ms`
  - `hybrid_rerank`（冷精排）：Top-1 `1.000` / 综合噪声 `4.4%` / 跨城污染 `4.4%` / P50 `458.59ms` / P95 `588.64ms`
  - **`hybrid_rerank_cached`（双级缓存热命中）**：Top-1 `1.000` / 缓存命中 **`100%`** / **P50 `225.88ms`（-50.7%）** / **P95 `374.89ms`（-36.3%）**
- **工程权衡**：33 条城市过滤类查询跨城污染严格 `0.000`；双级 Rerank 缓存可抵消几乎全部精排网络开销，且通过离线一致性门禁保障规则与评测集零漂移。
- 端到端链路中，`engine=agent` 与 `engine=hybrid` 均可通过 `search_guides` 工具按需查询；`g2` / `g2c` 则在规划前自动注入 top-3 攻略提示（`planner-v2-rag`）。
  后续用 18 条检索评测（Top1 / MRR / 噪声率 / 延迟）+ 端到端 A/B（G2 vs G2+RAG）验证。
- 纪律：RAG 只提供"建议/提示"，最终可行性仍由 8 类断言 + CP-SAT 决定；攻略摘要不替代官方预约信息。
