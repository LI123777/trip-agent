# 前端（Vue3 + Vite）

参考 `tutu-zzz/zhilv-yuntu` 的 iOS 风格页面结构重做，并针对本项目的数据模型做了增强。

## 页面结构

```text
App.vue（固定毛玻璃导航：规划 / 历史）
├── Home.vue      城市搜索（全国 372 城）+ 省份分组、偏好/约束 chips、预算、出发城市、
│                 同行人数、酒店档次与具体酒店选择（自动推荐/指定名称）、引擎（G3 / G2）、
│                 截图自动填表、补充说明、热门城市快捷入口；非本地城市提示首次在线拉取
├── Result.vue    概览 + 8 类硬断言 + 费用明细（门票/酒店/餐饮/市内交通/城际路费/合计 vs 预算 + 进度条）
│                 + 酒店卡（名称/星级/地址/电话/照片/同档备选）+ token 成本 + 天气
│                 + RAG 攻略引用（小红书来源 + 原文链接）
│                 + 地图（无 JS Key 降级点位列表）+ 每日行程 + Markdown 导出 + 再规划
└── History.vue   历史行程卡片：查看 / 删除 / 刷新
```

通用组件：`CheckList`、`CostPanel`、`WeatherPanel`、`GuideEvidence`、`DayPlanCard`、`AmapTripMap`、
`HotelPicker`、`HotelCard`、`ViolationBanner`；类型与 API 在 `src/types/index.ts`、`src/api/*`。

## 费用 / 酒店 / 小红书 UI

- **Home**：城市搜索 + 省份分组下拉（全国 372 城；本地 58 城标记，非本地城市提示首次生成会在线拉取数据）；
  酒店档次、出发城市、同行人数；**具体酒店选择**（自动推荐或按名称选，显示评分/距市中心/每晚价）；
  热门城市快捷 chips；提交时全屏加载遮罩。
- **Result**：
  - 费用卡：门票、酒店（具体名称）、餐饮、市内交通、城际路费（含起点/距离/方式）、合计、预算、余量 + 预算进度条；
  - 酒店卡：真实酒店名、档次标签、评分、距市中心、地址、电话、照片、同档备选；
  - 酒店/城际路费带**数据来源标签**：携程 API / MCP / 高德酒店名录 / 高德实时路径+估算 / 本地估算；
  - 攻略卡：每条显示「小红书」标签、笔记标题、相关度、原文链接；同一份攻略只展示一次；
  - 预算不足时 `honest_fail`：概览状态显示「诚实拒绝」，违规横幅说明固定费用；
  - 加载时显示骨架屏，避免空白页。
- 默认不配置 `VITE_AMAP_JS_KEY` 时地图降级为点位列表，不影响主流程。

## 与参考页面的差异 / 优化

| 参考页面 | 本项目 |
|---|---|
| ant-design-vue 消息组件 | 不引额外 UI 库，纯 CSS iOS 风格（包更小、构建快） |
| 目的地自由文本 | 58 城下拉（按省份分组，来自 `GET /cities`），避免生成不存在的城市 |
| 仅门票预算 | 全费用估算（门票+酒店+餐饮+市内交通+城际路费），酒店档次可选 |
| 攻略为自写语料 | 小红书公开笔记摘要 + 原文链接标签，结果页可点「原文」溯源 |
| 地图必须高德 JS Key | 有 Key 用高德地图，无 Key 自动降级为点位列表，不阻塞主流程 |
| 保存/编辑行程 | 后端已持久化，结果页直接导出 Markdown / 再规划一版 |
| 固定 3 tab（含结果） | 结果页由 trip_id 路由进入，可直接分享/刷新 `/result/{id}` |
| 无校验展示 | 结果页展示 8 类硬断言逐项结果（通过/失败原因） |

## 构建与联调

```powershell
cd frontend
npm install
npm run typecheck
npm run build
npm run preview -- --host 127.0.0.1 --port 4173   # /api 代理到 8000
```

已验证：`vue-tsc --noEmit` 通过；`vite build` 产出 `dist/`（CSS 10.9KB / JS 179KB，gzip 68KB）；
`vite preview` 下 `/`、`/history`、`/result/{id}` 均 200，`/api/cities`、`/api/trip/generate` 代理正常。

## 截图

- `backend/results/ui_home.png`：规划页（58 城、chips、截图入口、引擎选择）
- `backend/results/ui_result.png`：结果页（8/8 校验、预算、天气、RAG、地图、每日行程）
- `backend/results/ui_history.png`：历史页

## 已知限制

- 未做端到端浏览器自动化（本机用 headless Edge 截图验证）；表单校验以 HTML5 required/数字输入为主；
- 地图依赖 `VITE_AMAP_JS_KEY`（高德 Web JS API Key），未配置时显示点位列表降级；
- 移动端做了基础响应式（<768px 单列），未做 PWA/离线。
