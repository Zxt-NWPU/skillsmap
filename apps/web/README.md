# SkillsMap Web

React 19 + TypeScript + Vite + React Flow 的可运行前端原型 v0.4。浅绿透明水面地图、可展开导航、浮动节点详情，支持三类关系和多领域目标。当前全部 AI 行为为模拟；没有登录、业务后端或跨设备保存。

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
```

后三项需要先启动开发服务。脚本在独立无头浏览器上下文中使用合成模拟数据，不访问个人登录状态。默认 Windows Chrome；其他机器设置 `SKILLSMAP_BROWSER_PATH` 为 Chrome/Edge 可执行文件，`SKILLSMAP_TEST_URL` 可更换测试地址。结果与截图写入 `artifacts/reports/web-prototype`，不提交生成产物。

## 实现与边界

- `src/app/App.tsx`：目标澄清、地图、个人能力、资源、自查、答疑、历史、变更与导出流程。
- `src/features/skill-map`：内部图类型及模拟样例、技能节点、路径流光、水面效果。内部 camelCase 类型不是跨工程 API；未来契约放 `packages/contracts`。
- `src/shared/api/mock-service.ts`：延迟、超时、版本冲突、来源不足的模拟服务，后续真实 API 替换入口。
- `src/shared/lib/workspace-storage.ts`：浏览器保存及 JSON/Markdown 导出。
- `src/shared/components`：焦点管理弹窗和图标提示；`src/styles`：基础、水面和细节样式。

所有生成与自查都不是实际 AI 结论；资源为示例候选／检索入口，未逐项实时核验。图扩展须预览后接受；退回只改变结构，保留独立的学习事件。支持减少动效和列表替代地图。

构建对第三方包 use client 指令的警告不影响此纯客户端构建。验证结果与局限见 [前端原型验收记录](../../docs/测试验收/前端原型验收记录.md)。后续仍需拆分较大的 App、接入业务后端、身份与共享契约；不声称生产可用。

## v0.4 体验细节

概览/主题/知识点三级标签、选中关系优先展示、事件状态涟漪、新分支分批入场、搜索空态与可滚动手机底部详情。缩放跨层级前复用图数据；窄屏水纹采用160×100纹理与像素比上限1，桌面256×160与上限1.5；后台和减少动效停绘。详见 [地图体验优化](../../docs/前端设计/地图体验优化.md)。

JSON 导出包含 v0.2 contract_preview，转换器在 src/shared/api/contract-adapter.ts，类型由共享 Schema 生成；导出桥接仍明确 mock，不按标题自动对齐能力。账号空间另行发送业务 HTTP 请求。

## v0.5 账号空间

左侧导航「账号空间」接入 FastAPI/PostgreSQL：注册、登录、目标与边界确认、异步候选、接受/否决、学习自述、细分、手动补充、历史回退与视图保存。保持浅绿水面和技能节点，窄屏使用底部详情。数据真实保存，生成仍为 mock，旧浏览器记录不自动上传。

运行方式见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)；`npm run verify:server` 验证服务器流程。原免登录测试继续适用。当前浏览器仍不提供真实评分、服务器资源库和生产身份服务。
