// Synthetic UI-only fixture. Imported by agent-round-folding.mjs, never the application entry.
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import AgentPane from "../src/features/tutor/AgentPane";
import ExecutionProgress from "../src/features/tutor/ExecutionProgress";
import type { AgentAction, AgentConversation, AgentPracticeItem, AgentPracticeRecord, AgentPracticeTurn, ExecutionTrace } from "../../../packages/contracts/api/contracts";
import AgentPracticeDialog from "../src/features/assessment/AgentPracticeDialog";
import "../src/styles/base.css";
import "../src/themes/index.css";
import "../src/themes/game/tokens.css";
import "../src/themes/water/tokens.css";
import "../src/themes/galaxy/tokens.css";
import "../src/themes/cosmos/tokens.css";
declare global { interface Window { advanceRound: () => void; openQuizFailure: () => void; quizAttempts: number; searchCase: (value:string) => void;
  openTypedQuiz:(kind:string)=>void; staleQuiz:()=>void; typedAttempts:number; typedSubmission?:{text:string;turn:AgentPracticeTurn} } }
document.documentElement.dataset.theme = "game";
document.documentElement.dataset.themeBase = "game";
document.documentElement.dataset.themeLayout = "atlas";
document.documentElement.dataset.colorScheme = "dark";
function Harness() {
  const [version, setVersion] = useState(0);
  const [quiz, setQuiz] = useState(false);
  const [typed,setTyped]=useState("");
  const [search,setSearch]=useState("");
  window.searchCase=setSearch;
  window.openTypedQuiz=kind=>setTyped(kind);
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
  if(search) {
    const statuses: ExecutionTrace["steps"][number]["status"][] = search === "failed" ? ["failed"] : search === "partial" ? ["passed", "failed"] : ["failed", "passed"];
    return <ExecutionProgress compact value={{max_model_calls:3,model_calls:2,
      steps:statuses.map((status,i)=>({stage:"search",attempt:i+1,status,codes:status === "failed" ? ["source"] : []}))}}/>;
  }
  if(typed.startsWith("project-"))return <ProjectQuiz key={typed} mode={typed}/>;
  if(typed)return <TypedQuiz key={typed} kind={typed}/>;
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
const projectInstructions = "## 项目目标\n读取响应时间，比较填充前后的均值。\n\n## 样例数据\n```csv\ncase_id,latency_ms\nTC-01,120\nTC-02,\nTC-03,150\n```\n\n## 检查标准\n保留原列，说明缺失值和两种均值的差异。";
function ProjectQuiz({mode}:{mode:string}) {
  const preparing=mode==="project-preparing";
  const q:AgentPracticeRecord={record_id:"project-record",question_id:"project-question",goal_id:"project-goal",
    stage:"question",question:"请清洗qa_latency.csv。",coverage:["缺失值"],created_at:"2026-11-16T00:00:00Z",
    feedback:null,outcome:null,answer:null,independence:"unknown",grading_mode:"ai_feedback",activity:"project",
    items:[{item_id:"code",kind:"text",prompt:"提交代码和结果。"}],
    ...(mode==="project-current"?{instructions:projectInstructions}:{} )};
  const action:AgentAction={action_id:"project-action",kind:"practice",status:"completed",title:"项目任务",job_id:null,
    node_id:"project-node",patch_id:null,goal_conversation_id:null,instruction:"",data:{practice:q}};
  const conversation:AgentConversation={conversation_id:"project-thread",goal_id:q.goal_id,conversation_version:1,
    title:"项目",goal_conversation_id:null,runs:[],updated_at:q.created_at,messages:preparing?[]:[
      {message_id:"project-message",role:"assistant",content:mode==="project-current"?"旧摘要":projectInstructions,
        node_id:"project-node",context_title:null,created_at:q.created_at,actions:[action]},
      {message_id:"later-message",role:"assistant",content:"UNRELATED_LATER_ANSWER",node_id:"project-node",
        context_title:null,created_at:q.created_at,actions:[]}]};
  const execution:ExecutionTrace={max_model_calls:6,model_calls:1,steps:[{stage:"planning",attempt:1,status:"running",
    codes:[],reasoning_text:"PRIVATE_ANSWER_KEY: option C",summary:"PRIVATE_ANSWER_KEY: median=30"}]};
  return <AgentPracticeDialog owner="project-owner" goalId={q.goal_id} nodeId="project-node" title="响应时间清洗"
    activity="project" conversation={conversation} ready busy={preparing} error="" execution={execution}
    onClose={()=>{}} onRefresh={async()=>{}} onSend={async()=>{}}/>;
}
function TypedQuiz({kind}:{kind:string}) {
  const options=[{option_id:"a",text:"名单相加"},{option_id:"b",text:"保留重复"}];
  const items:AgentPracticeItem[]=kind==="choice" ? [
    {item_id:"one",kind:"single_choice",prompt:"选择一个操作。",options},
    {item_id:"truth",kind:"boolean",prompt:"列表只能存储一个元素。"}] : [
    {item_id:"many",kind:"multiple_choice",prompt:"选择适合的操作。",options},
    {item_id:"explain",kind:"text",prompt:"用一段代码解释。"}];
  const q:AgentPracticeRecord={record_id:"typed-question-"+kind,question_id:"typed-q-"+kind,goal_id:"typed-goal",
    stage:"question",question:"完成下面两个小问。",items,coverage:["列表"],created_at:"2026-10-13T00:00:00Z",
    feedback:null,outcome:null,answer:null,independence:"unknown",grading_mode:"ai_feedback"};
  const action=(record:AgentPracticeRecord):AgentAction=>({action_id:record.record_id,kind:"practice",status:"completed",title:"",
    job_id:null,node_id:"typed-node",patch_id:null,goal_conversation_id:null,instruction:"",data:{practice:record}});
  const [conversation,setConversation]=useState<AgentConversation>({conversation_id:"typed-thread-"+kind,goal_id:"typed-goal",
    conversation_version:1,title:"分项练习",goal_conversation_id:null,runs:[],updated_at:q.created_at,
    messages:[{message_id:q.record_id,role:"assistant",content:"",node_id:"typed-node",context_title:null,created_at:q.created_at,actions:[action(q)]}]});
  const [busy,setBusy]=useState(false);
  window.staleQuiz=()=>setConversation(c=>({...c,messages:c.messages.map(m=>({...m,actions:m.actions.map(a=>({...a,
    data:{...a.data,practice:{...(a.data.practice as AgentPracticeRecord),validity:{status:'needs_recheck',reason:'content_changed',method:'node-content-v1'}}}}))}))}));
  return <AgentPracticeDialog owner="typed-owner" goalId="typed-goal" nodeId="typed-node" title="列表" conversation={conversation}
    ready busy={busy} error="" onClose={()=>{}} onRefresh={async()=>{}}
    onSend={async(text,turn)=>{
      window.typedAttempts=(window.typedAttempts||0)+1;window.typedSubmission={text,turn};setBusy(true);
      try {
        await new Promise(resolve=>setTimeout(resolve,150));
        if(window.typedAttempts===1)throw new Error("Synthetic typed failure");
        const feedback:AgentPracticeRecord={...q,record_id:"typed-feedback-"+kind,stage:"feedback",answer:text,responses:turn.responses,
          feedback:"逐题核对完成。",outcome:"needs_work",item_feedback:items.map((item,index)=>({item_id:item.item_id,
            outcome:index===0 ? "looks_correct" : "needs_work",feedback:index===0 ? "这一部分理解正确。" : "这部分需要再核对。",
            coverage:["列表"],evidence_status:"unverified",...(index===1 ? {misconception:"区分元素和容器。",next_step:"换一个场景判断。"} : {})}))};
        setConversation(c=>({...c,conversation_version:c.conversation_version+1,messages:[...c.messages,
          {message_id:feedback.record_id,role:"assistant",content:"",node_id:"typed-node",context_title:null,created_at:q.created_at,actions:[action(feedback)]}]}));
      }finally{setBusy(false);}
    }}/>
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
