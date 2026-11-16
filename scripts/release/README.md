# scripts/release

已按用户要求移除 GitHub Actions 自动检查工作流和仓库中的报告目录；以下脚本仅在手动执行时运行。手动测试可以重新生成本地报告，报告目录不进入 Git。

隔离前端回归端口可设置 `SKILLSMAP_TEST_URL`；门禁会补齐旧夹具使用的 `SKILLSMAP_WEB_TEST_URL` 别名，避免部分测试误连日常 5173 服务。

2026-10-15 云适配：`probe_cloud_runtime.py` 只在禁外网、空白 tmpfs 的测试镜像运行，测试生产入口与完整进程重启；`check_delivery.py` 的 web/all 增加 `cloud-proxy`，core 自动发现生产与备份恢复测试。云账号和正式模型不在离线门禁中调用。

2026-10-15：固定交付增加5次读取失败/断网恢复，core7/web23共30组。`build_review_bundle.py`从Git索引技术目录与编译dist生成本地ZIP、源码哈希/工作树状态，排除配置/运行数据/内部材料；生成前审查暂存新增源码。实际同机编译包验证与非开发机未验边界见[部署指引](../../docs/部署运维/本地评审包与编译页面启动.md)。

2026-10-13：`--suite core` 与 `--suite web --browser` 分担同一29组检查，默认 all 保持兼容。core 不要求 Node；不合法分组组合直接拒绝。GitHub 两组并行、互不取消，同分支旧运行取消；新增PR触发、60秒就绪轮询、端口冲突拒绝、分组日志与Step Summary。默认仍不调用模型/搜索。云端结果需仓库连接授权后读取，不能用本地通过代替云CI成功。

2026-10-13：固定离线门禁增加 `practice-draft-model.mjs`，共29组；刷新恢复在逐轮折叠浏览器夹具中验证。旧ai-assistant夹具改为先验证完成轮收起再手动展开阅读。

2026-10-13：`check_delivery.py --browser` 纳入 `agent-round-folding.mjs`，通过Vite编译合成TSX夹具验证逐轮完成折叠、手动展开、终态去重、答题Markdown与失败保护。全部业务及外部请求拦截，不调用模型或主库。其他主Agent/学习/低配流程保留。

2026-10-12：`check_delivery.py --browser`固定27组，包含新增learning-queue-model和B两组低配浏览器回归；模型与搜索仍全部合成/拦截。真实资料/模型体验需另行明确授权。

版本打包与发布辅助脚本。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

database_backup.py：私有逻辑快照/新SQLite恢复，禁止覆盖，含个人数据不可发布。check_delivery.py：固定离线检查与可选拦截浏览器回归，不启用真实模型、安装或部署。见[运维步骤](../../docs/部署运维/请求控制与备份演练.md)。

check_delivery.py --postgres显式要求本机专用_tests数据库，固定执行*api.py及B适配，不选真实模型用例。私有快照PG一致读和新SQLite恢复在专用合成库已验收；不提供PG原生恢复。

2026-10-09：快照严格兼容0003、已识别A/B/组合0004、0005、0006库存；先验证原校验和再补空新表，恢复只到全新SQLite。固定浏览器白名单新增Agent/导出，无真实外部调用。日常库迁移不能用启动脚本绕过未获准的升级；本轮克隆恢复通过，原库仍0004。

`check_delivery.py --experience`额外运行真实HTTP/浏览器业务闭环；测试脚本先验证localhost独立offline体验profile，不拦截API、只写新QA账号，0模型/搜索。交付账号的handoff-account另做认证和只读验空，不写学习业务。仍不能对日常API运行真实模型验收。

2026-10-09后续：`--browser`白名单加入任务状态四主题内嵌/弹窗明暗及文字对比度、theme-surfaces嵌套控件回归；Agent浏览器补手机空账号重新打开及背景地图非零尺寸。真实模型测试必须另行明确授权，固定离线交付不运行`live-zero-account.mjs`。

固定`--browser`另包含`agent-autonomous.mjs`，所有请求为拦截夹具；无需付费key或真实搜索。

--browser加入agent-learning.mjs，自动路线/题目反馈/局部变更与手机均为完全拦截检查，不额外授权真实AI请求。

自动工作流及报告上传配置已删除，不再因 main 推送触发上述检查。

- Web0.13固定检查保留默认认证，API合成套件最多600秒，其余300秒；新增简化导航验收替换隐藏导出的主界面验收。历史报告已按用户要求清理。

2026-10-12：固定`--browser`另加入Agent与学习安排的低配环境检查，合成2核/2GB浏览器提示，验证“显示全部知识点”路径。后台测试等待实际202响应后再刷新；每组证据写入本次交付报告子目录。历史GitHub失败日志已核对，远端修复结果需推送后验证。

2026-10-16：学习探索新增沙盘/冲刺/盲区/知识桥、首次节点端口及低配回归。可将 `SKILLSMAP_TEST_URL` 和 `SKILLSMAP_WEB_TEST_URL` 同设为不可热更新的编译预览地址，以免开发热更新干扰长流程。仅 `handoff-browser` 和 `agent-round-folding-browser` 两个测试需要导入 TypeScript 源码，可另设 `SKILLSMAP_DEV_TEST_URL` 指向同一份源码的 Vite 开发服务；未设置时沿用默认地址，CI原行为不变。不得用其他版本的开发服务与编译产物混测。

## 2026-10-19 参赛代码打包

`python scripts/release/build_contest_bundle.py --output artifacts/exports/review.zip`：先构建前端并将新增公开文件加入Git索引；打包器只收技术白名单，附编译前端、依赖许可和逐文件SHA256。输出已存在则拒绝覆盖。真实.env、密钥、数据库、依赖目录、模型权重、视频及内部协作文档不进入包。索引只定义收录范围，实际读取当前工作树；应在测试冻结、提交后的干净工作区生成最终包。

跨平台评审入口：`python deploy/local/start-review.py --offline`，仅监听本机，新建独立评审库，已有旧库不自动迁移。配置自己的key后显式`--ai`；启动本身不请求模型。包内README独立说明完整流程。

固定前端门禁新增光迹展示、聚焦徽章、游戏展示及弹窗滚动/手机布局；主要Agent、记忆和历史测试覆盖五主题。离线门禁不调用真实模型；实际解压包的真实验证另见[交付验收](../../docs/测试验收/参赛交付整理与独立包验收.md)。

2026-10-19 Web0.17.1：固定前端门禁新增answer-text-model和assistant-wire-browser，验证助手正文解包、代码保护、普通答疑实时过程、UTF-8分片、五主题逐轮折叠与失败/停止不重放。模型与搜索均为合成，不可代替线上供应商验收。
