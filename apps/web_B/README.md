# apps/web_B

SkillsMap 前端交互原型，采用 React、Vite、TypeScript、Three.js 与 Lucide 图标。粒子星系用于背景氛围，技能节点和三类关系由可操作的 HTML/SVG 层呈现。当前只实现前端，不需要启动 `apps/api` 或算法服务。

在此目录运行：

```powershell
npm install
npm run dev
```

默认预览地址为 [http://127.0.0.1:4173](http://127.0.0.1:4173)。端口被占用时会直接报错；以终端实际输出为准。`npm run build` 执行 TypeScript 检查并生成 `dist/`，`npm run preview` 在相同端口预览构建产物。`npm test` 执行 `tests/skill-model.test.ts` 等前端内部测试。

功能包括领域树与目标切换、多尺度地图、目标创建与标题/边界编辑、节点学习状态、类型/难度资源筛选、局部自查记录、扩展预览/接受/否决/退回、同领域树合并、应用分支转实践目标和本机档案。编辑目标保留现有图，自动重规划待真实 AI。示例来源为 `data/fixtures/skillsmap-demo.json`。自由目标生成待完善的演示骨架，AI 答复和自查反馈为本地确定性逻辑。

本机档案通过浏览器存储区分演示数据，属于原型体验；不是账号认证或安全隔离，不跨浏览器/设备同步。手动状态与自查记录独立保存，自查不会自动证明掌握。资源链接包含直接入口和注明的搜索入口，不把链接列出当作全文审阅结论。后端、真实模型和开放领域图生成尚未实现。

- `src/main.tsx`：应用挂载。
- `src/app/App.tsx`：页面、面板和演示流程。
- `src/features/skill-map/`：本地状态操作与独立粒子渲染。
- `src/styles/`：颜色等设计 tokens、响应式布局与动效。
- `public/`：favicon 等静态文件。

视觉提取、来源和当前需求对照见 [星系技能地图原型说明](../../docs/前端设计/星系技能地图原型说明.md) 与 [Design DNA](../../docs/前端设计/skillsmap-design-dna.json)。浏览器表现、测试结果及正式验收以实际执行记录为准。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。`skill-model.ts` 的类型仅供前端原型使用，正式跨工程契约仍应定义于 `packages/contracts`。
