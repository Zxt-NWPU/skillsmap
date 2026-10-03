# apps/web/tests

前端单元和组件测试；跨应用端到端测试放根 tests/e2e。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

smoke.mjs 运行20项模拟学习流程；refinements.mjs 运行6项界面检查；inspect.mjs 生成独立浏览器截图。先启动开发服务，结果存 artifacts/reports/web-prototype。

experience.mjs（npm run verify:experience）验证多尺度显示、空搜索恢复、状态真实性、分支入场、手机面板命中与滚动、运行中减少动效，共7项。

themes.mjs 覆盖三主题切换、学习事件与图一致性、偏好刷新、手机布局和账号空间共享主题。水面专属检查显式选择 water，业务流程默认验证 game。

v0.7：journey.mjs 验证路线节点、能力聚合/筛选/搜索、统一时间线、返回画布、多主题和手机；theme-extension.mjs 验证成员新增目录的自动注册、覆盖保护、偏好及移除回退，结束清理已知合成文件。
