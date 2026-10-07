# tests/performance

跨工程性能验收入口。本轮Web测量与可复用合成fixture保留apps/web/tests，复用其Playwright依赖，不复制另一套测试。

在apps/web运行`npm run measure:map-performance`（需Vite5173），可设置SKILLSMAP_PERF_LABEL选择输出名；必须单独测量，基线与优化版需分别在对应代码运行。100/500/1000/3000节点布局及100/500/1000浏览器指标写忽略的artifacts/reports/map-performance-20261006，正式结果见[验收](../../docs/测试验收/大图性能与显示验收.md)。

`npm run verify:map-rendering`验证分支/搜索/设置/四主题/完整导出，HTTP全拦截，不写实际账号或调用模型。它不使用计时阈值，不能把不稳定本机时间当自动测试判定或真实设备帧率。

目录规则见[项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md)。
