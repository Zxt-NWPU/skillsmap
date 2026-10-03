# Git 协作规范

远程：`https://github.com/Zxt-NWPU/skillsmap.git`。唯一开发分支：`main`。

按团队当前约定，两人直接在 `main` 提交与推送，不创建任务分支或 Pull Request。后续若要变更流程，先更新本规范和两人分工文档。

## 开发流程

1. 开始前检查 `git status`，提交或保存自己的未完成修改；确认当前分支是 `main`，再执行 `git pull --ff-only origin main`。
2. 按两人任务分工直接修改；共同契约和双方都会修改的文件先协商，交接时注明提交编号。
3. 小范围提交，每次提交围绕一个变化；提交前检查 `git diff` 和 `git diff --cached`，运行相关检查。关键逻辑由另一人复核。
4. 执行 `git push origin main`。若另一人先推送导致拒绝，执行 `git fetch origin`、`git merge origin/main`，解决冲突并重新检查后推送，不强制覆盖远程。
5. 另一人开始下一项任务前同步 `main`，确认共享契约、示例和调用方采用同一版本。

任务类型通过提交名称体现，所有内容保存在 `main`，不建立并行开发分支。合并已有分支时，先确认提交和文件已完整进入远程 `main`，再删除旧分支，保留提交历史。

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

当前包含需求、目录骨架、选题设计、研究资料与两人分工；不表示应用或算法已经实现。后续应用、算法和文档直接在 `main` 按职责推进。
