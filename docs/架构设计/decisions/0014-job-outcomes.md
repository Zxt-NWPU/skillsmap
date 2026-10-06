# ADR 0014：候选保存、骨架降级与服务失败

日期：2026-10-06。状态：工作区已实现，未提交/推送。对应 REQ-003/021；Web v0.11.2、契约 v0.2.6。

## 问题

B 的初始生成方法在 provider 传输异常时返回目标骨架。队列过去保存为 succeeded、error=null，虽然候选警告和 pending 发布限制正确，页面仍拿不到限流原因和 retryable。扩展失败还可能被统一转换成 SOURCE_INSUFFICIENT，丢失具体模型错误。

## 决定

公开 Job 增加终态 degraded。succeeded 表示候选已保存，不代表知识正确；degraded 必须同时包含 result_patch_id、脱敏 ApiError 和候选 warnings；failed 必须有 error 且 result_patch_id=null。数据库 status 已为字符串列，无新增迁移；旧 succeeded 历史不追改。

A 的 ContractJSONProvider 保存本轮安全错误，MemberBAlgorithmAdapter 识别无 provider 或生成调用失败后的初始骨架，将错误交给队列。B 的候选生成和复核方法不修改。不通过比较中文警告、节点数量、source_missing 或 pending 判断降级：合法的模型候选也可能只有一个节点或来源不足。

固定 GLM 的限流、超时、鉴权、额度错误保留 A 已定义的 code/retryable。未知 provider 异常使用通用脱敏说明，不返回异常原文、地址、密钥或原始响应。本地 member_b_model 的通用传输错误无法推断具体 HTTP 429，不伪造细分类别。结构纠错耗尽后失败，不保存伪有效候选；搜索等生成之前失败也保持 failed。

主工作台轮询和快速完成路径均识别 degraded，保留预览。四主题和高级账号管理使用公共 JobOutcome。刷新后从已授权 jobs/patches 恢复原因；用户点击重新生成使用现有生成接口和新幂等键，形成新任务，原任务与候选保留。传输响应丢失仍复用原幂等键，不能把它和已完成任务的新尝试混为一类。初始生成提供快捷重试；扩展失败沿用节点细分入口，暂不新增服务端自动重试、retry 接口或队列取消。

候选保存与正式接受始终分开。pending 骨架和 pending 模型候选都不能发布。图版本、学习事件和能力证明不因失败/重试变化，旧图接受仍检查版本。

## 验证与限制

见 [验收](../../测试验收/图任务降级与失败恢复验收.md)。HTTP 使用一次性 SQLite 和模拟外部传输，浏览器使用合成 HTTP 响应。未完成新 PostgreSQL、真实联合模型/搜索或专家复核验收。新终态需要前后端同步升级，旧客户端未声明支持 degraded；不声明学习质量或发布闭环已经完成。
