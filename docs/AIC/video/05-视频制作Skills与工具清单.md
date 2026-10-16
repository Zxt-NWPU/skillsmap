# 视频制作Skills与工具清单

2026-10-16。共整理15个顶层skill条目：4个Remotion官方、1个微软官方、9个SkillMe社区指南，以及1个Vibe专题参考。下载副本只保存在本机`runtime/video-skills-review-20261016/skills/`，没有加入全局skill目录，没有执行其中的录制、安装依赖或渲染命令。

固定版本、来源路径、文件校验值和参考副本范围见[机器可读清单](video-skills-catalog.json)。本机副本不随Git推送；公开仓库只保存选型说明和来源索引。当前完成来源及内容范围初筛，尚未逐个完成运行验收，不称为“已安装即可用”。

## 按制作环节选

| 环节 | Skill与原始来源 | 对我们有用的部分 | 优先级 |
| --- | --- | --- | --- |
| Vibe讲解设计 | [vibe-knowledge-film](https://github.com/HeyChengC/vibe-knowledge-film/blob/main/SKILL.md) | 先找能看懂的物体和变化，再写分镜。原skill面向无旁白横屏短片；比赛版只借用可视化方法 | 当前风格研究优先 |
| 结构与镜头顺序 | [video-storyboard](https://github.com/SkillMedev/skills/blob/main/skills/video-storyboard/SKILL.md) | 将故事拆成镜头，并给每个镜头分配时间 | 优先 |
| 旁白与动作对应 | [narration-script](https://github.com/SkillMedev/skills/blob/main/skills/narration-script/SKILL.md) | 每句话对应可见动作，复杂画面留停顿 | 优先，与现有humanizer-chinese配合 |
| 软件演示导演 | [product-demo-director](https://github.com/SkillMedev/skills/blob/main/skills/product-demo-director/SKILL.md) | 安排鼠标、推近、回到全景和状态变化的观看时间 | 优先 |
| 浏览器录制 | [playwright-cli](https://github.com/microsoft/playwright/blob/main/packages/playwright-core/src/tools/skills/playwright-cli/SKILL.md) | 定位按钮、等待真实状态、保存录屏；附专门的视频参考 | 优先；继续利用现有Playwright录制能力，不必另装CLI |
| 视频代码入口 | [remotion-best-practices](https://github.com/remotion-dev/skills/tree/main/skills/remotion-best-practices) | 官方skills路由与配套参考，包含创建、动画、素材和预览等说明 | 后续制作优先 |
| 字幕制作 | [remotion-captions](https://github.com/remotion-dev/skills/tree/main/skills/remotion-captions) | 导入、转写及显示字幕 | 后续制作优先 |
| 素材检查 | [remotion-multimedia](https://github.com/remotion-dev/skills/tree/main/skills/remotion-multimedia) | 读取音视频时长和尺寸 | 后续制作优先 |
| 成片导出 | [remotion-render](https://github.com/remotion-dev/skills/tree/main/skills/remotion-render) | 导出视频、静帧和透明视频等参数 | 后续制作优先 |
| 动效节奏 | [motion-design-principles](https://github.com/SkillMedev/skills/blob/main/skills/motion-design-principles/SKILL.md) | 明确动作目的、缓动和停留，减少突兀移动 | 按镜头使用 |
| 暗色画面与辉光 | [motion-color-and-light](https://github.com/SkillMedev/skills/blob/main/skills/motion-color-and-light/SKILL.md) | 压缩后检查文字、渐变和光效，适配投影观看 | 按镜头使用 |
| 字幕对齐 | [captions-from-transcript](https://github.com/SkillMedev/skills/blob/main/skills/captions-from-transcript/SKILL.md) | 以稿子校准字幕，检查首、中、尾同步 | 按镜头使用 |
| 音乐与声音 | [sound-and-music-sync](https://github.com/SkillMedev/skills/blob/main/skills/sound-and-music-sync/SKILL.md) | 降低背景音乐、安排少量事件音与停顿 | 按镜头使用 |
| 标题动画 | [kinetic-typography](https://github.com/SkillMedev/skills/blob/main/skills/kinetic-typography/SKILL.md) | 片名、章节和关键词的进出场 | 少量使用，正文字幕保持稳定 |
| 传播版适配 | [social-video-formatter](https://github.com/SkillMedev/skills/blob/main/skills/social-video-formatter/SKILL.md) | 为手机传播另排画面和安全区 | 备用，比赛主片继续16:9 |

## 来源与许可要分开看

- SkillMe所选9份来自同一社区仓库，根许可证为MIT。它们是写作和制作指南，不是已在本项目验收的录屏软件；其中英文语速与行长建议不能直接套到中文。
- 微软Playwright仓库为Apache-2.0。参考副本附LICENSE与NOTICE；指南里的状态文件和截图路径有示例占位，不是下载遗漏。实际录像需要显式设置画面尺寸并关闭浏览器上下文完成保存，见[官方视频文档](https://playwright.dev/docs/videos)。
- Remotion的skill与视频运行库分别核对。本次skills仓库根许可未得到明确元数据，因此不将下载全文重新发布。运行库采用[Remotion License](https://www.remotion.dev/license)，包含个人、小型营利机构及非营利机构等免费适用条件，不能笼统称为MIT。选定具体运行版本后再核对该版本条款。
- Vibe专题仓库的引擎与方法说明采用MIT，但许可证明确排除了他人参考短片的字幕和画面设计。本次仅下载skill和方法文档，未取引擎、视频、截图、配乐或示例工程；参考片逐句内容不用于我们的成片。

Remotion路由包包含较多配套参考和示例代码，部分技术涉及地图或外部服务。它们暂存供阅读，不因为放在本机就自动取得运行、联网或读取配置的权限。

## 辅助录制的软件

| 工具 | 已核对的能力 | 本项目适用场景 |
| --- | --- | --- |
| [Playwright](https://playwright.dev/docs/videos) | 录制浏览器操作，等待页面状态，控制视口与录像尺寸 | 主要页面的可重复录制；现有初稿已使用这一类流程 |
| [OBS Studio](https://obsproject.com/kb/quick-start-guide) | 本地录制与来源/场景配置 | 人工操作、浏览器外窗口或补充讲解 |
| [Screenity](https://github.com/alyssaxuu/screenity) | 浏览器录制、标注、鼠标高亮、聚焦与导出；开源扩展有免费本地能力 | 团队成员快速补拍。仓库也推广Pro功能，缩放关键帧等能力按所用版本核对 |
| [Remotion Recorder](https://www.remotion.dev/docs/recorder) | 同步但独立记录屏幕与摄像头，并提供代码制作流程 | 将来若要真人讲解与页面分开剪辑，可另行试用；当前未部署 |

屏幕录制与后期动画分开：产品数据和结果来自真实页面，说明动画只帮助讲清机制。安装清单不包含常驻捕获全桌面的工具，也不增加新的后台录屏进程。

## 下一版怎么组合

先用Vibe专题方法与storyboard写清楚一个例子，再用narration-script检查旁白和动作是否对上。页面部分沿用Playwright实录；说明部分可用Remotion，也可继续使用现有Canvas/FFmpeg流程。字幕和配乐最后处理。无需为了使用更多skills，把所有工具都接入一次。

清单整理阶段只搜集资料和编写文字方案。用户随后授权试录，使用现有Playwright和本机语音环境制作，见[试录记录](07-Vibe版试录与配音记录.md)。没有安装浏览器扩展、启用第三方MCP或修改软件前端；skill参考副本仍未全局启用。
