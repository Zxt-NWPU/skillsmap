// Synthetic UI-only fixture. Imported by agent-round-folding.mjs, never the application entry.
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import AgentPane from "../src/features/tutor/AgentPane";
import type { AgentAction, AgentConversation, AgentPracticeRecord, ExecutionTrace } from "../../../packages/contracts/api/contracts";
import AgentPracticeDialog from "../src/features/assessment/AgentPracticeDialog";
import "../src/styles/base.css";
import "../src/themes/index.css";
import "../src/themes/game/tokens.css";
declare global { interface Window { advanceRound: () => void; openQuizFailure: () => void; quizAttempts: number } }
document.documentElement.dataset.theme = "game";
document.documentElement.dataset.themeBase = "game";
document.documentElement.dataset.themeLayout = "atlas";
document.documentElement.dataset.colorScheme = "dark";
function Harness() {
  const [version, setVersion] = useState(0);
  const [quiz, setQuiz] = useState(false);
  window.openQuizFailure = () => setQuiz(true);
  window.advanceRound = () => setVersion(v => v + 1);
  const active = version < 3;
  const first: ExecutionTrace["steps"][number] = {stage:"planning",attempt:1,
    status:version<2?"running":"passed",codes:[],
    reasoning_text:"合成第一轮：核对问题。"+(version>0?"继续核对已有基础。":"")};
  const second: ExecutionTrace["steps"][number] = {stage:"review",attempt:2,
    status:version<3?"running":"passed",codes:[],reasoning_text:"合成第二轮：复查安排。"};
  const execution: ExecutionTrace = {max_model_calls:6,model_calls:version<2?1:2,
    steps:version<2?[first]:[first,second]};
  const action: AgentAction = {action_id:"synthetic-action",kind:"answer",status:active?"queued":"completed",
    job_id:"synthetic-job",data:{},title:"",node_id:null,patch_id:null,goal_conversation_id:null,instruction:""};
  const noop=()=>{};
  if (quiz) return <QuizFailure/>;
  return <AgentPane title="" style="用直觉和类比" setStyle={noop}
    messages={[{id:"synthetic-reply",role:"assistant",text:active?"":"正式回答",execution,actions:[action]}]}
    mode="live" error="" image={null} onAttach={async()=>{}} onClearImage={noop}
    visionReady searchReady={false} useSearch={false} onSearch={noop}
    message="" setMessage={noop} busy={active} processing={active} canCancel={active}
    onCancel={noop} onSend={noop} onClose={noop} onNewGoal={noop}
    width={700} minWidth={400} maxWidth={1000} onWidth={noop} onReset={noop}
    execution={execution} executionJobId="synthetic-job"/>;
}
function QuizFailure() {
  const [busy,setBusy]=useState(false);
  const [conversation,setConversation]=useState<AgentConversation>({conversation_id:"quiz-thread",goal_id:"quiz-goal",conversation_version:1,
    title:"合成练习",updated_at:"2026-10-13T00:00:00Z",goal_conversation_id:null,runs:[],messages:[{
    message_id:"question-message",role:"assistant",content:"",node_id:"quiz-node",context_title:null,created_at:"2026-10-13T00:00:00Z",
    actions:[{action_id:"question-action",kind:"practice",status:"completed",title:"",node_id:"quiz-node",job_id:null,patch_id:null,goal_conversation_id:null,instruction:"",
    data:{practice:{record_id:"question-record",question_id:"quiz-question",stage:"question",goal_id:"quiz-goal",question:"### 列表练习\n\n1. 写出结果。\n\n```python\nlen([1, 2, 3])\n```\n\n2. 解释为什么。",coverage:["列表"],created_at:"2026-10-13T00:00:00Z",feedback:null,outcome:null,answer:null,independence:"unknown",grading_mode:"ai_feedback"}}}]}]});
  return <AgentPracticeDialog owner="quiz-owner" goalId="quiz-goal" nodeId="quiz-node" title="列表" conversation={conversation}
    ready busy={busy} error="" onClose={()=>{}} onRefresh={async()=>{}}
    onSend={async(text,turn)=>{
      window.quizAttempts=(window.quizAttempts||0)+1;
      const attempt=window.quizAttempts;setBusy(true);
      try {
        await new Promise(resolve=>setTimeout(resolve,200));
        if(attempt===1)throw new Error("Synthetic failure");
        const practice: AgentPracticeRecord={record_id:"feedback-"+attempt,question_id:attempt===2?"other-question":"quiz-question",stage:"feedback",question:"原题",goal_id:"quiz-goal",coverage:["列表"],created_at:"2026-10-13T00:00:00Z",answer:text,feedback:attempt===2?"错误题目的反馈":"**结果正确。** 共有三个元素。",outcome:"looks_correct",independence:"unknown",grading_mode:"ai_feedback"};
        if(turn.question_id!=="quiz-question" || turn.stage!=="feedback")throw new Error("Question binding missing");
        setConversation(current=>({...current,conversation_version:current.conversation_version+1,messages:[...current.messages,{message_id:practice.record_id,role:"assistant",content:"",node_id:"quiz-node",context_title:null,created_at:practice.created_at,actions:[{action_id:practice.record_id,kind:"practice",status:"completed",title:"",job_id:null,node_id:"quiz-node",patch_id:null,goal_conversation_id:null,instruction:"",data:{practice}}]}]}));
      }finally{setBusy(false);}
    }}/>
}
createRoot(document.getElementById("root")!).render(<Harness/>);
