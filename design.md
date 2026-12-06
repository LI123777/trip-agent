# 智旅云图（Trip Agent）视觉与交互设计规范 (`design.md`)

> **使用声明（强制遵循）**：本文件是 `trip-agent` 前端项目的唯一视觉与 UI 设计基准。以后每新增或重构任意页面、弹窗、卡片或业务组件，**必须先通读本文档**，严格复用 `frontend/src/styles/design-system.css` 中定义的 CSS Design Tokens 与基础组件类，**严禁在组件内硬编码孤立色值、随意修改圆角/阴影层级或破坏双主题一致性**。

---

## 0. 设计定位与双主题体系

本系统采用 **“极简画廊 × 深空氛围”双主题架构**，融合两套高级产品视觉语言，并通过根元素属性 `data-theme="light" | "dark"`（持久化于 `localStorage['trip_agent_theme']`）在顶部导航栏一键无缝切换：

| 主题模式 | 视觉灵感来源 | 核心气质 | 典型特征 |
| --- | --- | --- | --- |
| **Light（浅色极简，默认）** | 现代 SaaS 极简编辑画廊风 | 澄净、克制、高秩序、强呼吸感 | 纯白 `#FFFFFF` 与极浅灰 `#F7F7F9` 交替画布；克制的高饱和电光紫 `#5B18D6` 仅用于核心主按钮与焦点高亮；利落无衬线大标题；`1px` 极细边框 + 轻柔漫反射阴影；底部深炭黑 `#18181B` 高对比多列页脚。 |
| **Dark（深空氛围）** | 前沿 AI 旗舰暗黑美学 | 深邃、沉静、艺术感、光影层次 | 深黑曜石 `#141414` 画布 + 暗炭灰 `#1B1B1F` 容器；**高对比衬线展示标题（Editorial Serif）**搭配极简无衬线正文；暮蓝/晴空/暖霞氛围渐变画框包裹通透玻璃卡片；纯白高对比胶囊主按钮 + 半透明暗色玻璃次按钮；底部蓝色地平线极光光晕。 |

**核心去噪原则**（对比旧版 UI 迭代重点）：
1. **彻底取消紫色大色块头栏**：禁止再使用满屏浅紫渐变背景、紫色大圆角顶部 Banner 或每个卡片顶部贴满深紫渐变标题条。
2. **颜色克制**：品牌主色只作用于主行动按钮（CTA）、选中态边框、关键数值与活动指示器；大面积空间让位给中性色与留白。
3. **留白即层级**：优先通过间距、字号/字重对比和 `1px` 极细描边建立信息层级，而不是堆砌彩色色块与厚重阴影。

---

## 1. 配色规范（Color System）

所有颜色必须通过 `:root` / `[data-theme="dark"]` 中的 CSS 变量引用。

### 1.1 主色与强调色（Brand & Accent）

| 语义角色 | CSS 变量 | Light 模式色值 | Dark 模式色值 | 使用场景 |
| --- | --- | --- | --- | --- |
| 品牌主色（Primary） | `--color-primary` | `#5B18D6` | `#FFFFFF` | 主按钮背景、最强视觉焦点 |
| 主色悬停（Primary Hover） | `--color-primary-hover` | `#4A12B3` | `#E8E8ED` | 主按钮 Hover 态 |
| 主色上的文字（On Primary） | `--color-on-primary` | `#FFFFFF` | `#141414` | 主按钮内文字与图标 |
| 品牌点缀色（Accent） | `--color-accent` | `#5B18D6` | `#8F82FF` | 链接、激活态指示、重点数据、选中框 |
| 品牌浅底（Accent Soft） | `--color-accent-soft` | `#F3EEFF` | `rgba(143, 130, 255, 0.14)` | 选中态标签底色、轻提示背景 |
| 品牌弱描边（Accent Border） | `--color-accent-border` | `#DDD0FF` | `rgba(143, 130, 255, 0.34)` | 选中态卡片/Chip 边框 |
| 次主色（Secondary Ink Btn） | `--color-secondary-btn` | `#18181B` | `rgba(255, 255, 255, 0.08)` | 导航次 CTA、次级深色按钮 |
| 次主色悬停 | `--color-secondary-btn-hover` | `#2E2E35` | `rgba(255, 255, 255, 0.14)` | 次级按钮 Hover 态 |

### 1.2 背景色层级（Background & Surfaces）

| 层级角色 | CSS 变量 | Light 模式色值 | Dark 模式色值 | 使用场景 |
| --- | --- | --- | --- | --- |
| 页面主画布 | `--bg-canvas` | `#FFFFFF` | `#141414` | `body` 底层主画布 |
| 交替区块底色 | `--bg-subtle` | `#F7F7F9` | `#1A1A1E` | 特性分块、次级模块底色、表单内嵌块 |
| 标准卡片表面 | `--bg-surface` | `#FFFFFF` | `#1C1C20` | 主业务卡片、表单容器、数据面板 |
| 悬停/高亮表面 | `--bg-surface-hover` | `#FAFAFC` | `#232329` | 卡片/列表项/菜单项 Hover 态 |
| 输入控件表面 | `--bg-input` | `#FFFFFF` | `#16161A` | `input` / `select` / `textarea` 背景 |
| 顶栏磨砂表面 | `--bg-nav` | `rgba(255, 255, 255, 0.86)` | `rgba(20, 20, 20, 0.82)` | 吸顶导航栏 + `backdrop-filter: blur(16px)` |
| 浮层/弹窗遮罩 | `--bg-overlay` | `rgba(17, 17, 22, 0.42)` | `rgba(0, 0, 0, 0.68)` | Loading / Stream 模态遮罩 |
| 页脚表面 | `--bg-footer` | `#18181B` | `#0E0E11` | 底部全局页脚（Light 保持深炭黑高对比） |

### 1.3 文字颜色（Typography Colors）

| 语义角色 | CSS 变量 | Light 模式色值 | Dark 模式色值 | 对比度说明 |
| --- | --- | --- | --- | --- |
| 主文字（标题/正文核心） | `--text-primary` | `#141416` | `#F5F5F7` | AAA 级清晰对比 |
| 次文字（正文/描述） | `--text-secondary` | `#4B4B55` | `#B4B4C0` | 正文段落、表单值、说明 |
| 弱文字（辅助/Meta） | `--text-muted` | `#71717E` | `#7C7C8A` | 时间戳、标签说明、单位、Eyebrow |
| 占位文字（Placeholder） | `--text-placeholder` | `#9E9EAC` | `#5E5E6C` | 输入框占位提示 |
| 反白主文字（页脚/渐变内） | `--text-inverse` | `#FFFFFF` | `#FFFFFF` | 深色页脚与氛围渐变容器内文字 |
| 反白次文字 | `--text-inverse-muted` | `rgba(255, 255, 255, 0.68)` | `rgba(255, 255, 255, 0.72)` | 深色页脚链接与副说明 |

### 1.4 边框与分割线（Borders & Focus）

| 语义角色 | CSS 变量 | Light 模式色值 | Dark 模式色值 |
| --- | --- | --- | --- |
| 极细分割线 | `--border-subtle` | `#EFEFF3` | `rgba(255, 255, 255, 0.06)` |
| 标准边框 | `--border-default` | `#E4E4EA` | `rgba(255, 255, 255, 0.10)` |
| 强调/悬停边框 | `--border-strong` | `#CFCFD9` | `rgba(255, 255, 255, 0.20)` |
| 焦点外发光环 | `--focus-ring` | `0 0 0 3px rgba(91, 24, 214, 0.16)` | `0 0 0 3px rgba(143, 130, 255, 0.28)` |

### 1.5 语义状态色（Semantic Status）

| 状态 | 背景变量 | 文字变量 | Light（底 / 字） | Dark（底 / 字） |
| --- | --- | --- | --- | --- |
| Success（可行/通过） | `--status-success-bg` | `--status-success-text` | `#ECFDF3` / `#15803D` | `rgba(34, 197, 94, 0.15)` / `#4ADE80` |
| Warning（部分/提示） | `--status-warning-bg` | `--status-warning-text` | `#FFFBEB` / `#B45309` | `rgba(245, 158, 11, 0.15)` / `#FBBF24` |
| Danger（错误/删除） | `--status-danger-bg` | `--status-danger-text` | `#FEF2F2` / `#DC2626` | `rgba(239, 68, 68, 0.16)` / `#F87171` |
| Info（时间/标签） | `--status-info-bg` | `--status-info-text` | `#EFF6FF` / `#1D4ED8` | `rgba(96, 165, 250, 0.16)` / `#93C5FD` |

### 1.6 氛围渐变色板（Atmospheric Showcase Gradients）

取自暗黑参考图的标志性光影渐变，在 Dark 模式下作为焦点展示画框，在 Light 模式下以更柔和低饱和或高对比焦点卡形式克制呈现：

| 变量名 | 色值定义 | 典型用途 |
| --- | --- | --- |
| `--grad-dusk` | `linear-gradient(155deg, #16214A 0%, #2D4873 48%, #737794 100%)` | 预算总计高亮卡、焦点横幅、核心视觉容器 |
| `--grad-sky` | `linear-gradient(155deg, #3C6394 0%, #6D93BD 52%, #B5C8DC 100%)` | 目的地聚焦外框（Dark 氛围画框） |
| `--grad-horizon` | `linear-gradient(155deg, #334263 0%, #756F86 55%, #C99874 100%)` | 行程结果页头部氛围条 / 重点景点无图兜底 |
| `--grad-aurora` | `radial-gradient(62% 72% at 50% 100%, rgba(125, 185, 232, 0.34) 0%, rgba(36, 72, 145, 0.24) 42%, rgba(20, 20, 20, 0) 76%)` | Dark 模式底部 CTA 与页脚衔接处的地平线光晕 |

---

## 2. 字体规范（Typography）

### 2.1 字族栈（Font Families）

| 变量名 | Light 模式 | Dark 模式 | 适用范围 |
| --- | --- | --- | --- |
| `--font-display` | `"Plus Jakarta Sans", "Inter", "PingFang SC", "Noto Sans SC", "Microsoft YaHei", sans-serif` | `"Instrument Serif", "Newsreader", "Noto Serif SC", "Songti SC", "STSong", Georgia, serif` | 页面主大标题（Display / Hero H1 / Editorial Statement） |
| `--font-sans` | `"Inter", -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif` | `"Inter", -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif` | 所有正文、表单、按钮、卡片标题、导航与数据说明 |
| `--font-mono` | `"JetBrains Mono", "SFMono-Regular", Consolas, monospace` | `"JetBrains Mono", "SFMono-Regular", Consolas, monospace` | 行程 ID、耗时毫秒、坐标、时间段（配合 `font-variant-numeric: tabular-nums`） |

> **字体加载策略**：`index.html` 通过非阻塞 `<link>` 预连接加载 `Inter`、`Plus Jakarta Sans` 与 `Instrument Serif`，在中文字体与离线网络环境下优雅回退至 `PingFang SC` / `Songti SC` / `Microsoft YaHei`，绝不阻塞首屏渲染。

### 2.2 字号、字重与行高阶梯

| 级别 | CSS 变量 | 字号（Desktop / Mobile） | 字重（Light / Dark） | 行高 | 字距 | 适用场景 |
| --- | --- | --- | --- | --- | --- | --- |
| **Display Hero** | `--text-display` | `48px` (`3rem`) / `32px` | `700` / `400`（衬线体） | `1.12` | `-0.03em` / `-0.015em` | 首页 Hero 主标题、结果页城市主标题 |
| **Page H1** | `--text-h1` | `34px` (`2.125rem`) / `26px` | `700` / `400`（衬线体） | `1.20` | `-0.025em` | 历史页大标题、区块大标题 |
| **Section H2** | `--text-h2` | `22px` (`1.375rem`) / `19px` | `650` / `600` | `1.30` | `-0.015em` | 规划分步标题、能力特性区块标题 |
| **Card Title H3** | `--text-h3` | `16px` (`1rem`) | `600` | `1.40` | `-0.01em` | 业务卡片头部标题、景点名、酒店名 |
| **Body Large** | `--text-body-lg` | `16px` (`1rem`) | `400` | `1.65` | `0` | Hero 副标题、重要导语 |
| **Body Default** | `--text-body` | `14px` (`0.875rem`) | `400` | `1.65` | `0` | 表单输入值、正文段落、表格与列表项 |
| **Caption / Meta** | `--text-caption` | `12px` (`0.75rem`) | `500` | `1.50` | `0.01em` | 表单 Label、时间、评分、辅助说明 |
| **Eyebrow** | `--text-eyebrow` | `11px` (`0.6875rem`) | `600` | `1.30` | `0.10em` | 卡片/区块顶部大写引导标签（如 `01 · DESTINATION`） |

---

## 3. 间距、留白与布局规范（Spacing & Layout）

### 3.1 8px 基准间距阶梯

| Token | 数值 | 典型用途 |
| --- | --- | --- |
| `--space-1` | `4px` | 图标与文字微距、行内紧贴元素 |
| `--space-2` | `8px` | 标签组间距（Chip Gap）、按钮组间距 |
| `--space-3` | `12px` | 表单字段上下微距、小卡片内部元素间距 |
| `--space-4` | `16px` | 表单列间距、卡片内中等区块间隔 |
| `--space-5` | `20px` | 结果页栅格间距（Grid Gap）、移动端卡片内边距 |
| `--space-6` | `24px` | 标准卡片内边距（Desktop）、模块内主分隔 |
| `--space-8` | `32px` | 大卡片内边距、区块间基础呼吸留白 |
| `--space-12` | `48px` | 页面大区块（Section）之间的垂直留白 |
| `--space-16` | `64px` | Hero 区上下呼吸感留白、页脚上方留白 |

### 3.2 容器宽度与断点

| 容器类型 | 最大宽度 | 水平内边距 | 适用页面 |
| --- | --- | --- | --- |
| 导航栏与全局内容壳 | `1240px` | `24px`（移动端 `16px`） | `App.vue` 全局顶栏、结果页、页脚 |
| 聚焦表单流容器 | `960px` | `0`（承接主壳内边距） | `Home.vue` 首页规划主流程 |
| 历史列表容器 | `1120px` | `0`（承接主壳内边距） | `History.vue` 历史记录页 |

**响应式断点**：
- `<= 1080px`：结果页侧边目录改为顶部横向粘性条，12 列网格收敛为单列。
- `<= 900px`：4 列输入网格收敛为 2 列；特性 3 列矩阵收敛为单列/2 列。
- `<= 768px`：所有多列表单收敛为 1 列；导航链接紧凑排版；Display 标题缩放至 `32px`。

### 3.3 排版组织原则
- **视觉重心居中 + 内容左对齐**：Hero 引导区与提交 CTA 居中排版（呼应图 1 / 图 2 的杂志封面节奏），表单与数据报告内部严格左对齐以保证扫视效率。
- **单卡单一主题**：每个业务卡片有明确的 `Eyebrow` + `Title` + 右侧辅助元信息，内部子分区用 `1px solid var(--border-subtle)` 或 `16px–24px` 留白隔开。

---

## 4. 组件样式规范（Components）

### 4.1 顶部吸顶导航栏（Navbar）
- **高度**：`64px`，`position: sticky; top: 0; z-index: 100`。
- **背景与边框**：`background: var(--bg-nav); backdrop-filter: blur(16px); border-bottom: 1px solid var(--border-subtle);`（无厚重投影）。
- **三段式结构**：
  - 左：品牌几何图标（`28×28px`，`border-radius: 8px`）+ 品牌名 `智旅云图`（`15px / 700`）
  - 中：极简文本/胶囊导航项（`规划` / `结果` / `历史`），当前页高亮底部微点或轻底胶囊
  - 右：主题切换按钮（Light / Dark 图标+文字胶囊）+ 快速主操作按钮（在结果/历史页提供“新建规划”直达）

### 4.2 按钮系统（Buttons）

| 变体 | 类名 | 圆角（Light / Dark） | 尺寸（默认 / sm / lg） | 视觉样式（Light vs Dark） |
| --- | --- | --- | --- | --- |
| **Primary（主操作）** | `.btn--primary` | `8px` / `999px` | `40px` / `32px` / `48px` | Light：`#5B18D6` 底 + 白字，微阴影 `0 1px 2px rgba(91,24,214,0.22)`；Dark：`#FFFFFF` 底 + `#141414` 深字，极高对比旗舰感 |
| **Secondary（次主操作）** | `.btn--secondary` | `8px` / `999px` | 同上 | Light：`#18181B` 深炭黑底 + 白字；Dark：`rgba(255,255,255,0.08)` 磨砂底 + `1px solid rgba(255,255,255,0.16)` + 白字 |
| **Ghost（轻量按钮）** | `.btn--ghost` | `8px` / `999px` | 同上 | 透明或极浅 Surface 底 + `1px solid var(--border-default)` + 主文字；Hover 切换 `--bg-surface-hover` |
| **Danger（删除/警示）** | `.btn--danger` | `8px` / `999px` | 同上 | `--status-danger-bg` 底 + `--status-danger-text` 字 + 细红框 |

交互规范：所有按钮统一 `transition: all 0.18s cubic-bezier(0.22, 1, 0.36, 1)`，点击微缩放 `scale(0.98)`，禁用态 `opacity: 0.42; cursor: not-allowed`。

### 4.3 卡片系统（Cards & Surfaces）

| 变体 | 类名 | 圆角 | 边框 | 阴影（Light / Dark） | 内边距 |
| --- | --- | --- | --- | --- | --- |
| **标准业务卡片** | `.ios-card` / `.ui-card` | `16px`（Dark `20px`） | `1px solid var(--border-default)` | Light：`0 1px 2px rgba(16,16,24,0.03), 0 8px 24px rgba(16,16,24,0.04)`；Dark：`0 12px 36px rgba(0,0,0,0.34)` | `24px`（移动端 `18px`） |
| **卡片头栏** | `.ios-card__header` | 无独立背景色块 | 底部 `1px solid var(--border-subtle)` | 无 | `0 0 16px` + `margin-bottom: 20px`（左标题/Eyebrow，右状态或副标签） |
| **氛围渐变画框** | `.atmosphere-frame` | `22px` | `1px solid rgba(255,255,255,0.14)` | `0 18px 48px rgba(0,0,0,0.18)` | `16px–20px`（外层渐变底，内层嵌套通透卡片） |
| **次级嵌套信息块** | `.sub-panel` | `12px` | `1px solid var(--border-subtle)` | 无 | `14px 16px`，背景 `--bg-subtle` |

### 4.4 表单控件（Inputs / Selects / Textareas）
- **高度**：单行控件固定 `42px`；圆角 `10px`；内边距 `0 14px`（`textarea` 为 `12px 14px`）。
- **默认态**：`background: var(--bg-input); border: 1px solid var(--border-default); color: var(--text-primary); font-size: 14px;`。
- **Hover 态**：`border-color: var(--border-strong);`。
- **Focus 态**：`border-color: var(--color-accent); box-shadow: var(--focus-ring); outline: none;`。
- **Label**：`12px`，`font-weight: 500`，`color: var(--text-secondary)`，`margin-bottom: 6px`。

### 4.5 筛选标签（Chips）与状态胶囊（Status Pills）
- **Chips**：全胶囊 `border-radius: 999px`，内边距 `7px 15px`，`font-size: 13px`，默认 `var(--bg-surface)` + `1px solid var(--border-default)`；激活态 Light 为 `#18181B` 深炭黑底白字（或 `--color-accent-soft` + 紫框，表单多选用电光紫 `#5B18D6` 底白字），Dark 为 `#FFFFFF` 纯白底黑字。
- **Status Pills**：`border-radius: 999px`，内边距 `4px 10px`，`font-size: 12px`，`font-weight: 600`，使用 §1.5 语义状态变量，严禁自造高饱和霓虹色。

### 4.6 数据表格、粘性侧栏与页脚
- **数据表格**：无外框竖线，仅保留水平 `1px solid var(--border-subtle)`；表头 `--bg-subtle` + `12px / 600 / var(--text-muted)`；数字列统一 `font-variant-numeric: tabular-nums`；合计行使用加粗主文字与 `--bg-subtle` 底色。
- **粘性侧栏（`SideNav`）**：宽 `224px`，`top: 84px`，透明极简导航项，Hover 轻底高亮，底部操作按钮组上下留白 `14px`。
- **全局页脚（`AppFooter`）**：
  - Light 模式：深炭黑 `#18181B` 通栏背景，顶部留白 `64px`，4 列精炼布局（品牌与定位、核心能力、引擎模式、使用说明），反白层级清晰。
  - Dark 模式：页脚上方叠加 `--grad-aurora` 柔和蓝色地平线光晕过渡至 `#0E0E11` 极简深底。

---

## 5. 核心页面排版结构

1. **首页规划页（`/` - `Home.vue`）**
   - **Editorial Hero**：居中小胶囊（技术定位） → Display 大标题 → 简明副标题 → 热门城市极简快选条。
   - **主规划工作台（960px 聚焦流）**：
     - `01 · DESTINATION` 目的地与日期（外层可配轻氛围画框，内层 4 列清晰网格 + 实时天数胶囊）
     - `02 · PREFERENCES` 预算、同行、引擎、住宿与偏好标签（清晰分组分隔，无堆叠感）
     - `03 · MULTIMODAL & NOTES` 双栏排布（左：上传聊天截图自动填表；右：自然语言补充说明）
   - **提交聚焦区**：居中大型主按钮（`48px` 高）+ 简明错误反馈区。
   - **引擎能力 3 列展示区**：参考图 1 三列无框卡片节奏，精炼呈现 `CP-SAT 精确排程`、`混合 RAG 攻略溯源`、`Agent 流式修订与 Diff`。
2. **行程结果页（`/result/:id` - `Result.vue`）**
   - **Editorial Report Header**：通栏报告头（返回面包屑 + 城市 Display 大标题 + 日期/ID/状态胶囊 + 4 项核心 KPI 指标条）。
   - **左侧粘性目录（`224px`） + 右侧 12 列清晰网格（Gap `20px`）**：概览(7) + 预算(5) → 多轮 Diff(12) → 地图(7) + 天气(5) → 攻略参考(12) → Agent 过程(12) → 智能调整(12) → 每日花费(12) → 重点景点画廊(12) → 每日折叠行程(12)。
3. **历史行程页（`/history` - `History.vue`）**
   - **Editorial Header**：大标题 + 轻量统计指标（总行程 / 覆盖城市 / 可行行程）+ 刷新按钮。
   - **批量管理条** + **3 列大呼吸感卡片网格**（`gap: 20px`，选中态使用 `--color-accent-border` + 微阴影高亮）。

---

## 6. 后续开发强制检查清单（Design Governance）

每当你新增一个页面或组件时，提交前必须核对：
- [ ] 已优先阅读本 `design.md`，未偏离配色、字号、圆角、留白与布局原则。
- [ ] 所有颜色均引用 `frontend/src/styles/design-system.css` 中的 CSS 变量，**0 处孤立硬编码浅色/深色值**（除特定写真遮罩外）。
- [ ] 已在 **Light 模式** 与 **Dark 模式** 下分别目视检查对比度、边框可见性、输入控件可读性与按钮层级。
- [ ] 卡片不使用厚重彩色头栏；间距严格遵循 8px 阶梯；数值/金额/时间均启用 `tabular-nums`。
- [ ] 已通过 `npm run typecheck` 与 `npm run build` 零错误验证。
