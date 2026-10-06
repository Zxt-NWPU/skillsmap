# scripts/dev

初始化、检查和本地开发辅助脚本。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

`check_model.py`：明确 `SKILLSMAP_MODEL_ENABLED=1` 后发送合成学习目标，检查真实合法模型候选及来源/复核状态，不读取账号数据库。配置见 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。返回目标骨架或契约失败退出非零，不把回退当模型成功。

`serve_self_report_api.py`：明确设置SKILLSMAP_TEST_DATABASE_URL（PostgreSQL且库名以_tests结尾）后启动独立schema的8001合成mock/双项范围服务器；关闭自动清理该schema。可选--stop-file只接受artifacts/reports下不存在的信号文件；勿对日常账号库运行。前端verify:self-reports及账号/高级回归支持SKILLSMAP_TEST_API=http://127.0.0.1:8001，见学习记录闭环验收。
