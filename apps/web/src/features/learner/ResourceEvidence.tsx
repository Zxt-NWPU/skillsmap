import type { AgentNodeResource } from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import { safeSourceUrl } from "../graph-changes/candidate-review";
import "./resource-evidence.css";

export default function ResourceEvidence(p:{resource:AgentNodeResource;onClose:()=>void}) {
  const r=p.resource, state=r.validity?.status ?? 'unknown';
  return <Modal title="资料依据" onClose={p.onClose} wide className="resource-evidence">
    <h3>{r.source.title}</h3>
    {state==='needs_update' && <p className="resource-evidence-status">资料待更新</p>}
    {r.document ? <><blockquote>{r.document.excerpt}</blockquote>
      </> : <p>暂无正文摘录</p>}
    {safeSourceUrl(r.source.url) && <a href={r.source.url} target="_blank" rel="noopener noreferrer">查看原始资料 ↗</a>}
    {r.read_at && <p className="subtle">读取于 {new Date(r.read_at).toLocaleString('zh-CN')}</p>}
  </Modal>;
}
