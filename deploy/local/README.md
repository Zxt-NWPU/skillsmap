# deploy/local

本地服务启动和环境模板。

正常启动遵循用户配置，并显式迁移数据库；只联调答疑时可暂停后台图任务，避免自动搜索：

```powershell
powershell -NoProfile -File deploy/local/start-api.ps1
powershell -NoProfile -File deploy/local/start-api.ps1 -NoWorker
```

`-NoWorker`只覆盖本次进程环境，退出恢复原值，不修改配置。暂停时入队图任务不会消费，目标草稿保存/确认和答疑仍可使用。v0.11.8的答疑搜索勾选只用于当前发送尝试，失败/停止后的手动重试需重新勾选；正常图任务仍独立使用basic搜索。见[验收](../../docs/测试验收/云模型接入与搜索额度验收.md)。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。
