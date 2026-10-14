import type { AgentNodeResource } from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import { safeSourceUrl } from "../graph-changes/candidate-review";
import "./resource-evidence.css";

export default function ResourceEvidence(p:{resource:AgentNodeResource;onClose:()=>void}) {
  const r=p.resource, state=r.validity?.status ?? 'unknown';
  return <Modal title="资料依据" onClose={p.onClose} wide className="resource-evidence">
    <h3>{r.source.title}</h3>
    <p className="resource-evidence-status">{state==='needs_update' ? '知识范围已变化，这份历史资料需要重新匹配。' :
      state==='current' ? '按当前知识范围保存' : '尚未核对与当前知识范围的对应关系'}</p>
    {r.document ? <><blockquote>{r.document.excerpt}</blockquote>
      <p className="subtle">{r.document.truncated?'正文摘录，完整上下文请查看原文。':'已读取的正文片段。'}读取内容不代表事实已独立核验。</p></> :
      <p>已保存链接，尚无可展示的正文摘录。</p>}
    {safeSourceUrl(r.source.url) && <a href={r.source.url} target="_blank" rel="noopener noreferrer">查看原始资料 ↗</a>}
    {r.read_at && <p className="subtle">读取于 {new Date(r.read_at).toLocaleString('zh-CN')}</p>}
    {r.document && <details><summary>读取记录</summary><code>{r.document.sha256}</code></details>}
  </Modal>;
}
