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

## 每次提交必须详细说明

每次提交都必须有标题和正文，正文至少包含：

1. **具体变化：** 哪些文件或模块改变，新增、修改或移除的内容是什么。多项修改逐项列出，不能只写“更新文档”或“修复问题”。
2. **修改原因：** 为什么需要变化，与需求、团队协作或已发现问题有什么关系。
3. **验证情况：** 实际执行的命令、检查范围和结果；未验证的功能明确写出，不能将静态检查称为业务测试通过。
4. **影响与待办：** 是否影响接口、数据、产品行为或迁移；若没有，可以说明“仅文档维护”。有未完成项则记录。

根目录 [`.gitmessage`](../../.gitmessage) 提供提交模板。每个新克隆的本地仓库执行一次：

```powershell
git config --local commit.template .gitmessage
```

模板帮助编写，不自动强制校验；使用 `git commit -m` 时仍须显式附详细正文。自动化提交可将完整消息写入临时文件，用 `git commit -F <文件>` 提交，保留实际换行。

示例：

```text
docs(collaboration): 同步团队提交规范与目录索引

具体变化：
- Git协作规范.md 增加提交正文要求；AGENTS.md 同步开发助手规则。
- 项目结构与命名规范.md 改为 main-only，刷新目录清单与项目树。

修改原因：
- 与团队当前协作方式一致，让提交记录能够独立解释文件变化。

验证情况：
- python scripts/dev/verify_structure.py：目录与本地链接检查通过。
- git diff --check：无空白错误。

影响与待办：
- 仅文档和索引维护；没有业务代码，不声明算法效果已验证。
```

此要求从当前提交开始执行。已发布的成员提交保留原始历史，不为补充说明而强制改写；必要时在同步检查记录补充阅读摘要。

## 数据与历史

- 不提交密钥、真实个人记录、大型权重、缓存及自动产物；遵循 `.gitignore`。
- 禁止对共享 `main` 强制推送或改写已发布历史；撤销共享提交优先使用 `git revert`。
- `.gitattributes` 统一文本换行，减少 Windows 与其他系统之间的无意义差异。
- 文档版本与软件版本独立。需求 v1.0 不表示软件已经发布 v1.0。
- 有可运行交付时再建立软件版本标签，例如 `v0.1.0`，标签对应真实提交并记录交付范围。

## 当前仓库状态

已包含可运行的前端、业务服务与算法实现；当前缺口以 [A/B当前问题清单](../算法设计/A与B当前问题清单.md) 为准。应用、算法和文档继续在 `main` 按职责推进；修改与提交授权分别确认，不因文档修改自动提交。
