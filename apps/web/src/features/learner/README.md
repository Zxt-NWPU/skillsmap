# apps/web/src/features/learner

LearningStudio/useLearningStudio负责沙盘、冲刺与原作品；LearningInsights/useLearningInsights负责能力盲区和知识桥，insight-model保存节点轻量标签。样式在learning-studio.css/learning-insights.css/learning-discovery.css，四主题共用。读取均绑定账号/目标/工作稿，迟到响应不能覆盖当前页面。

学习足迹入口由App管理；LearningFootprints.tsx/footprint-model.ts/useLearningFootprints.ts与learning-footprints.css负责当前拥有者的只读图层、分页原记录、标签和主题。未开启不请求，不触发模型；权限/有效性以后端投影为准。详见学习足迹图层验收。

`learning-queue.ts`计算主工作台下一站：未核验掌握节点的必需先修拓扑顺序，组内any/all、可选及循环/悬空分开处理；Agent位置只在合法同层优先，不认证能力。由全量结构读取，不改变存储图或学习证据。


`LearnerPosition.tsx`展示服务器learner_state：领域当前位置、已知/未知维度、定位和继续交流入口；位置与查看节点独立，基础未知明确待了解。共享样式放themes/shared/controls.css；useLearningWorkspace仅在相同目标刷新期间保留已有概况，账号/目标切换清空。

共享能力、用户自述、学习进度与个人历史。

JourneyViews.tsx 提供路线、节点索引、跨目标能力档案与当前目标历史。接收已有工作区和回调，不持有第二份业务数据。能力自述/检查筛选与搜索只改变展示；历史将学习事件和结构调整按日期统一倒序，回退仍调用原预览流程。

颜色与布局在 themes/shared/journey.css，主题采用共享组件。统计均来自实际演示记录，不代表完整掌握或认证。目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

`SelfReportDialog.tsx`与`self-report.css`由主工作台和高级管理共用；范围/说明/时间显式确认，自述与测评分开。JourneyViews的能力证据展开提供有效自述更正，历史标识旧范围已更正；记录其他学习不自动对齐节点。见学习自述与更正流程及ADR0015。

event-index.ts索引已筛选有效更正链的记录：账号完整evidenceKey、本地目标/节点/范围键保持原语义，不按标题转移证据。prerequisiteLabels批量建立边标签，仍保留各必需组与any/all/optional语义。

2026-10-09：useLearningWorkspace.ts读取授权目标/节点的只读B账本、规划及资源排序。JourneyViews路线/能力使用同一事件截点结果，未对齐和自述不升级可信掌握；服务不可用展示错误或明确界面路线。历史另合并规则练习，局部本题通过不等于节点已掌握。

v0.12.1：SelfReportDialog的可选Agent目标引用只确定提议来源；账号调用record-learning同事务保存用户确认的自述和卡片完成。普通记录/更正沿用原接口，自述语义和更正历史不变，不授予可信能力。

自主主界面LearningWorkspace恢复agent_plan/agent_practices。JourneyViews路线按保存的模型steps呈现，历史保存原始作答及AI反馈；capability_notes只是AI对未核验记录的解读，不生成掌握状态。切Tab/刷新不会调用模型；stale安排保留参考。旧手动正式图与离线主题保留规则视图。

Web0.12.9：`AccountLibrary.tsx`和`account-library.css`承接账号个人记忆及对话管理，共用主题变量与atlas分屏几何；标签/文本搜索、删除、会话重命名/归档/恢复均调用真实版本化API。旧`JourneyViews`保留演示/高级学习档案兼容，主导航已替换；题目原文仍在会话中。
