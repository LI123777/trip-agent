# 前端（Vue3 + Vite）

UI 参考「智能旅行助手」示例图重做：紫罗兰渐变背景、白色圆角卡片、紫色卡片头、顶部横幅 + 三 Tab（规划/结果/历史）、
结果页左侧行程导航 + 右侧卡片网格。保留原有功能（酒店选择、费用明细、小红书攻略、地图降级、导出等）。

## 页面结构

```text
App.vue（紫色横幅：Trip Planner Demo / 智能旅行助手 / 规划·结果·历史）
├── Home.vue      省份 → 城市两级选择（先选省份，再出现城市；全国 372 城）、日期、预算、出发城市、人数、
│                 酒店档次与具体酒店、兴趣/约束 chips、截图导入、G3/G2 引擎、生成中遮罩
├── Result.vue    左侧吸顶行程导航（锚点 + 保存/历史/PDF/Markdown）
│                 + 右侧 12 栅格：
│                   行程概览（行程 ID/日期/地点/总结/旅行提示/8 类校验）
│                   预算明细（门票/酒店/餐饮/交通 + 预估总费用紫色条）
│                   景点地图（高德 JS Key 或 SVG 示意图）
│                   天气信息（未来 5 天竖向列表）
│                   攻略引用（本地攻略/小红书/通用）
                   Agent 过程时间线（plan/tool/校验失败/修复/guardrail）
│                   智能调整行程（范围/说明/让 Agent 修改，调用 /revise）
│                   每天花费（门票/餐饮/交通/住宿/当日合计表格，城际路费计入第 1 天）
│                   重点景点明细（每天精选 1 个，卡片）
│                   每日行程（主要景点/地址/餐饮/住宿/交通/备注，可展开）
└── History.vue   历史行程卡片：查看 / 单条删除 / 多选+全选批量删除 / 刷新
```

通用组件：`SideNav`、`CheckList`、`CostPanel`、`WeatherPanel`、`GuideEvidence`、`DayPlanCard`、
`AmapTripMap`、`HotelPicker`、`HotelCard`、`ViolationBanner`；类型与 API 在 `src/types/index.ts`、`src/api/*`。

## 视觉规范

- 主色：`#7a66df` / 渐变 `#8f7ee9 → #7763d9`；背景为多层淡紫 radial gradient；
- 卡片：白色、16px 圆角、轻紫阴影；卡片头为紫色渐变条（`--purple-card`）；
- 顶部横幅：紫色渐变、圆角 24px、居中标题、胶囊 Tab；
- 按钮：主按钮紫色渐变，次按钮淡紫底；导出 PDF 用浏览器打印（`window.print()` + print CSS），Markdown 走 `/trip/{id}/export.md`；
- 地图：配置 `VITE_AMAP_JS_KEY` 时真实高德地图；否则渲染带路线连线的 SVG 示意图（不再只是列表）；
- 美食展示：美食 POI 不计入「景点」——不进入主要景点、重点景点、地图与景点数；只在每日行程「餐饮建议」中展示名称与地址（仍参与偏好匹配/费用计算）；
- 景点图片：58 城非美食 POI 已补高德照片（覆盖率约 98.6%；重点景点大图、景点地图照片气泡、每日行程缩略图）；缺失照片时回退类别渐变/emoji；
- 响应式：≤1080px 结果页单列；≤640px 表格横向滚动、行程信息单列。

## 构建与联调

```powershell
cd frontend
npm install
npm run typecheck
npm run build
npm run preview -- --host 127.0.0.1 --port 4173   # /api 代理到 8000
```

已验证：`vue-tsc --noEmit` 通过；`vite build` 通过；`vite preview` 下 `/`、`/history`、`/result/{id}` 均 200，
`/api/cities`、`/api/hotels`、`/api/trip/generate`、`/api/weather` 代理正常。

## 截图

- `backend/results/ui_home.png`：规划页（紫色横幅、全国城市搜索、酒店选择）
- `backend/results/ui_result.png`：结果页（左侧导航 + 概览/预算/地图/天气/每天花费/重点景点/每日行程）
- `backend/results/ui_result_agent.png`：Agent 引擎结果（含 Agent 过程时间线与智能调整）
- `backend/results/ui_history.png`：历史页








