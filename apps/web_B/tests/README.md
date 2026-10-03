# apps/web_B/tests

前端单元和组件测试；跨应用端到端测试放根 tests/e2e。

`skill-model.test.ts` 使用 Node 原生测试执行器，经 `tsx` 运行 TypeScript，覆盖三关系、多尺度、手动状态与自查独立、扩展/合并/退回保持证据、应用转实践目标、开放目标演示骨架和异常本地存储。

`frontend.e2e.mjs` 验证已启动的前端演示，包括节点资源、自述和自查独立、扩展/否决/撤回保留历史证据、搜索、自由目标编辑、本机档案隔离与刷新、路线、资源筛选、键盘焦点、390×844 移动界面与 WebGL 缺失时的 Canvas 2D 降级。脚本只创建隔离浏览器上下文，不读取或清理用户 Chrome 档案。

先在 `apps/web_B` 执行 `npm run dev`，再在另一个终端执行 `node tests/frontend.e2e.mjs`。默认连接 `http://127.0.0.1:4173`，使用 `C:/Program Files/Google/Chrome/Application/chrome.exe`；可分别通过 `SKILLSMAP_TEST_URL`、`SKILLSMAP_CHROME_PATH` 覆盖。截图写入被 Git 忽略的 `artifacts/figures/`。此脚本验证前端本地演示，不证明账号后端或真实 AI 已接入。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。
