import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, LoaderCircle, PenLine, RotateCcw } from "lucide-react";
import type { AgentConversation, AgentPracticeRecord, ExecutionTrace } from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import ExecutionProgress from "../tutor/ExecutionProgress";
import "./agent-practice.css";
const MarkdownAnswer = lazy(() => import("../tutor/MarkdownAnswer"));
export type PracticeDraft = {question_id: string; answer: string; help_used: boolean};

/** The existing background Agent owns questions/review/storage; this is a form, not a chat. */
export default function AgentPracticeDialog(p: {
  goalId: string; nodeId: string; title: string;
  conversation: AgentConversation | null;
  ready: boolean; busy: boolean; error: string; execution?: ExecutionTrace;
  onSend: (text: string, instruction: string) => Promise<unknown>;
  initialDraft?: PracticeDraft;
  onClose: (draft?: PracticeDraft) => void; onRefresh: () => Promise<void>;
}) {
  const records = useMemo(() => (p.conversation?.messages ?? [])
    .filter(m => m.node_id === p.nodeId)
    .flatMap(m => m.actions.filter(a => a.status === "completed" && a.kind === "practice")
      .map(a => a.data.practice as AgentPracticeRecord | undefined))
    .filter((r): r is AgentPracticeRecord => Boolean(r && r.goal_id === p.goalId)),
    [p.conversation, p.nodeId, p.goalId]);
  const [questionId, setQuestionId] = useState<string | null>(p.initialDraft?.question_id ?? null);
  const [answer, setAnswer] = useState(p.initialDraft?.answer ?? "");
  const [helpUsed, setHelpUsed] = useState(p.initialDraft?.help_used ?? false);
  const [phase, setPhase] = useState<"idle" | "question" | "feedback">("idle");
  const [settled, setSettled] = useState(false);
  const [localError, setLocalError] = useState("");
  const before = useRef(new Set<string>());
  const lock = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const question = records.find(r => r.stage === "question" && r.question_id === questionId);
  const feedback = [...records].reverse().find(r => r.stage === "feedback" && r.question_id === questionId);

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

  const run = async (kind: "question" | "feedback", text: string, instruction: string) => {
    if (p.busy || !p.ready || lock.current) return;
    lock.current = true;
    before.current = new Set(records.map(r => r.record_id));
    setPhase(kind); setSettled(false); setLocalError("");
    try { await p.onSend(text, instruction); }
    catch { if (mounted.current) setLocalError("暂时无法完成，请稍后再试。"); }
    finally { if (mounted.current) setSettled(true); }
  };
  const start = () => {
    if (p.busy || lock.current) return;
    setAnswer(""); setHelpUsed(false);
    void run("question", `请围绕「${p.title}」给我一道适合当前基础的简短练习，最多两个小问。`,
      "这是独立答题面板。请用 practice 的 question 行动保存题目，question 用 Markdown 排版。先复查题目是否明确、可回答、覆盖当前节点；不要给答案，不修改地图，不新增目标，也不要用闲聊替代题目。");
  };
  const submit = () => {
    if (!question || !answer.trim()) return;
    void run("feedback", answer,
      `这是练习 ${question.question_id} 的原回答。请用 practice 的 feedback 行动保存，answer_quote 使用这份原回答。逐项核对并复查评分依据，给出简短解释和一个改进建议；不要另出题或修改地图。用户勾选的帮助情况：${helpUsed ? "使用了提示或资料" : "未报告使用帮助"}。`);
  };
  const working = phase !== "idle" || p.busy;
  const close = () => p.onClose(question && !feedback
    ? {question_id:question.question_id,answer,help_used:helpUsed} : undefined);
  return <Modal title={`小练习 · ${p.title}`} onClose={close} className="agent-practice" wide>
    <div className="practice-heading"><PenLine size={17}/><span>{feedback ? "作答反馈" : question ? "独立作答" : "练一小步"}</span></div>
    <ExecutionProgress value={p.execution} active={working} compact/>
    {(p.error || localError) && <div className="practice-notice" role="alert">
      <p>{p.error || localError}</p><button className="text-button" onClick={() => void p.onRefresh()}>刷新进度</button>
    </div>}
    {!question && <p className="practice-intro">围绕这个知识点，做一道适合你的短练习。</p>}
    {question && <section className="practice-question" aria-label="练习题目"><Suspense fallback={<p>{question.question}</p>}><MarkdownAnswer text={question.question}/></Suspense></section>}
    {question && !feedback && <form onSubmit={event => { event.preventDefault(); submit(); }}>
      <label className="practice-answer-label" htmlFor="practice-answer">你的答案</label>
      <textarea id="practice-answer" aria-label="练习答案" value={answer} rows={6}
        placeholder="写下你的解法、代码或推导…" disabled={working}
        onChange={event => setAnswer(event.target.value)}/>
      <label className="practice-help"><input type="checkbox" checked={helpUsed}
        disabled={working} onChange={event => setHelpUsed(event.target.checked)}/>我使用了提示或资料</label>
      <div className="modal-actions"><button className="secondary" type="button" onClick={close}>稍后作答</button>
        <button className="primary" type="submit" disabled={working || !p.ready || !answer.trim()}>
          {working && <LoaderCircle size={15} className="spin"/>}{phase === "feedback" ? "正在批改" : "提交答案"}
        </button></div>
    </form>}
    {feedback && <section className="practice-feedback" aria-label="作答反馈">
      <h3><CheckCircle2 size={18}/>{feedback.outcome === "looks_correct" ? "这次答得不错" : feedback.outcome === "needs_work" ? "还有一点需要巩固" : "一起再核对一下"}</h3>
      <details className="practice-original"><summary>查看我的作答</summary><p>{answer || feedback.answer}</p></details>
      <Suspense fallback={<p>{feedback.feedback}</p>}><MarkdownAnswer text={feedback.feedback ?? ""}/></Suspense><small>AI 反馈，只反映本次题目范围。</small>
    </section>}
    {(!question || feedback) && <div className="modal-actions">
      <button className="secondary" onClick={close}>{feedback ? "继续学习" : "稍后再练"}</button>
      <button className="primary" disabled={working || !p.ready} onClick={start}>
        {working ? <LoaderCircle size={15} className="spin"/> : <RotateCcw size={15}/>}
        {phase === "question" ? "正在准备题目" : feedback ? "换一道题" : "开始练习"}
      </button></div>}
    {!p.ready && <p className="practice-notice">对话服务暂不可用，请稍后再试。</p>}
  </Modal>;
}
