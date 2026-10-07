# apps/web/src/features/learner

共享能力、用户自述、学习进度与个人历史。

JourneyViews.tsx 提供路线、节点索引、跨目标能力档案与当前目标历史。接收已有工作区和回调，不持有第二份业务数据。能力自述/检查筛选与搜索只改变展示；历史将学习事件和结构调整按日期统一倒序，回退仍调用原预览流程。

颜色与布局在 themes/shared/journey.css，主题采用共享组件。统计均来自实际演示记录，不代表完整掌握或认证。目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

`SelfReportDialog.tsx`与`self-report.css`由主工作台和高级管理共用；范围/说明/时间显式确认，自述与测评分开。JourneyViews的能力证据展开提供有效自述更正，历史标识旧范围已更正；记录其他学习不自动对齐节点。见学习自述与更正流程及ADR0015。

event-index.ts索引已筛选有效更正链的记录：账号完整evidenceKey、本地目标/节点/范围键保持原语义，不按标题转移证据。prerequisiteLabels批量建立边标签，仍保留各必需组与any/all/optional语义。
