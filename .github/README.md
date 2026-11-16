# GitHub 配置

已按用户要求移除 GitHub Actions 自动检查工作流及其报告上传配置。

`scripts/release/check_delivery.py` 等手动测试入口继续保留。手动运行测试时可能重新生成本地报告，但不会自动触发 GitHub Actions 或上传报告。
