import { useEffect, useMemo, useRef, useState } from "react";
import type { CapabilityTransfer, EvidenceNextStep, FormalCheckRecord, LearningHistory, Scope } from "../../../../../packages/contracts/api/contracts";
import type { AccountTree } from "../auth/account-workspace";
import Modal from "../../shared/components/Modal";
import { BusinessClient } from "../../shared/api/business-client";
import LearningHistoryRecords from "./LearningHistoryRecords";
import "./rule-practice.css";

export default function EvidenceWorkspace({trees,goalId,nodeId,scope,onClose,onChanged}:{
  trees:AccountTree[];goalId:string;nodeId:string;scope:Scope|null;onClose:()=>void;onChanged:()=>Promise<void>|void;
}) {
  const api=useMemo(()=>new BusinessClient(),[]);
  const [records,setRecords]=useState<FormalCheckRecord[]>([]),[links,setLinks]=useState<CapabilityTransfer[]>([]);
  const [record,setRecord]=useState<FormalCheckRecord|null>(null),[history,setHistory]=useState<LearningHistory|null>(null);
  const [suggestion,setSuggestion]=useState<EvidenceNextStep|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[readError,setReadError]=useState(""),[writeCommitted,setWriteCommitted]=useState(false);
  const committedRead=useRef<{value:any;after?:((value:any)=>Promise<void>|void)}|null>(null);
  const [observer,setObserver]=useState(""),[answer,setAnswer]=useState(""),[help,setHelp]=useState("none_reported");
  const [question,setQuestion]=useState(""),[rubric,setRubric]=useState(""),[reference,setReference]=useState(""),[sources,setSources]=useState("");
  const [result,setResult]=useState("passed"),[observed,setObserved]=useState(false),[reason,setReason]=useState("");
  const [mappingReason,setMappingReason]=useState("");
  const [sourceGoal,setSourceGoal]=useState(""),[sourceNode,setSourceNode]=useState(""),[includeRecords,setIncludeRecords]=useState(true);
  const historyRead=useRef(0);
  useEffect(()=>{
    historyRead.current+=1;setHistory(null);
    return ()=>{historyRead.current+=1;};
  },[goalId,includeRecords]);
  const locked=busy||writeCommitted;
  const reload=async()=>{
    const [checks,mappings,next]=await Promise.all([api.read<FormalCheckRecord[]>("/checks"),api.read<CapabilityTransfer[]>("/capability-transfers"),
      goalId&&nodeId?api.read<EvidenceNextStep>(`/goals/${encodeURIComponent(goalId)}/evidence-next-step?node_id=${encodeURIComponent(nodeId)}`):Promise.resolve(null)]);
    setRecords(checks);setLinks(mappings);setSuggestion(next);
  };
  useEffect(()=>{
    let alive=true;
    setBusy(true);
    setSuggestion(null);
    void api.session().then(()=>Promise.all([api.read<FormalCheckRecord[]>("/checks"),api.read<CapabilityTransfer[]>("/capability-transfers"),
      goalId&&nodeId?api.read<EvidenceNextStep>(`/goals/${encodeURIComponent(goalId)}/evidence-next-step?node_id=${encodeURIComponent(nodeId)}`):Promise.resolve(null)]))
      .then(([checks,mappings,next])=>{if(alive){setRecords(checks);setLinks(mappings);setSuggestion(next);}})
      .catch(e=>{if(alive)setReadError(e instanceof Error?e.message:"读取失败");}).finally(()=>{if(alive)setBusy(false);});
    return ()=>{alive=false;};
  },[api,goalId,nodeId]);
  const run=async(path:string,body:unknown,after?:(value:any)=>Promise<void>|void)=>{
    if(busy||writeCommitted)return;
    setBusy(true);setError("");setReadError("");api.beginOperation(path+JSON.stringify(body));
    let saved=false;
    try {
      const value=await api.write(path,body);
      saved=true;
      api.completeOperation();
      committedRead.current={value,after};
      setWriteCommitted(true);
      await onChanged();
      await after?.(value);
      await reload();
      committedRead.current=null;
      setWriteCommitted(false);
    }
    catch(e){
      if(saved)setReadError("操作已保存，最新状态暂未读取。请重试读取，不要重复提交。");
      else setError(e instanceof Error?e.message:"操作失败");
    }
    finally{setBusy(false);}
  };
  const retryRead=async()=>{
    if(busy)return;
    setBusy(true);setReadError("");
    try{
      await onChanged();
      if(committedRead.current)await committedRead.current.after?.(committedRead.current.value);
      await reload();
      committedRead.current=null;
      setWriteCommitted(false);
    }catch{setReadError("读取仍未完成。已保存的记录保留，请稍后重试。");}
    finally{setBusy(false);}
  };
  const loadRecord=(value:FormalCheckRecord)=>{
    setRecord(value);setAnswer(value.answer?.answer??"");setHelp(value.answer?.help_used??"none_reported");
    setResult(value.outcome?.result??"passed");setObserved(false);setReason("");
  };
  const target=trees.find(t=>t.goal.goal_id===goalId),source=trees.find(t=>t.goal.goal_id===sourceGoal);
  const chosenSource=source?.graph?.nodes.find(n=>n.node_id===sourceNode);
  const compatible=!!scope&&!!chosenSource&&scope.context===chosenSource.scope.context&&scope.depth===chosenSource.scope.depth
    && JSON.stringify([...scope.coverage].sort())===JSON.stringify([...chosenSource.scope.coverage].sort());
  const start=(custom:boolean)=>{
    if(!custom&&(!suggestion?.proposal_token||suggestion.status!=="proposal_ready"))return;
    void run(custom?"/checks/custom":`/goals/${encodeURIComponent(goalId)}/evidence-next-step/start`,custom?{
      goal_id:goalId,node_id:nodeId,scope,observer_username:observer.trim()||null,
    }:{node_id:nodeId,base_goal_version:suggestion!.goal_version,base_graph_version:suggestion!.graph_version,
      proposal_token:suggestion!.proposal_token,observer_username:observer.trim()||null},
      async(value)=>loadRecord(await api.read<FormalCheckRecord>("/checks/"+value.check_id)));
  };
  const readHistory=async()=>{
    const ticket=++historyRead.current;
    setBusy(true);setError("");setHistory(null);
    try{
      const value=await api.read<LearningHistory>(`/goals/${encodeURIComponent(goalId)}/learning-history?include_records=${includeRecords}`);
      if(ticket===historyRead.current)setHistory(value);
    }
    catch(e){if(ticket===historyRead.current)setError(e instanceof Error?e.message:"读取记录失败");}
    finally{if(ticket===historyRead.current)setBusy(false);}
  };
  return <Modal title="检查、学习记录与能力复用" onClose={onClose} className="rule-practice">
    {error&&<p role="alert" className="rule-error">{error}</p>}
    {readError&&<p role="status" className="rule-note">{readError} <button className="text-button" disabled={busy} onClick={()=>void retryRead()}>重试读取</button></p>}
    <p className="modal-intro">检查保留题目范围与帮助状态。独立掌握需要另一位授权观察者核验；跨目标复用保留原始记录。</p>
    <h3>范围检查</h3>
    {suggestion&&<section aria-label="下一步检查建议"><p role="status">{suggestion.message}</p>
      {suggestion.warnings.map(w=><p className="rule-note" key={w}>{w}</p>)}
      {suggestion.existing_check_id&&<button className="secondary" disabled={locked}
        onClick={()=>{const existing=records.find(r=>r.check_id===suggestion.existing_check_id);if(existing)loadRecord(existing);}}>恢复当前节点检查</button>}
    </section>}
    <label className="rule-field">指定观察者账号（可选）<input aria-label="观察者账号" value={observer} onChange={e=>setObserver(e.target.value)} disabled={locked}/></label>
    <p className="rule-note">指定后，对方可读取本次题目、回答和考查范围，并记录实际评分与观察依据。</p>
    <div className="modal-actions">
      <button className="secondary" disabled={locked||suggestion?.status!=="proposal_ready"||!suggestion.proposal_token} onClick={()=>start(false)}>开始正式检查</button>
      <button className="secondary" disabled={locked||!scope||!nodeId||!observer.trim()||!suggestion||!["unsupported","proposal_ready"].includes(suggestion.status)} onClick={()=>start(true)}>申请人工出题</button>
    </div>
    <label className="rule-field">恢复检查<select aria-label="恢复正式检查" value={record?.check_id??""} disabled={locked}
      onChange={e=>{const r=records.find(r=>r.check_id===e.target.value);if(r)loadRecord(r);}}>
      <option value="">选择记录</option>{records.map(r=><option key={r.check_id} value={r.check_id}>{r.can_review?"待我审核 · ":""}{r.check.question.slice(0,45)} · {r.check.status}</option>)}
    </select></label>
    {record&&<section>
      <p className="check-question">{record.check.question}</p>
      <p className="rule-note">范围：{record.check.scope.coverage.join("、")}；情境：{record.check.scope.context}</p>
      {record.check.status==="draft"&&record.can_review&&<>
        <label className="rule-field">题目<textarea aria-label="人工检查题目" value={question} onChange={e=>setQuestion(e.target.value)}/></label>
        <label className="rule-field">评分标准（每行一项）<textarea aria-label="人工评分标准" value={rubric} onChange={e=>setRubric(e.target.value)}/></label>
        <label className="rule-field">参考答案<textarea aria-label="人工参考答案" value={reference} onChange={e=>setReference(e.target.value)}/></label>
        <label className="rule-field">材料网址（每行一项）<textarea aria-label="人工题目来源" value={sources} onChange={e=>setSources(e.target.value)}/></label>
        <button className="primary" disabled={locked||!question.trim()||!rubric.trim()||!reference.trim()||!sources.trim()}
          onClick={()=>void run(`/checks/${record.check_id}/question`,{base_check_version:record.check_version,question,choices:[],
            rubric:rubric.split(/\r?\n/).filter(Boolean),reference_answer:reference,sources:sources.split(/\r?\n/).filter(Boolean)},loadRecord)}>保存题目与私有评分标准</button>
      </>}
      {record.check.status==="offered"&&!record.can_review&&<>
        <label className="rule-field">我的答案<textarea aria-label="正式检查答案" value={answer} onChange={e=>setAnswer(e.target.value)} disabled={locked}/></label>
        <label className="rule-field">作答帮助<select aria-label="正式检查帮助" value={help} onChange={e=>setHelp(e.target.value)} disabled={locked}>
          <option value="none_reported">自述未使用帮助</option><option value="tutor">使用站内答疑</option><option value="external">使用外部帮助</option><option value="unknown">不确定</option></select></label>
        <div className="modal-actions"><button className="secondary" disabled={locked} onClick={()=>void run(`/checks/${record.check_id}/decline`,{},async()=>loadRecord(await api.read(`/checks/${record.check_id}`)))}>拒绝检查</button>
          <button className="primary" disabled={locked||!answer.trim()} onClick={()=>void run(`/checks/${record.check_id}/answers`,{answer,help_used:help},async()=>loadRecord(await api.read(`/checks/${record.check_id}`)))}>提交检查答案</button></div>
      </>}
      {record.outcome&&<p role="status">{({passed:"本题通过",failed:"本题未通过",inconclusive:"暂无法判定"})[record.outcome.result]} · {({unknown:"独立性尚未核验",assisted:"帮助下作答",independent:"已记录独立观察"})[record.outcome.independence]}。结果仅覆盖题目范围。</p>}
      {record.can_review&&record.check.status==="answered"&&<>
        <p>原始答案：{record.answer?.answer}；作答帮助：{record.answer?.help_used}</p>
        {record.review_materials&&<div className="rule-note"><p>评分标准：{record.review_materials.rubric.join("；")}</p><p>参考答案：{record.review_materials.reference_answer}</p>
          {record.review_materials.sources.map(url=><p key={url}><a href={url} target="_blank" rel="noreferrer">阅读评分材料</a></p>)}</div>}
        <label className="rule-field">评分决定<select aria-label="人工检查决定" value={result} onChange={e=>setResult(e.target.value)}><option value="passed">通过</option><option value="failed">未通过</option><option value="inconclusive">无法判定</option></select></label>
        <label><input type="checkbox" checked={observed} onChange={e=>setObserved(e.target.checked)}/>我实际完整观察了独立作答过程</label>
        <label className="rule-field">逐项评分与观察依据<textarea aria-label="检查审核依据" value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <button className="primary" disabled={locked||!reason.trim()} onClick={()=>void run(`/checks/${record.check_id}/review`,{base_check_version:record.check_version,result,observed_independently:observed,explanation:reason},loadRecord)}>提交审核决定</button>
      </>}
    </section>}
    <h3>跨目标能力复用</h3>
    <label className="rule-field">来源目标<select aria-label="能力来源目标" value={sourceGoal} disabled={locked} onChange={e=>{setSourceGoal(e.target.value);setSourceNode("");}}>
      <option value="">选择另一个目标</option>{trees.filter(t=>t.goal.goal_id!==goalId).map(t=><option value={t.goal.goal_id} key={t.goal.goal_id}>{t.goal.spec.title}</option>)}</select></label>
    <label className="rule-field">来源节点<select aria-label="能力来源节点" value={sourceNode} disabled={locked} onChange={e=>setSourceNode(e.target.value)}><option value="">选择节点</option>
      {source?.graph?.nodes.map(n=><option key={n.node_id} value={n.node_id}>{n.title} · {n.scope.coverage.join("、")}</option>)}</select></label>
    {chosenSource&&!compatible&&<p className="rule-note">范围、深度或情境不同，请先完成正确的范围对齐。</p>}
    <button className="secondary" disabled={locked||!compatible||!source||!target} onClick={()=>void run("/capability-transfers",{
      source_goal_id:sourceGoal,source_node_id:sourceNode,target_goal_id:goalId,target_node_id:nodeId,
      source_goal_version:source!.goal.goal_version,source_graph_version:source!.goal.graph_version,target_goal_version:target!.goal.goal_version,target_graph_version:target!.goal.graph_version,
    })}>确认复用相同范围的自述</button>
    {links.filter(l=>l.target_goal_id===goalId).map(l=><div className="rule-note" key={l.transfer_id}><p>{l.source_scope.coverage.join("、")} · {l.status} · {l.reviewed_equivalence?"范围已审核":"仅复用自述"}</p>
      {l.status==="active"&&<><button disabled={locked} className="secondary" onClick={()=>void run(`/capability-transfers/${l.transfer_id}/revoke`,{})}>撤销这项复用</button>
        {!l.reviewed_equivalence&&<><label className="rule-field">范围等价审核依据<input aria-label={`范围审核依据 ${l.transfer_id}`} value={mappingReason} onChange={e=>setMappingReason(e.target.value)}/></label>
          <p>指定审核者可确认范围等价；复用独立检查还需有效观察证据。</p>
          <button disabled={locked||!mappingReason.trim()} className="secondary" onClick={()=>void run(`/capability-transfers/${l.transfer_id}/review`,{
            source_graph_version:l.source_graph_version,target_graph_version:l.target_graph_version,rationale:mappingReason,
          })}>提交范围等价审核</button></>}
      </>}</div>)}
    <h3>完整学习记录与导出</h3>
    <label><input type="checkbox" checked={includeRecords} disabled={busy} onChange={e=>{setIncludeRecords(e.target.checked);setHistory(null);}}/>包含学习记录、练习答案与个人说明</label>
    <div className="modal-actions"><button className="secondary" disabled={busy||!goalId} onClick={()=>void readHistory()}>读取完整学习记录</button>
      <button className="secondary" disabled={!history||busy||history.goal_id!==goalId||history.records_included!==includeRecords||history.agent_practices===undefined} onClick={()=>{
        const blob=new Blob([JSON.stringify(history,null,2)],{type:"application/json"});const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download="skillsmap-learning-history.json";a.click();URL.revokeObjectURL(url);
      }}>下载学习记录 JSON</button></div>
    {history&&<LearningHistoryRecords history={history}/>}
  </Modal>;
}
