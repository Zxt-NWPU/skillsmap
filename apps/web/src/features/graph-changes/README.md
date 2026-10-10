# apps/web/src/features/graph-changes

账号候选变更的共用审阅；正式接受/否决沿用业务后端事务。

- candidate-review.ts：按操作顺序计算只读净变化、版本门槛、学习历史影响和来源链接。
- CandidateReview.tsx：变更清单、同坐标局部地图、学习记录、来源与复核。
- candidate-review.css：共用几何和四主题变量；手机单列，局部图最多60节点。

不修改图、事件、能力或B算法。前端投影不是完整图校验或独立复核。免登录演示原预览保留。

见[流程](../../../../../docs/前端设计/候选变更审阅流程.md)、[验收](../../../../../docs/测试验收/候选变更审阅验收.md)及[目录规范](../../../../../docs/开发协作/项目结构与命名规范.md)。

v0.11.10可选独立复核摘要与非mock发布门槛；仅semantic:passed不够，须绑定有效。签名及材料私有，服务端重新验证才授权。

2026-10-09：HumanReviewPanel使用真实人工包与决定提交接口，仅can_review任命账号可用。逐条决定无默认支持，源码码点/目标base图路径引用由服务器校验；提交只保存审核，接受仍单独校验。pending的binding_valid可以为true，但authorized_for_publication=false。
