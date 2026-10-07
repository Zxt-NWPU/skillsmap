# apps/web/src/shared/hooks

跨模块复用的前端 hooks。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

useThemeView：按主题与稳定目标 ID 保存本地显示坐标/视口；不改学习事件、图关系或服务器契约。

useAgentSplit：保存 skillsmap.ui.agent-split.v1 的 UI 宽度比例，默认半屏，响应窗口变化及尺寸边界。存储不可用时继续运行；不读取/写入业务数据或对话。

useMapPerformance：UI偏好skillsmap.ui.map-performance.v1，同浏览器主/高级同步；自动参考图大小、窗口/设备提示，减少动效或隐藏暂停装饰。不读写业务图/记录，存储不可用保留内存设置。
