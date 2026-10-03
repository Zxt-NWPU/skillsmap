# Git 协作规范

远程：`git@github.com:Zxt-NWPU/skillsmap.git`。主分支：`main`。

## 开发流程

1. 开始前提交或保存自己的未完成修改，切换 `main` 并执行 `git pull --ff-only`。
2. 从最新 `main` 创建任务分支，例如 `git switch -c feat/skill-map`。
3. 小范围提交，每次提交围绕一个变化；提交前检查 `git diff` 和 `git diff --cached`。
4. 推送任务分支，例如 `git push -u origin feat/skill-map`，通过 Pull Request 联调与合并。
5. 合并前确认相关检查与共享契约已更新，合并后其他成员同步 `main`。

分支采用 `feat/`、`fix/`、`docs/`、`research/` 前缀。团队统一使用 `main`，不再创建同用途的 `master` 或长期重复开发分支。

## 提交命名

采用 `<类型>(<范围>): <变化>`，中文或英文说明均可。

- `feat(web): add multi-scale skill map`
- `fix(api): preserve learner records during graph rollback`
- `docs(requirements): clarify resource classification`
- `research(planning): add baseline evaluation`
- `chore(repo): initialize project structure and requirements baseline`

## 数据与历史

- 不提交密钥、真实个人记录、大型权重、缓存及自动产物；遵循 `.gitignore`。
- 禁止对共享 `main` 强制推送或改写已发布历史；撤销共享提交优先使用 `git revert`。
- `.gitattributes` 统一文本换行，减少 Windows 与其他系统之间的无意义差异。
- 文档版本与软件版本独立。需求 v1.0 不表示软件已经发布 v1.0。
- 有可运行交付时再建立软件版本标签，例如 `v0.1.0`，标签对应真实提交并记录交付范围。

## 仓库初始化状态

本次先提交需求、目录骨架及协作规范。实际应用初始化和算法工作分别在对应任务分支进行。
