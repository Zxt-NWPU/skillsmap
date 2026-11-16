import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, LoaderCircle, PenLine, RotateCcw } from "lucide-react";
import type { AgentConversation, AgentPracticeRecord, AgentPracticeResponse, AgentPracticeTurn, ExecutionTrace } from "../../../../../packages/contracts/api/contracts";
import PracticeFields from "./PracticeFields";
import { completeResponses, responseLabel, responseMessage } from "./practice-forms";
import Modal from "../../shared/components/Modal";
import { practiceInstructions } from "./practice-instructions";
import "./agent-practice.css";
const MarkdownAnswer = lazy(() => import("../tutor/MarkdownAnswer"));
import { draftKey, readDraft, writeDraft, type PracticeDraft } from "./practice-draft";
export type { PracticeDraft } from "./practice-draft";

/** The existing background Agent owns questions/review/storage; this is a form, not a chat. */
export default function AgentPracticeDialog(p: {
  owner: string; goalId: string; nodeId: string; title: string;
  activity?: "exercise" | "project";
  conversation: AgentConversation | null;
  ready: boolean; busy: boolean; error: string; execution?: ExecutionTrace;
  onSend: (text: string, turn: AgentPracticeTurn) => Promise<unknown>;
  initialDraft?: PracticeDraft;
  onClose: (draft?: PracticeDraft) => void; onRefresh: () => Promise<void>;
}) {
  const activity=p.activity ?? "exercise", project=activity==="project";
  const records = useMemo(() => (p.conversation?.messages ?? [])
    .filter(m => m.node_id === p.nodeId)
    .flatMap(m => m.actions.filter(a => a.status === "completed" && a.kind === "practice")
      .map(a => a.data.practice as AgentPracticeRecord | undefined))
    .filter((r): r is AgentPracticeRecord => Boolean(r && r.goal_id === p.goalId && (r.activity ?? "exercise")===activity)),
    [p.conversation, p.nodeId, p.goalId, activity]);
  const storageKey=draftKey(p.owner, p.goalId, p.nodeId, p.conversation?.conversation_id ?? "",activity);
  const [restored] = useState(() => (p.initialDraft?.activity ?? "exercise")===activity ? p.initialDraft ?? readDraft(storageKey) : readDraft(storageKey));
  const [questionId, setQuestionId] = useState<string | null>(restored?.question_id ?? null);
  const [answer, setAnswer] = useState(restored?.answer ?? "");
  const [responses,setResponses]=useState<AgentPracticeResponse[]>(restored?.responses ?? []);
  const [helpUsed, setHelpUsed] = useState(restored?.help_used ?? false);
  const [phase, setPhase] = useState<"idle" | "question" | "feedback">("idle");
  const [settled, setSettled] = useState(false);
  const [localError, setLocalError] = useState("");
  const before = useRef(new Set<string>());
  const lock = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const question = records.find(r => r.stage === "question" && r.question_id === questionId);
  const instructions = question ? practiceInstructions(question, p.conversation, p.nodeId) : "";
  const feedback = [...records].reverse().find(r => r.stage === "feedback" && r.question_id === questionId);
  const stale=question?.validity?.status==="needs_recheck" || feedback?.validity?.status==="needs_recheck";
  useEffect(() => {
    if (feedback) writeDraft(storageKey);
    else if (question) writeDraft(storageKey, {question_id:question.question_id,answer,help_used:helpUsed,
      ...(question.items ? {responses} : {})});
  }, [storageKey, question, feedback, answer, responses, helpUsed]);

  useEffect(() => {
    if (phase === "question") {
      const next = [...records].reverse().find(r => r.stage === "question" && !before.current.has(r.record_id));
      if (next) { setQuestionId(next.question_id); setPhase("idle"); lock.current = false; }
    } else if (phase === "feedback") {
      if (feedback && !before.current.has(feedback.record_id)) { setPhase("idle"); lock.current = false; }
    } else if (!questionId) {
      const latest = [...records].reverse().find(r => r.stage === "question");
      if (latest) setQuestionId(latest.question_id);
    }
    if (phase !== "idle" && settled && !p.busy) {
      const found = phase === "question"
        ? records.some(r => r.stage === "question" && !before.current.has(r.record_id))
        : Boolean(feedback && !before.current.has(feedback.record_id));
      if (!found) { setPhase("idle"); lock.current = false; setLocalError(phase === "feedback"
        ? "这次没有完成，请稍后再试。你的答案已保留。" : "题目暂时没有准备好，请稍后再试。"); }
    }
  }, [records, phase, questionId, feedback, settled, p.busy]);

  const run = async (kind: "question" | "feedback", text: string, turn: AgentPracticeTurn) => {
    if (p.busy || !p.ready || lock.current) return;
    lock.current = true;
    before.current = new Set(records.map(r => r.record_id));
    setPhase(kind); setSettled(false); setLocalError("");
    try { await p.onSend(text, turn); }
    catch { if (mounted.current) setLocalError("暂时无法完成，请稍后再试。"); }
    finally { if (mounted.current) setSettled(true); }
  };
  const start = () => {
    if (p.busy || lock.current) return;
    setQuestionId(null); setAnswer(""); setResponses([]); setHelpUsed(false); writeDraft(storageKey);
    void run("question", project ? `围绕「${p.title}」安排一个我能实际完成的小项目，写清楚目标、交付物和检查标准；最多两个文本交付项。` : `请围绕「${p.title}」给我一道适合当前基础的简短练习，最多两个小问。${feedback && !stale ? "参考已经保存的逐题反馈，优先核对薄弱点，选择合适题型和难度，不重复照抄原题。" : ""}`,
      {stage:"question",question_id:null,help_used:false,...(project?{activity:"project" as const}:{})});
  };
  const submit = () => {
    if (!question || stale) return;
    const typed=question.items ? completeResponses(question.items,responses) : undefined;
    if (question.items ? !typed : !answer.trim()) return;
    if (typed && [...responseMessage(typed)].length>8000) return;
    void run("feedback", typed ? responseMessage(typed) : answer,
      {stage:"feedback",question_id:question.question_id,help_used:helpUsed,...(typed ? {responses:typed} : {}),...(project?{activity:"project" as const}:{})});
  };
  const complete=question?.items ? completeResponses(question.items,responses) : undefined;
  const tooLong=Boolean(complete && [...responseMessage(complete)].length>8000);
  const canSubmit=!stale && (question?.items ? Boolean(complete) && !tooLong : Boolean(answer.trim()));
  const working = phase !== "idle" || p.busy;
  const close = () => p.onClose(question && !feedback
    ? {question_id:question.question_id,answer,help_used:helpUsed,...(question.items ? {responses} : {}),...(project?{activity:"project" as const}:{})} : undefined);
  return <Modal title={`${project?"项目实践":"小练习"} · ${p.title}`} onClose={close} className="agent-practice" wide>
    <div className="practice-heading"><PenLine size={17}/><span>{project ? feedback ? "作品反馈" : question ? "提交作品" : "动手实践" : feedback ? "作答反馈" : question ? "独立作答" : "练一小步"}</span></div>
    {working && <p className="practice-progress" role="status"><LoaderCircle size={15} className="spin"/>
      {phase === "feedback" ? (project ? "正在检查作品…" : "正在检查答案…")
        : (project ? "正在准备项目…" : "正在准备练习…")}</p>}
    {stale && <p className="practice-review-hint" role="status">知识点已更新，原题与作答仍可查看。换一道题继续练习。</p>}
    {(p.error || localError) && <div className="practice-notice" role="alert">
      <p>{p.error || localError}</p><button className="text-button" onClick={() => void p.onRefresh()}>刷新进度</button>
    </div>}
    {!question && <p className="practice-intro">{project?"做一个小作品，把这个知识点用起来。":"围绕这个知识点，做一道适合你的短练习。"}</p>}
    {question && <section className="practice-question" aria-label="练习题目"><Suspense fallback={<p>{instructions}</p>}><MarkdownAnswer text={instructions}/></Suspense></section>}
    {question && !feedback && <form onSubmit={event => { event.preventDefault(); submit(); }}>
      {question.items ? <PracticeFields items={question.items} responses={responses} disabled={working} onChange={setResponses}/> : <>
      <label className="practice-answer-label" htmlFor="practice-answer">你的答案</label>
      <textarea id="practice-answer" aria-label="练习答案" value={answer} rows={6}
        placeholder="写下你的解法、代码或推导…" disabled={working}
        onChange={event => setAnswer(event.target.value)}/></>}
      <label className="practice-help"><input type="checkbox" checked={helpUsed}
        disabled={working} onChange={event => setHelpUsed(event.target.checked)}/>我使用了提示或资料</label>
      {tooLong && <p className="practice-notice" role="alert">答案较长，请精简后再提交。已填写的内容会保留。</p>}
      <div className="modal-actions"><button className="secondary" type="button" onClick={close}>稍后作答</button>
        <button className="primary" type="submit" disabled={working || !p.ready || !canSubmit}>
          {working && <LoaderCircle size={15} className="spin"/>}{phase === "feedback" ? "正在检查" : project?"提交作品":"提交答案"}
        </button></div>
    </form>}
    {feedback && <section className="practice-feedback" aria-label="作答反馈">
      <h3><CheckCircle2 size={18}/>{feedback.outcome === "looks_correct" ? "这次答得不错" : feedback.outcome === "needs_work" ? "还有一点需要巩固" : "一起再核对一下"}</h3>
      <details className="practice-original"><summary>查看我的作答</summary>
        {feedback.items && feedback.responses ? feedback.items.map((item,index)=>{
          const response=feedback.responses?.find(r=>r.item_id===item.item_id);
          return <p key={item.item_id}>第{index+1}题：{response ? responseLabel(item,response.answer) : ""}</p>;
        }) : <p>{answer || feedback.answer}</p>}
      </details>
      <Suspense fallback={<p>{feedback.feedback}</p>}><MarkdownAnswer text={feedback.feedback ?? ""}/></Suspense>
      {feedback.item_feedback && <div className="practice-item-feedback">{feedback.items?.map((item,index)=>{
        const part=feedback.item_feedback?.find(f=>f.item_id===item.item_id);
        if(!part)return null;
        return <section key={part.item_id} data-outcome={part.outcome} aria-label={`第 ${index+1} 题反馈`}>
          <h4>第 {index+1} 题 · {part.outcome==="looks_correct" ? "理解正确" : part.outcome==="needs_work" ? "需要巩固" : "还需核对"}</h4>
          <Suspense fallback={<p>{part.feedback}</p>}><MarkdownAnswer text={part.feedback}/></Suspense>
          {part.misconception && <p className="practice-gap">需厘清：{part.misconception}</p>}
          {part.next_step && <p className="practice-next">接下来：{part.next_step}</p>}
          <small>{part.coverage.join(" · ")}</small>
        </section>;
      })}</div>}
    </section>}
    {(!question || feedback || stale) && <div className="modal-actions">
      <button className="secondary" onClick={close}>{feedback ? "继续学习" : "稍后再练"}</button>
      <button className="primary" disabled={working || !p.ready} onClick={start}>
        {working ? <LoaderCircle size={15} className="spin"/> : <RotateCcw size={15}/>}
        {phase === "question" ? "正在准备" : project ? feedback?"换个项目":"开始项目" : stale ? "重新练习" : feedback?.item_feedback?.some(f=>f.outcome!=="looks_correct") ? "巩固薄弱点" : feedback ? "换一道题" : "开始练习"}
      </button></div>}
    {!p.ready && <p className="practice-notice">对话服务暂不可用，请稍后再试。</p>}
  </Modal>;
}
