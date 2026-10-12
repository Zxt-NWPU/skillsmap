# GitHub 自动检查

`workflows/offline-quality.yml` 在 main 提交和手动触发时运行固定离线验收。只使用临时数据库和合成模型响应，不读取或配置模型密钥，不触发付费测试或部署。

所有失败日志作为 Actions artifact 保留；本机通过不能替代首次干净环境运行结果。
