import { useEffect, useRef, useState } from "react";
import type { AlgorithmAgentConversation, CandidateReviewSummary, HumanReviewSubmit } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";
import Modal from "../../shared/components/Modal";
import GoalConversationDialog from "../goals/GoalConversationDialog";
import "./agent-workbench.css";

type ReviewPackage = { package: { status: string; reason: string; claims: unknown[]; materials: unknown[]; decision_template: HumanReviewSubmit["decisions"] }; package_fingerprint: string; base_goal_version: number; base_graph_version: number };
export default function AgentWorkbench(p: {goalId: string | null; nodeId: string | null; onClose: () => void; onChanged: () => void}) {
  const [api] = useState(() => new BusinessClient());
  const [conversation, setConversation] = useState<AlgorithmAgentConversation | null>(null);
  const [sessions, setSessions] = useState<AlgorithmAgentConversation[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [draftOpen, setDraftOpen] = useState(false);
  const [review, setReview] = useState<ReviewPackage | null>(null), [decisions, setDecisions] = useState("");
  const [materials, setMaterials] = useState("");
  const [acknowledge, setAcknowledge] = useState(false);
  const locked = useRef(false), mounted = useRef(true);
  async function run(work: () => Promise<void>) {
    if (locked.current) return;
    locked.current=true;setBusy(true);setError("");api.beginOperation(crypto.randomUUID());
    try { await work();api.completeOperation(); } catch(e) { if(mounted.current)setError(e instanceof Error?e.message:"请求失败"); }
    finally { locked.current=false;if(mounted.current)setBusy(false); }
  }
  useEffect(() => {
    mounted.current=true;
    void run(async()=>{
      await api.session();
      const list=await api.read<AlgorithmAgentConversation[]>("/algorithm-agent-conversations");
      if(mounted.current){setSessions(list);if(list[0])setConversation(await api.read(`/algorithm-agent-conversations/${list[0].conversation_id}`));}
    });
    return ()=>{mounted.current=false;};
  },[api,p.goalId]);
  useEffect(()=>{setAcknowledge(false);setReview(null);},[conversation?.patch?.patch_id]);
  async function refresh() {
    if(conversation)setConversation(await api.read<AlgorithmAgentConversation>(`/algorithm-agent-conversations/${conversation.conversation_id}`));
    p.onChanged();
  }
  if(draftOpen && conversation?.goal_conversation_id) return <GoalConversationDialog
    initialConversationId={conversation.goal_conversation_id} onClose={()=>setDraftOpen(false)}
    onConfirmed={async goalId=>{await api.session();api.beginOperation(crypto.randomUUID());
      const value=await api.write<AlgorithmAgentConversation>(`/algorithm-agent-conversations/${conversation.conversation_id}/goal`,{base_conversation_version:conversation.conversation_version,goal_id:goalId});
      api.completeOperation();setConversation(value);setDraftOpen(false);p.onChanged();return true;}}/>;
  const action=conversation?.active_action, candidate=conversation?.patch;
  const actionNames={generate:"生成技能树",expand:"细分节点",manual:"补充知识点",rollback:"回退地图",next_steps:"获取学习建议",clarify_goal:"梳理目标"};
  return <Modal title="行动对话" onClose={p.onClose}><div className="agent-workbench">
    <p>描述目标或要求生成、细分、补充、回退，也可提出文字学习问题。行动会先等待确认，候选另行审阅；这里保存对话，图片和联网讲解使用原答疑入口。</p>
    <div className="agent-actions">
      <button disabled={busy} onClick={()=>void run(async()=>{setConversation(await api.write("/algorithm-agent-conversations",{goal_id:p.goalId}));setReview(null);})}>当前目标新对话</button>
      <button disabled={busy} onClick={()=>void run(async()=>{setConversation(await api.write("/algorithm-agent-conversations",{goal_id:null}));setReview(null);})}>从新目标开始</button>
      <button disabled={busy||!conversation} onClick={()=>void run(refresh)}>刷新任务与候选</button>
    </div>
    {!!sessions.length && <select aria-label="恢复行动对话" disabled={busy} value={conversation?.conversation_id??""} onChange={e=>void run(async()=>{setConversation(await api.read(`/algorithm-agent-conversations/${e.target.value}`));setReview(null);})}>
      <option value="">选择历史对话</option>{sessions.map(s=><option key={s.conversation_id} value={s.conversation_id}>{s.messages.find(m=>m.role==="user")?.text.slice(0,30)||"新对话"} · {s.updated_at.slice(0,10)}</option>)}</select>}
    <div className="agent-thread" aria-live="polite">{conversation?.messages.map(m=><article key={m.message_id}><strong>{m.role==="user"?"你":"学习助手"}</strong><p>{m.text}</p>{m.decision?.questions.map(q=><p key={q}>{q}</p>)}</article>)}</div>
    <textarea aria-label="行动要求" value={message} onChange={e=>setMessage(e.target.value)} maxLength={2000} placeholder="例如：生成技能树；细分当前节点；回退到版本1"/>
    <button disabled={busy||!conversation||!message.trim()} onClick={()=>void run(async()=>{const next=await api.write<AlgorithmAgentConversation>(`/algorithm-agent-conversations/${conversation!.conversation_id}/turns`,{base_conversation_version:conversation!.conversation_version,message,focus_node_id:p.nodeId});setConversation(next);setMessage("");})}>提出行动</button>
    {action && <section><strong>待确认：{actionNames[action.kind]}</strong><p>{action.parameters.instruction}</p><div className="agent-actions">{[true,false].map(accept=><button disabled={busy} key={String(accept)} onClick={()=>void run(async()=>{setConversation(await api.write(`/algorithm-agent-conversations/${conversation!.conversation_id}/actions`,{base_conversation_version:conversation!.conversation_version,action_id:action.action_id,accept}));p.onChanged();})}>{accept?"确认执行":"取消行动"}</button>)}</div></section>}
    {conversation?.goal_conversation_id && !conversation.goal_id && <button disabled={busy} onClick={()=>setDraftOpen(true)}>审查目标字段并确认</button>}
    {conversation?.job && <section><strong>任务：{conversation.job.status}</strong><p>{conversation.job.job_id}</p>{conversation.job.error&&<p>{conversation.job.error.message}</p>}{["queued","running"].includes(conversation.job.status)&&<button disabled={busy} onClick={()=>void run(async()=>{await api.write(`/jobs/${conversation.job!.job_id}/cancel`,{});await refresh();})}>停止任务</button>}</section>}
    {candidate && <section><strong>候选审查 · {candidate.status}</strong><p>{candidate.reason}</p><p>结构：{candidate.validation.structural}；复核：{candidate.review_summary?.status??"pending"}</p>
      <ul>{candidate.operations.slice(0,60).map((op,i)=><li key={i}>{op.op}：{"value" in op?JSON.stringify(op.value):JSON.stringify(op)}</li>)}</ul>
      {!!candidate.warnings.length&&<><ul>{candidate.warnings.map((warning,i)=><li key={i}>{warning}</li>)}</ul><label><input type="checkbox" checked={acknowledge} onChange={e=>setAcknowledge(e.target.checked)}/>我已阅读候选的来源与限制提示</label></>}
      {candidate.status==="proposed"&&<div className="agent-actions"><button disabled={busy||candidate.validation.structural!=="passed"||candidate.review_summary?.authorized_for_publication!==true||(candidate.warnings.length>0&&!acknowledge)} onClick={()=>void run(async()=>{await api.write(`/patches/${candidate.patch_id}/accept`,{base_goal_version:candidate.base_goal_version,base_graph_version:candidate.base_graph_version,acknowledge_warnings:acknowledge});await refresh();})}>接受候选</button>
      <button disabled={busy} onClick={()=>void run(async()=>{await api.write(`/patches/${candidate.patch_id}/reject`,{base_goal_version:candidate.base_goal_version,base_graph_version:candidate.base_graph_version,acknowledge_warnings:false});await refresh();})}>否决候选</button>
      <button disabled={busy} onClick={()=>void run(async()=>{const pack=await api.read<ReviewPackage>(`/patches/${candidate.patch_id}/human-review-package`);setReview(pack);setDecisions(JSON.stringify(pack.package.decision_template,null,2));})}>读取授权人工待审包</button></div>}
    </section>}
    {review&&<section><h3>人工逐条审核</h3><p>请核对完整材料，填写每条决定、原因和证据位置。无依据选择 insufficient，不能只因结构通过而全部批准。</p><details><summary>查看主张与正文材料</summary><pre>{JSON.stringify({claims:review.package.claims,materials:review.package.materials},null,2)}</pre></details>
      <details><summary>为原候选来源补充合法可读正文</summary><p>格式为对象数组，每项包含 source_id 和 text；材料更新会使旧审核失效，须重新读取待审包。服务器不会自动抓取或认证外部页面。</p><textarea aria-label="来源正文快照" value={materials} onChange={e=>setMaterials(e.target.value)}/><button disabled={busy} onClick={()=>void run(async()=>{await api.write(`/patches/${candidate!.patch_id}/review-materials`,{base_goal_version:candidate!.base_goal_version,base_graph_version:candidate!.base_graph_version,materials:JSON.parse(materials)});setReview(null);setDecisions("");await refresh();})}>保存正文并使旧审核失效</button></details>
      <textarea aria-label="逐条审核决定" value={decisions} onChange={e=>setDecisions(e.target.value)}/><button disabled={busy} onClick={()=>void run(async()=>{await api.write<CandidateReviewSummary>(`/patches/${candidate!.patch_id}/human-review`,{base_goal_version:review.base_goal_version,base_graph_version:review.base_graph_version,package_fingerprint:review.package_fingerprint,decisions:JSON.parse(decisions)});await refresh();})}>提交审核决定</button></section>}
    {error&&<p role="alert">{error}</p>}
  </div></Modal>;
}
