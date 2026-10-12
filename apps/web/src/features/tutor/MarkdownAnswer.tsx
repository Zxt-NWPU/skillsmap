import { memo, useId, useRef, useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import type { AIChatSource } from "../../../../../packages/contracts/api/contracts";
import "katex/dist/katex.min.css";
import "./markdown-answer.css";

function CodeBlock({
  children,
  language,
}: {
  children: ReactNode;
  language: string;
}) {
  const pre = useRef<HTMLPreElement>(null);
  const [copyState, setCopyState] = useState("复制代码");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(pre.current?.textContent || "");
      setCopyState("已复制");
    } catch {
      setCopyState("复制失败，请手动选择");
    }
  };
  return (
    <div className="markdown-code">
      <div className="markdown-code-header">
        <span>{language || "代码"}</span>
        <button type="button" onClick={copy} aria-label="复制代码块">
          {copyState}
        </button>
      </div>
      <pre
        ref={pre}
        tabIndex={0}
        aria-label={language ? `${language} 代码` : "代码块"}
      >
        {children}
      </pre>
    </div>
  );
}

function safeHref(value: string, prefix: string): string | undefined {
  if (value.startsWith(`#${prefix}`)) return value;
  try {
    const url = new URL(value);
    if (
      !["https:", "http:"].includes(url.protocol) ||
      url.username ||
      url.password
    )
      return undefined;
    return url.href;
  } catch {
    return undefined;
  }
}

type RenderNode = {
  type: string;
  properties?: Record<string, unknown>;
  children?: RenderNode[];
};
function namespaceFootnoteLabel(prefix: string) {
  return () => (tree: RenderNode) => {
    const visit = (node: RenderNode) => {
      if (node.properties?.id === "footnote-label")
        node.properties.id = `${prefix}label`;
      const describedBy = node.properties?.ariaDescribedBy;
      if (Array.isArray(describedBy))
        node.properties!.ariaDescribedBy = describedBy.map((value) =>
          value === "footnote-label" ? `${prefix}label` : value,
        );
      node.children?.forEach(visit);
    };
    visit(tree);
  };
}

type CitationNode = {
  type: string;
  value?: string;
  children?: CitationNode[];
  url?: string;
  title?: string;
};
function sourceCitations(sources: AIChatSource[]) {
  const known = new Map(sources.map((s) => [s.citation_id, s]));
  return () => (tree: CitationNode) => {
    const visit = (node: CitationNode) => {
      if (
        ["code", "inlineCode", "link", "linkReference", "html"].includes(node.type) ||
        !node.children
      ) return;
      node.children = node.children.flatMap((child) => {
        if (child.type !== "text" || !child.value) {
          visit(child);
          return [child];
        }
        const value = child.value;
        const parts: CitationNode[] = [];
        let offset = 0;
        for (const match of value.matchAll(/\[(S\d+)\]/g)) {
          const source = known.get(match[1]);
          const url = source && safeHref(source.url, "source-external-only-");
          if (!source || !url) continue;
          if (match.index! > offset)
            parts.push({ type: "text", value: value.slice(offset, match.index) });
          parts.push({
            type: "link", url, title: source.title,
            children: [{ type: "text", value: match[0] }],
          });
          offset = match.index! + match[0].length;
        }
        if (!parts.length) return [child];
        if (offset < value.length) parts.push({ type: "text", value: value.slice(offset) });
        return parts;
      });
    };
    visit(tree);
  };
}

function MarkdownAnswer({ text, sources = [] }: {
  text: string;
  sources?: AIChatSource[];
}) {
  // Distinct prefixes avoid footnote collisions across answers and DOM clobbering.
  const prefix = `sm-md-${useId().replace(/[^a-zA-Z0-9-]/g, "")}-`;
  return (
    <div className="markdown-answer">
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm, remarkMath, sourceCitations(sources)]}
        rehypePlugins={[
          namespaceFootnoteLabel(prefix),
          [
            rehypeKatex,
            { trust: false, strict: "ignore", maxExpand: 1000, maxSize: 15 },
          ],
          [rehypeHighlight, { detect: false, ignoreMissing: true }],
        ]}
        remarkRehypeOptions={{
          clobberPrefix: prefix,
          footnoteLabel: "注释",
          footnoteBackLabel: "返回引用",
        }}
        urlTransform={(url, key) =>
          key === "src" ? undefined : safeHref(url, prefix)
        }
        components={{
          a: ({ node: _node, href, children, ...props }) =>
            href ? (
              <a
                {...props}
                href={href}
                target={href.startsWith("#") ? undefined : "_blank"}
                rel="noopener noreferrer"
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
          // Model-produced image URLs never fetch automatically. User uploads
          // still use the separate existing attachment preview.
          img: ({ alt }) => (
            <span className="markdown-image-note">
              图片：{alt || "未提供说明"}
            </span>
          ),
          pre: ({ node, children }) => {
            const code = node?.children.find(
              (child) => child.type === "element" && child.tagName === "code",
            );
            const classes =
              code?.type === "element" ? code.properties.className : [];
            const language = Array.isArray(classes)
              ? String(
                  classes.find((c) => String(c).startsWith("language-")) || "",
                )
                  .replace(/^language-/, "")
                  .slice(0, 50)
              : "";
            return <CodeBlock language={language}>{children}</CodeBlock>;
          },
          table: ({ node: _node, children, ...props }) => (
            <div
              className="markdown-table"
              tabIndex={0}
              role="region"
              aria-label="回答中的表格"
            >
              <table {...props}>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}

export default memo(MarkdownAnswer);
