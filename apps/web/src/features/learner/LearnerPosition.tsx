import { LocateFixed, MessageCircle, ChevronDown } from "lucide-react";
import type { AgentLearnerState } from "../../../../../packages/contracts/api/contracts";

const labels = { unknown: "待了解", exploring: "正在了解", self_reported: "你的自述", practice_observed: "练习反馈" };
export default function LearnerPosition({ state, title, busy, onLocate, onExplore }: {
  state?: AgentLearnerState; title?: string; busy?: boolean; onLocate: () => void; onExplore: () => void;
}) {
  return <details className="learner-position" data-basis={state?.position.basis ?? "unknown"}>
    <summary aria-label="查看当前位置与能力概况">
      <LocateFixed size={16}/><span>当前位置<small>{state?.position.node_id ? title : "起点待了解"}</small></span><ChevronDown size={13}/>
    </summary>
    <div className="learner-position-content">
      <div className="learner-position-heading"><strong>{title || "了解你的起点"}</strong><button className="icon-button" aria-label="定位当前位置" onClick={onLocate}><LocateFixed size={17}/></button></div>
      <p>{state?.position.reason ?? "聊聊做过什么、哪里卡住，从适合你的地方开始。"}</p>
      {state?.dimensions.length ? <><p>{state.summary}</p><ul>{state.dimensions.map((dimension, i) =>
        <li key={`${dimension.label}-${i}`}><div><strong>{dimension.label}</strong><small>{labels[dimension.status]}</small></div><p>{dimension.summary}</p></li>
      )}</ul></> : <p className="learner-unknown">基础、实际经历和困难还在了解中。</p>}
      <button className="text-button learner-explore" disabled={busy} onClick={onExplore}><MessageCircle size={15}/>继续聊聊我的基础</button>
    </div>
  </details>;
}
