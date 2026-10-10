# tests/integration

`test_goal_conversation_api.py` 复用账号目标交流的12项HTTP用例，使用独立PostgreSQL测试schema并迁移至head；缺 `SKILLSMAP_TEST_DATABASE_URL` 时跳过，不计作通过。对应SQLite自包含检查在apps/api/tests。

账号、业务后端、算法和持久化的联调测试。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

test_business_api.py：12 项既有业务事务、授权、租约与恢复检查；共用 PostgresFixture 只提供合成账号和唯一 schema 生命周期。

test_member_b_integration.py：7 项 B 适配检查，覆盖 HTTP 模式、pending 提案持久化/恢复与禁止接受、失败不发布、任务快照一致性、幂等及浏览器禁止伪造审核、可信合成候选接受/学习保留、模式冻结和非 mock 内置 worker。没有真实模型或专家调用。

配置专用 SKILLSMAP_TEST_DATABASE_URL 后运行 python -m unittest discover -s tests/integration -v。未设置或非 PostgreSQL URL 会跳过，不算验证通过；使用冻结迁移，测试只移除自己创建的 test_UUID schema。

`test_live_model.py`：只有 `SKILLSMAP_LIVE_MODEL_TEST=1` 才调用真实已配置模型，使用合成账号目标验证 HTTP→队列→模型→PostgreSQL 待审候选、实际调用记录和禁止发布 pending。还需模型环境及专用测试 URL；默认跳过。配置见 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。

2026-10-06补`test_job_outcome_api.py`的7项PG队列恢复，用共享JobOutcomeCases，经真实迁移，不create_all。无provider的初始结果为degraded，既有B离线用例同步新状态；有效模型候选保存仍为succeeded，pending不允许发布。常规PG用例38项通过。

新增`test_live_goal_model.py`，默认与图模型测试一样需显式SKILLSMAP_LIVE_MODEL_TEST=1，实际调用一次目标模型，8秒/0重试，验证草稿及用户确认边界。本轮Gemma触发超时恢复，不能称模型澄清成功。实际图候选测试单独通过，2次调用/1份合法草稿。见 [PG与本地模型验收](../../docs/测试验收/PostgreSQL与本地模型联调验收.md)。

`test_self_report_api.py`复用自述HTTP用例并验证PG两个并发更正只成功一条；沿用PostgresFixture专用测试库及一次性schema清理，不使用用户库，不调用模型/搜索。

PostgresGoalConversationTests同步复用目标草稿4项新HTTP用例，含真实并发、同键重放与精确确认；本阶段常规48项通过，2真实模型项默认跳过，无外部调用。

v0.11.10新增test_a_handoff_api.py，复用19项字段/取消/签名绑定并验PG快照→新SQLite，三个独立schema实际迁移0004。PostgresFixture强制库名以_tests结束；旧租约测试显式传测试Settings，错误请求用例主动清理合成排队任务。旧B预生成reviewed_claims用例改为拒绝授权。最终本机专用容器62+7项全部通过，0外部模型/搜索、schema及容器已清理。check_delivery.py --postgres仅显式本机专用库，无URL时不运行PG，也不把跳过当成功。

2026-10-09新增test_agent_conversation_api.py，复用合成Agent案例和独立PG schema，加入固定--postgres白名单；无明确测试URL则跳过，不记通过。本机本轮Docker探测超时，0006新PG与Agent事务未验收。
