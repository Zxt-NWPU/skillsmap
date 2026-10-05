# SkillsMap Web

React 19 + TypeScript + Vite + React Flow 的前端 v0.11.0。四种内置主题共用游戏天赋图的导航、目标、错落地图、详情和三个工作台页面布局，保留各自配色、节点及背景。AI 对话支持半屏和拖动调宽。免登录工作台保存在浏览器；登录后同一主工作台使用 FastAPI/PostgreSQL 的账号图、事件和视图，新增可恢复的目标澄清草稿与显式确认。生成支持 mock、B 离线适配及后端显式模型配置（候选仍待复核）；答疑新增后端固定 GLM 文本/识图与基础搜索入口（[说明](../../docs/部署运维/免费多模态AI与基础搜索接入.md)），未配置时明确显示模拟；正式测评未接入，本地自查仍为模拟。

## 运行

需要支持 Vite 8 的 Node.js（20.19+ 或 22.12+）及 npm。

```sh
cd apps/web
npm ci
npm run dev
```

打开 http://127.0.0.1:5173/ 。服务仅监听本机，端口被占用时直接报错。浏览器的本地学习记录不会上传；刷新保留记录，换浏览器不会共享。数据损坏时进入保护模式，避免覆盖原始内容。

## 验证

```sh
npm run build
npm run smoke
npm run verify:ui
npm run verify:experience
npm run verify:themes
npm run verify:journey
npm run verify:theme-agent
npm run verify:theme-extension
npm run verify:account-atlas
```

UI 验收需要先启动开发服务。脚本在独立无头浏览器上下文中使用合成模拟数据，不访问个人登录状态。默认 Windows Chrome；其他机器设置 `SKILLSMAP_BROWSER_PATH` 为 Chrome/Edge 可执行文件，`SKILLSMAP_TEST_URL` 可更换测试地址。结果与截图写入 `artifacts/reports/web-prototype`，不提交生成产物。

## 实现与边界

- `src/app/App.tsx`：目标澄清、地图、个人能力、资源、自查、答疑、历史、变更与导出流程。
- `src/features/skill-map`：内部图类型及模拟样例、技能节点、路径流光、水面效果。内部 camelCase 类型不是跨工程 API；未来契约放 `packages/contracts`。
- `src/shared/api/mock-service.ts`：延迟、超时、版本冲突、来源不足的模拟服务，后续真实 API 替换入口。
- `src/shared/lib/workspace-storage.ts`：浏览器保存及 JSON/Markdown 导出。
- `src/shared/components`：焦点管理弹窗和图标提示；`src/styles`：基础结构；正式皮肤放 `src/themes`。

免登录生成与自查仍为模拟；账号目标模型可显式配置，模型建议及图候选仍需用户确认/来源复核，不表示真实学习效果。资源为示例候选／检索入口，未逐项实时核验。图扩展须预览后接受；退回只改变结构，保留独立的学习事件。支持减少动效和列表替代地图。

构建对第三方包 use client 指令的警告不影响此纯客户端构建。验证结果与局限见 [前端原型验收记录](../../docs/测试验收/前端原型验收记录.md)。后续仍需拆分较大的 App、接入真实算法并完成生产身份与部署验收；账号空间已接入业务后端和共享契约，不声称生产可用。

## v0.4 体验细节

概览/主题/知识点三级标签、选中关系优先展示、事件状态涟漪、新分支分批入场、搜索空态与可滚动手机底部详情。缩放跨层级前复用图数据；窄屏水纹采用160×100纹理与像素比上限1，桌面256×160与上限1.5；后台和减少动效停绘。详见 [地图体验优化](../../docs/前端设计/地图体验优化.md)。

本地 JSON 导出包含 v0.2 contract_preview，转换器在 src/shared/api/contract-adapter.ts，类型由共享 Schema 生成；本地导出桥接明确 mock。账号模式直接使用原始 HTTP 契约导出与业务接口，不按标题自动对齐能力。

## v0.10 账号主工作台

v0.11 的“创建学习目标”使用 [目标澄清与确认流程](../../docs/前端设计/目标澄清与确认流程.md)：先自由描述、按需补充草稿、发送保存、核对确认稿，再生成候选。刷新从草稿列表恢复已发送交流；未发送输入不跨刷新保存。无模型时明确规则澄清，任意自然语言提取与真实模型质量需另验收。后台启动前迁移至0003。

顶部「账号空间」登录后，同一四主题主界面加载真实账号的图、路线展示、个人学习证据和历史。目标保存后显式确认结构化边界，候选先审阅再接受；学习自述和视图分别保存，扩展/回退不清除记录。本地演示不自动导入，可随时切回。原 ServerWorkspace 暂留为高级管理。真实测评、答疑、树合并及跨树能力转移未接入。详见 [账号主工作台接入](../../docs/前端设计/账号主工作台接入.md)。

## v0.5 账号空间

左侧导航「账号空间」接入 FastAPI/PostgreSQL：注册、登录、目标与边界确认、异步候选、接受/否决、学习自述、细分、手动补充、历史回退与视图保存。保持浅绿水面和技能节点，窄屏使用底部详情。数据真实保存，生成仍为 mock，旧浏览器记录不自动上传。

运行方式见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)；`npm run verify:server` 验证服务器流程。原免登录测试继续适用。当前浏览器仍不提供真实评分、服务器资源库和生产身份服务。

## v0.6 游戏天赋图与主题

正式页面采用游戏原型布局，保留原版菱形/圆形节点框，并接入全部既有功能。默认地图按先修、应用和组成关系错落展开，层级视图仍可选。ThemeProvider 提供 game/water/galaxy，主题及游戏/星空的显示坐标单独保存在 UI 偏好中，不修改学习事件。手机初次打开收起详情，点击节点使用底部面板。

下载 Game Icons 13 个 SVG、原生 Arwes frames/tools 和 Radix Tooltip，保存素材出处、哈希与许可，署名页 `/credits.html`。临时 React 18 原型仍在 temp 本地保留；正式项目不降级 React 19。详见 [游戏主题与多主题实现](../../docs/前端设计/游戏主题与多主题实现.md)。

## v0.7 工作台页面与主题开发

学习路线、个人能力和学习历史已改为共享游戏风格的阶段卡片、证据档案与日期时间线，并兼容浅绿/星空。筛选不改变学习数据；模拟检查仍非真实算法。

正式主题统一存储在 src/themes，使用 `npm run theme:add -- aurora "极光" galaxy` 创建，选择器自动注册。接入规范见 [主题开发与接入规范](../../docs/前端设计/主题开发与接入规范.md)。新增验收：`npm run verify:journey` 和 `npm run verify:theme-extension`；创建新主题后仍需人工检查所有页面、手机与减少动效。

## v0.8 粒子星系与 AI 分屏

成员 web_B 的真实 Three.js 渲染器以 cosmos 主题按需加载，继承游戏外壳并复用全部主应用业务；独立 web_B 保留。主界面主题选择器固定同一位置，左向右切换期间禁止操作，提供 API 降级和减少动效路径。

AI 面板默认半屏，支持拖动/键盘调宽、恢复半屏、独立滚动与 Enter 发送；宽度刷新保留，手机全宽。图及学习记录格式不变。该历史版本对话为模拟；当前新增显式后端图文与基础搜索入口。详见 [主题融合与Agent分屏](../../docs/前端设计/主题融合与Agent分屏.md)；专项命令 `npm run verify:theme-agent`。

## v0.9 统一布局

base 保留皮肤语义，新增 layout 独立选择 atlas/workbench；内置浅绿与知识星空显式选 atlas，生成器默认 atlas。公共外壳几何提取为 themes/shared/atlas.css，旧 game/atlas.css 只保留节点字体。四主题的导航、地图、搜索、详情、三个页面、AI 分屏和手机入口位置一致；背景和节点形状保持各自风格。

浅绿 atlas 的显示坐标/视口单独存入 skillsmap.ui.map-views.v1，旧浏览器业务 position/viewport/water-v1 不迁移、不覆盖。首次显示自动适配，可重新调整。`verify:ui` 更新为六组跨主题几何及旧数据保护检查；工程选择见 [ADR 0008](../../docs/架构设计/decisions/0008-shared-atlas-layout.md)。
