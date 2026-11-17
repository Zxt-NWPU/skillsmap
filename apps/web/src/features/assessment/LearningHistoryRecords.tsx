import type { LearningHistory } from "../../../../../packages/contracts/api/contracts";
import { responseLabel } from "./practice-forms";

/** Show the same saved records as the JSON, without treating feedback as mastery. */
export default function LearningHistoryRecords({ history }: { history: LearningHistory }) {
  const ai = history.agent_practices ?? [];
  return <section aria-label="导出记录预览">
    <p>{`自述/检查事件 ${history.learner_events.length}，正式检查 ${history.formal_checks.length}，规则练习 ${history.rule_practices.length}，AI练习记录 ${ai.filter(r => r.practice.activity !== "project").length}，项目实践记录 ${ai.filter(r => r.practice.activity === "project").length}。`}</p>
    {history.agent_practices === undefined && <p className="rule-error" role="alert">当前服务未提供AI练习与项目记录，请更新服务后重新读取。</p>}
    {history.rule_practices.map(p => <details key={p.practice_id}><summary>练习 · {p.check.question} · {p.check.status}</summary>
      <p>{p.answer?.answer}；{p.outcome?.result}；{p.outcome?.independence}</p></details>)}
    {ai.length > 0 && <p className="rule-note">题目与反馈分别保存，包含已归档对话和历史知识点。AI反馈不等于独立掌握。</p>}
    {ai.map(entry => {
      const r = entry.practice;
      return <details className="learning-history-record" key={`${entry.conversation_id}:${entry.message_id}:${r.record_id}`}>
        <summary>{r.activity === "project" ? "项目实践" : "AI练习"} · {r.stage === "question" ? "题目" : "反馈"} · {r.question.slice(0, 90)}</summary>
        <p>{entry.context_title ?? entry.node_id ?? "目标练习"} · {new Date(r.created_at).toLocaleString()}</p>
        <p className="rule-note">目标版本 {entry.goal_version ?? "未记录"} · 地图版本 {entry.graph_version ?? "未记录"} ·
          {r.validity?.status === "current" ? "适用于当前范围" : "需重新核对适用范围"}</p>
        <p>考查范围：{r.coverage.join("、")}</p>
        <pre className="learning-history-text">{r.instructions ?? r.question}</pre>
        {r.items?.map(item => <p key={item.item_id}>{item.prompt}
          {item.options && `（${item.options.map(option => option.text).join("；")}）`}</p>)}
        {r.responses?.map(response => {
          const item = r.items?.find(item => item.item_id === response.item_id);
          return <pre className="learning-history-text" key={response.item_id}>我的作答：{item ? responseLabel(item, response.answer) : JSON.stringify(response.answer)}</pre>;
        })}
        {!r.responses && r.answer !== null && <pre className="learning-history-text">我的作答：{r.answer}</pre>}
        {r.stage === "feedback" && <>
          <p>{r.independence === "assisted" ? "用过提示或帮助" : "独立性未核验"}</p>
          <p>{r.feedback}</p>
          {r.item_feedback?.map(item => <p key={item.item_id}>{item.feedback}{item.misconception && `；需厘清：${item.misconception}`}{item.next_step && `；下一步：${item.next_step}`}</p>)}
        </>}
      </details>;
    })}
  </section>;
}
