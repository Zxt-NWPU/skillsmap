# AI回复Markdown渲染

2026-10-07，Web v0.11.9工作区。

AI回复在 `apps/web/src/features/tutor/MarkdownAnswer.tsx` 统一排版，接入点是共享 `AgentPane.tsx`。四主题使用同一组件和主题变量；用户输入保持原文，图片上传预览、来源列表、错误提示与模拟标识保留。

## 显示规则

- 标题、段落、强调、列表、引用、分隔线、链接、删除线和脚注按Markdown/GFM渲染。任务列表只读，不能据此点亮技能或写学习事件。
- 行内代码与代码块区分；代码块显示语言、语法高亮和复制按钮，复制真实代码文本。Windows剪贴板可能使用CRLF，代码内容和缩进保留。未知语言显示原文，不执行代码。
- 表格、长代码和宽公式在自身区域滚动，手机页面保持宽度。普通文本和未闭合代码围栏仍可显示。
- 使用 `$...$` 与 `$$...$$` 渲染行内/块级数学公式。公式只排版，不验证正确性或计算结果；无效公式保留可读错误，不开放可信HTML宏。
- 每条回复的脚注ID及辅助描述独立，避免同名脚注跳到其他回复。

## 内容边界

不解析模型生成的原始HTML，不使用dangerouslySetInnerHTML；javascript/data/file等链接及带凭据URL不能点击。普通HTTP(S)链接新窗口打开并使用noopener/noreferrer；渲染可点击链接不等于来源已审核，后端原有来源过滤仍保持。脚注只能引用本条回复的生成锚点。

模型生成的图片URL只显示图片说明，不自动下载远程图片。用户主动上传的图片继续走原有附件预览，二者不混用。KaTeX使用trust=false、有限宏展开与字号；字体和样式从本地构建资源加载，不需要CDN请求。

## 工程边界

通过lazy/Suspense按需加载Markdown组件，加载时暂以纯文本显示。当前API仍整段返回，没有新增流式接口；未闭合代码测试只能验证不完整文本的显示，不能算作流式联调。

依赖锁定react-markdown10.1.0、remark-gfm4.0.1、remark-math6.0.0、rehype-katex7.0.1、katex0.19.0、rehype-highlight7.0.2。来源：[react-markdown](https://github.com/remarkjs/react-markdown)、[GFM](https://github.com/remarkjs/remark-gfm)、[公式插件](https://github.com/remarkjs/remark-math)、[代码高亮](https://github.com/rehypejs/rehype-highlight)。

渲染不修改回答原文、共享契约、后端/B方法、图结构、学习记录或导出格式。验证见[验收](../测试验收/AI回复Markdown渲染验收.md)。本轮没有真实模型或搜索调用，未提交/推送。
