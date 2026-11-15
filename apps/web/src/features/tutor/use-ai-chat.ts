import { useEffect, useRef, useState } from "react";
import type {
  AIChatImage,
  AIChatResponse,
  AIStatus,
  AgentConversation,
  AgentMessage,
  AgentMessagePage,
  AgentAction,
  AgentPracticeTurn,
  ExecutionTrace,
} from "../../../../../packages/contracts/api/contracts";
import {
  BusinessClient,
  BusinessError,
} from "../../shared/api/business-client";
import { publicRequestMessage, type RequestDiagnostic } from "../../shared/components/RequestDiagnostics";
import { explain } from "../../shared/api/mock-service";
import type { Skill } from "../skill-map/skill-graph";
import { assistantAnswerText } from "./answer-text";
import { agentRequestRunId } from "./agent-request-id";

export type AssistantMessage = {
  id?: string;
  role: "user" | "assistant";
  text: string;
  imageName?: string;
  result?: AIChatResponse;
  mock?: boolean;
  contextTitle?: string;
  actions?: AgentAction[];
  execution?: ExecutionTrace;
  omitFromContext?: boolean;
};

const unavailable: AIStatus = {
  enabled: false,
  text_ready: false,
  vision_ready: false,
  search_ready: false,
  text_model: "glm-4.5-air",
  vision_model: "glm-4.6v",
  search_depth: "basic",
};

export default function useAIChat(p: {
  open: boolean;
  cloud: boolean;
  owner: string;
  goalId: string;
  selected: Skill;
  nodeId?: string | null;
  contextRevision?: number;
  style: string;
}) {
  const [api] = useState(() => new BusinessClient());
  const [status, setStatus] = useState<AIStatus>(unavailable);
  const [checking, setChecking] = useState(false);
  const [statusFailed, setStatusFailed] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [diagnostic, setDiagnostic] = useState<RequestDiagnostic | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [cooldown, setCooldown] = useState(0);
  const started = useRef(0),
    retryUntil = useRef(0);
  const [message, setMessage] = useState("");
  const draftRevision = useRef(0);
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [conversation, setConversation] = useState<AgentConversation | null>(
    null,
  );
  const [conversations, setConversations] = useState<AgentConversation[]>([]);
  const conversationRef = useRef<AgentConversation | null>(null);
  const historyCache=useRef<{id:string;items:AgentMessage[];cursor:string|null}|null>(null);
  const [historyCursor,setHistoryCursor]=useState<string|null>(null);
  const [historyLoading,setHistoryLoading]=useState(false);
  const stopAfterAck=useRef(false);
  const dismissedRuns=useRef(new Set<string>());
  const newGoalThread = useRef(false);
  const requestedThread = useRef<string | null>(null);
  const sessionIdentity = useRef(`${p.cloud}:${p.owner}`);
  const [restoring, setRestoring] = useState(false);
  const [image, setImage] = useState<AIChatImage | null>(null);
  // Search is available for every live turn; the Agent decides when to use it.
  const [busy, setBusy] = useState(false);
  const [replyExecution, setReplyExecution] = useState<ExecutionTrace>();
  const [error, setError] = useState("");
  const [serviceHintDismissed, setServiceHintDismissed] = useState(false);
  const sentDraft = useRef<{text:string;image:AIChatImage|null}|null>(null);
  const uncertainAgent = useRef(new Map<string, {owner:string; conversationId:string; key:string; runId:string; fingerprint:string; payload:unknown}>());
  const epoch = useRef(0),
    locked = useRef(false),
    request = useRef<AbortController | null>(null);
  const key = `${p.cloud}:${p.owner}:${p.goalId}`;
  const dismissedKey=p.cloud && p.owner ? `skillsmap.ui.dismissed-agent-runs.v1:${p.owner}` : "";
  useEffect(()=>{
    let ids:unknown=[];
    try { ids=dismissedKey ? JSON.parse(localStorage.getItem(dismissedKey)||"[]") : []; } catch { /* Optional preference. */ }
    dismissedRuns.current=new Set(Array.isArray(ids)?ids.filter((id):id is string=>typeof id==="string" && id.length<=160).slice(-100):[]);
  },[dismissedKey]);
  const threadPreferenceKey = (goalId: string | null) => `skillsmap.ui.agent-thread.v1:${p.owner}:${goalId ?? ""}`;
  const savedThread = () => {
    try { return localStorage.getItem(threadPreferenceKey(p.goalId || null)); } catch { return null; }
  };
  // Actual user selections cancel stale work; automatic graph/layout arrival
  // keeps the request's captured context, including a previously absent node.
  const contextKey = `${key}:${p.cloud && status.agent_mode ? p.contextRevision ?? p.nodeId ?? "" : p.selected.id}`;
  const currentKey = useRef(contextKey);
  currentKey.current = contextKey;
  const listPath =
    "/agent-conversations" +
    (p.goalId ? "?goal_id=" + encodeURIComponent(p.goalId) : "?unbound=true");
  const mode: "live" | "unavailable" | "mock" = statusFailed
    ? "unavailable"
    : status.text_ready
      ? "live"
      : p.cloud && status.agent_mode !== "offline"
        ? "unavailable"
        : "mock";

  useEffect(() => setServiceHintDismissed(false), [key, status.calls_allowed]);

  useEffect(() => {
    const identity = `${p.cloud}:${p.owner}`;
    const keepThread = sessionIdentity.current === identity && Boolean(p.goalId) && conversationRef.current?.goal_id === p.goalId;
    if (identity !== sessionIdentity.current) requestedThread.current = null;
    sessionIdentity.current = identity;
    if (keepThread) return;
    epoch.current++;
    request.current?.abort();
    request.current = null;
    locked.current = false;
    setBusy(false);
    setReplyExecution(undefined);
    sentDraft.current=null;
    setMessage("");
    setMessages([]);
    setConversation(null);
    historyCache.current=null;setHistoryCursor(null);setHistoryLoading(false);stopAfterAck.current=false;
    setConversations([]);
    conversationRef.current = null;
    newGoalThread.current = false;
    setImage(null);
    setError("");
    setDiagnostic(null);
    setCooldown(0);
    retryUntil.current = 0;
    setElapsed(0);
  }, [key]);
  const adoptConversation = (next: AgentConversation) => {
    const current = conversationRef.current;
    if (
      current?.conversation_id === next.conversation_id &&
      current.conversation_version > next.conversation_version
    )
      return;
    conversationRef.current = next;
    // Only the selected ID is a browser preference. Messages remain on the
    // authenticated server, which checks ownership on every restoration.
    if (p.cloud && p.owner) {
      try { localStorage.setItem(threadPreferenceKey(next.goal_id), next.conversation_id); } catch { /* Storage can be disabled. */ }
    }
    setConversation(next);
    const lastRun=next.runs.at(-1);
    if(lastRun?.status==="failed" && !dismissedRuns.current.has(lastRun.run_id))
      setError(publicRequestMessage(lastRun.error || "这轮处理暂时没有完成，已有内容已保留。请稍后继续。",true));
    const cached=historyCache.current?.id===next.conversation_id ? historyCache.current : null;
    setHistoryCursor(cached ? cached.cursor : next.history_before ?? null);
    setConversations((old) => [
      next,
      ...old.filter((c) => c.conversation_id !== next.conversation_id),
    ]);
    setMessages(
      [...(cached?.items ?? []).filter(m => !next.messages.some(n => n.message_id===m.message_id)),...next.messages].map((m) => ({
        id: m.message_id,
        role: m.role,
        text: m.role === "user" ? m.display_content ?? m.content : assistantAnswerText(m.content),
        contextTitle: m.context_title ?? undefined,
        result: m.result,
        mock: m.role === "assistant" && !m.result,
        actions: m.actions,
        execution: m.execution,
      })),
    );
  };
  const loadHistory=async () => {
    const current=conversationRef.current;
    if(!current || !historyCursor || historyLoading)return;
    const guard=currentKey.current;setHistoryLoading(true);
    try {
      const page=await api.read<AgentMessagePage>(`/agent-conversations/${current.conversation_id}/messages?before=${encodeURIComponent(historyCursor)}&limit=60`);
      if(guard!==currentKey.current || conversationRef.current?.conversation_id!==current.conversation_id)return;
      const previous=historyCache.current?.id===current.conversation_id ? historyCache.current.items : [];
      historyCache.current={id:current.conversation_id,items:[...page.items,...previous.filter(m=>!page.items.some(n=>n.message_id===m.message_id))],cursor:page.next_cursor};
      adoptConversation(conversationRef.current);
    } catch {if(guard===currentKey.current)setError("暂时无法读取更早的对话，请重试。");}
    finally {if(guard===currentKey.current)setHistoryLoading(false);}
  };
  useEffect(() => {
    if (!p.cloud || !p.owner || !status.agent_mode) return;
    let active = true;
    setRestoring(true);
    const ticket=epoch.current;
    void api
      .session()
      .then(() => api.read<AgentConversation[]>(listPath))
      .then(async (list) => {
        if (!active) return;
        setConversations(list);
        const preferred = requestedThread.current ?? savedThread();
        if (preferred === "__fresh__") return;
        let next = list.find(c => c.conversation_id === preferred);
        if (!next && preferred) {
          try {
            const restored = await api.read<AgentConversation>("/agent-conversations/" + encodeURIComponent(preferred));
            if (restored.goal_id === (p.goalId || null)) next = restored;
          } catch { /* An unavailable old ID falls back to this owner's list. */ }
        }
        next ??= list.find((c) => c.goal_id === (p.goalId || null));
        if (active && ticket===epoch.current && next) adoptConversation(next);
      })
      .catch(() => {
        if (active) setError("对话暂时无法恢复，请点击恢复对话。");
      })
      .finally(() => {
        if (active) setRestoring(false);
      });
    return () => {
      active = false;
    };
  }, [key, status.agent_mode]);
  const refreshConversation = async () => {
    const guard = currentKey.current;
    try {
      await api.session();
      const list = await api.read<AgentConversation[]>(listPath);
      if (guard !== currentKey.current) return;
      setConversations(list);
      if (!conversationRef.current && savedThread() === "__fresh__") return;
      const next = conversationRef.current
        ? await api.read<AgentConversation>(
            "/agent-conversations/" + conversationRef.current.conversation_id,
          )
        : list.find((c) => c.goal_id === (p.goalId || null));
      if (guard !== currentKey.current) return;
      if (!next) {
        setError("");
        return;
      }
      if (next.goal_id === (p.goalId || null)) {
        setError("");
        adoptConversation(next);
      }
    } catch {
      if (guard === currentKey.current)
        setError("对话暂时无法恢复，请稍后重试。");
    }
  };
  const hasQueuedAction = conversation?.messages.some((m) =>
    m.actions.some((a) => a.job_id && a.status === "queued"),
  );
  const hasActiveRun = conversation?.runs.some(r => r.status === "running");
  const streamingRun=conversation?.runs.find(r=>r.status==="running")?.run_id;
  useEffect(()=>{
    if(!p.cloud || !streamingRun || !conversation)return;
    const id=conversation.conversation_id;
    let active=true,reading=false;
    const events=new EventSource(`/api/v1/agent-runs/${streamingRun}/events`,{withCredentials:true});
    events.addEventListener('progress',()=>{
      if(reading || !active)return;reading=true;
      void api.read<AgentConversation>(`/agent-conversations/${id}`).then(next=>{
        if(active && conversationRef.current?.conversation_id===id)adoptConversation(next);
      }).catch(()=>{/* Regular polling remains available after connection errors. */}).finally(()=>{reading=false;});
    });
    return ()=>{active=false;events.close();};
  },[key,streamingRun]);
  useEffect(() => {
    if (!p.cloud || (!busy && !hasQueuedAction && !hasActiveRun) || !conversation)
      return;
    const id = conversation.conversation_id;
    let active = true;
    let reading = false;
    // Only read job results. This cannot retry inference or authorize a search.
    const timer = setInterval(async () => {
      if (reading || document.visibilityState === "hidden") return;
      reading = true;
      try {
        const next = await api.read<AgentConversation>(
          "/agent-conversations/" + id,
        );
        if (active && conversationRef.current?.conversation_id === id)
          adoptConversation(next);
      } catch {
        if (active) {
          setError("进度暂时无法更新，请恢复对话后检查。");
        }
      } finally {
        reading = false;
      }
    }, 1000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [key, busy, hasQueuedAction, hasActiveRun, conversation?.conversation_id]);
  useEffect(() => {
    // The running Agent uses its captured node. Selecting another node only
    // changes the next message; hiding the pane never stops background work.
    if (p.cloud && status.agent_mode) return;
    const draft=sentDraft.current;
    if (draft) {
      setMessage(old=>old || draft.text);
      setImage(old=>old ?? draft.image);
      sentDraft.current=null;
    }
    // A node selection changes the current request context, not the conversation.
    // Cancel late work but keep the user's draft, attachment and prior messages.
    epoch.current++;
    request.current?.abort();
    request.current = null;
    locked.current = false;
    setBusy(false);
    setError("");
    setDiagnostic(null);
    setElapsed(0);
  }, [contextKey]);
  useEffect(
    () => () => {
      epoch.current++;
      request.current?.abort();
    },
    [],
  );
  useEffect(() => {
    let active = true;
    setChecking(true);
    api
      .read<AIStatus>("/ai/status")
      .then((result) => {
        if (active) {
          setStatus(result);
          setStatusFailed(false);
        }
      })
      .catch(() => {
        if (active) {
          setStatus(unavailable);
          setStatusFailed(true);
        }
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, [api, p.open, refresh]);
  useEffect(() => {
    if (!busy && !cooldown) return;
    const timer = setInterval(() => {
      if (busy) setElapsed(Math.floor((Date.now() - started.current) / 1000));
      setCooldown(
        Math.max(0, Math.ceil((retryUntil.current - Date.now()) / 1000)),
      );
    }, 500);
    return () => clearInterval(timer);
  }, [busy, cooldown > 0]);

  const attach = async (file: File) => {
    const ticket = epoch.current;
    try {
      if (!status.vision_ready || busy)
        throw new Error("图片识别服务尚未配置或正在处理请求");
      if (
        !["image/png", "image/jpeg", "image/webp"].includes(file.type) ||
        file.size > 8_000_000
      )
        throw new Error("请上传不超过 8 MB 的 PNG、JPEG 或 WebP 图片");
      const bitmap = await createImageBitmap(file);
      try {
        const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        const ctx = canvas.getContext("2d");
        if (!ctx) throw new Error("无法读取图片，请重试");
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        const data_url = canvas.toDataURL("image/jpeg", 0.88);
        if (data_url.length > 2_666_700)
          throw new Error("压缩后的图片仍超过 2 MB，请裁剪后重试");
        if (ticket === epoch.current) {
          setImage({ name: file.name.slice(0, 200), data_url });
          setError("");
        }
      } finally {
        bitmap.close();
      }
    } catch (e) {
      if (ticket === epoch.current)
        setError(e instanceof Error ? e.message : "图片读取失败");
    }
  };
  const send = async (requestedText?: string, turnPreference?: string, practiceTurn?: AgentPracticeTurn, bridgeContext?: import("../../../../../packages/contracts/api/contracts").AgentBridgeContext) => {
    const direct = typeof requestedText === "string";
    const rawText = direct ? requestedText : message;
    const text = practiceTurn?.stage === "feedback" ? rawText : rawText.trim();
    if (
      (!text.trim() && !image) ||
      locked.current ||
      checking ||
      restoring ||
      conversationRef.current?.runs.some((r) => r.status === "running") ||
      Date.now() < retryUntil.current
    )
      return;
    if (mode === "unavailable") {
      setError("对话服务暂不可用，请稍后再试。");
      return;
    }
    const ticket = epoch.current,
      sentContextKey = contextKey,
      attached = direct ? null : image,
      searchThisTurn = mode === "live" && status.search_ready;
    let agentAttempt: {owner:string; conversationId:string; key:string; runId:string; fingerprint:string; payload:unknown} | null = null;
    const sentRevision = draftRevision.current;
    locked.current = true;
    stopAfterAck.current=false;
    setBusy(true);
    setError("");
    setDiagnostic(null);
    started.current = Date.now();
    setElapsed(0);
    // Snapshot the visible preference for this explicit send. Never auto-retry.
    const controller = new AbortController();
    request.current = controller;
    if (!direct) {
      sentDraft.current={text,image:attached};
      setMessage("");
      setImage(null);
    }
    try {
      if (p.cloud && p.owner && status.agent_mode) {
        await api.session();
        let current = conversationRef.current;
        if (!current) {
          api.beginOperation(crypto.randomUUID());
          current = await api.write<AgentConversation>("/agent-conversations", {
            goal_id: newGoalThread.current ? null : p.goalId || null,
            autonomous: true,
          });
          api.completeOperation();
          if (ticket !== epoch.current) return;
          adoptConversation(current);
        }
        const freshPayload = {
            base_conversation_version: current.conversation_version,
            message: text,
            node_id: current.goal_id ? (p.nodeId ?? null) : null,
            autonomous: true,
            images: attached ? [attached] : [],
            background: true,
            track_learner: !practiceTurn,
            ...(practiceTurn ? {practice_turn: practiceTurn} : {}),
            ...(bridgeContext ? {bridge_context: bridgeContext} : {}),
            use_search: searchThisTurn,
            explanation_preference: (turnPreference ?? p.style).slice(0, 500),
          };
        const fingerprint = JSON.stringify({message:freshPayload.message,images:freshPayload.images,
          practice_turn:practiceTurn ?? null,bridge_context:bridgeContext ?? null});
        const pending = [...uncertainAgent.current.values()].find(item => item.owner === p.owner &&
          item.conversationId === current.conversation_id && item.fingerprint === fingerprint);
        const payload = pending ? pending.payload : freshPayload;
        const requestKey = pending ? pending.key : crypto.randomUUID();
        const runId = await agentRequestRunId(p.owner,current.conversation_id,requestKey);
        if (ticket !== epoch.current || controller.signal.aborted) return;
        agentAttempt = {owner:p.owner, conversationId:current.conversation_id, key:requestKey,
          runId, fingerprint, payload};
        const attemptKey = `${p.owner}:${current.conversation_id}:${requestKey}`;
        uncertainAgent.current.set(attemptKey,agentAttempt);
        const next = await api.agentMessage<AgentConversation>(
          current.conversation_id,
          payload,
          requestKey,
          controller.signal,
        );
        if (uncertainAgent.current.get(attemptKey) === agentAttempt) uncertainAgent.current.delete(attemptKey);
        if (ticket !== epoch.current)
          return;
        adoptConversation(next);
        if(stopAfterAck.current){stopAfterAck.current=false;const active=next.runs.find(r=>r.status==="running");if(active)await stopRun(active.run_id);}
        if (next.goal_id) newGoalThread.current = false;
        return next.goal_id;
      }
      let assistant: AssistantMessage;
      const localMessageId = crypto.randomUUID();
      setMessages(old => [...old, {
        id: localMessageId, role: "user", text, omitFromContext: true,
        imageName: attached?.name, contextTitle: p.selected.title,
      }]);
      if (mode === "live") {
        setReplyExecution(undefined);
        const result = await api.assist(
          {
            message: text,
            history: messages.filter(m => !m.omitFromContext).slice(-10).map((m) => ({
              role: m.role,
              content: (
                (m.contextTitle ? `[讨论节点：${m.contextTitle}]\n` : "") +
                (m.text || "用户上传了一张图片")
              ).slice(0, 3000),
            })),
            images: attached ? [attached] : [],
            use_search: searchThisTurn,
            search_query: null,
            explanation_preference: (turnPreference ?? p.style).slice(0, 500),
            goal_id: p.cloud && p.goalId ? p.goalId : null,
            node_id:
              p.cloud && p.goalId && p.selected.id ? p.selected.id : null,
            context: p.cloud
              ? null
              : {
                  topic: p.selected.title.slice(0, 300),
                  description: p.selected.description.slice(0, 2000),
                },
          },
          controller.signal,
          value => { if (ticket === epoch.current && !controller.signal.aborted) setReplyExecution(value); },
        );
        assistant = {
          role: "assistant",
          text: assistantAnswerText(result.answer),
          result, execution: result.execution,
          contextTitle: p.selected.title,
        };
      } else {
        assistant = {
          role: "assistant",
          text: await explain(p.selected, text, p.style),
          mock: true,
          contextTitle: p.selected.title,
        };
      }
      if (ticket !== epoch.current)
        return;
      setMessages((old) => [
        ...old.map(m => m.id === localMessageId ? {...m, omitFromContext: false} : m),
        assistant,
      ]);
    } catch (e) {
      const knownRejected = e instanceof BusinessError && e.httpStatus !== undefined &&
        e.httpStatus >= 400 && e.httpStatus < 500 && e.httpStatus !== 408;
      if (knownRejected && agentAttempt && uncertainAgent.current.get(`${p.owner}:${agentAttempt.conversationId}:${agentAttempt.key}`) === agentAttempt)
        uncertainAgent.current.delete(`${p.owner}:${agentAttempt.conversationId}:${agentAttempt.key}`);
      if (ticket === epoch.current) {
        if (!direct) {
          setMessage(old => old || (draftRevision.current === sentRevision ? text : ""));
          setImage(old => old ?? attached);
        }
        setError(e instanceof Error ? publicRequestMessage(e.message, true) : "这次没有完成，请稍后再试。");
        setDiagnostic(
          e instanceof BusinessError
            ? { detail: e.detail, transport: e.transport }
            : { detail: null },
        );
        const delay =
          e instanceof BusinessError
            ? e.detail?.retry_after_seconds
            : undefined;
        if (typeof delay === "number" && Number.isFinite(delay) && delay > 0) {
          const seconds = Math.min(300, Math.ceil(delay));
          retryUntil.current = Date.now() + seconds * 1000;
          setCooldown(seconds);
        }
      }
      if (ticket === epoch.current && p.cloud && conversationRef.current) {
        // Read-only recovery after failure; never retry paid inference silently.
        try {
          const restored = await api.read<AgentConversation>(
            "/agent-conversations/" + conversationRef.current.conversation_id,
          );
          if (ticket === epoch.current) {
            const accepted = !knownRejected && agentAttempt && restored.conversation_id === agentAttempt.conversationId &&
              restored.runs.find(run => run.run_id === agentAttempt!.runId);
            if (accepted && agentAttempt) {
              if (uncertainAgent.current.get(`${p.owner}:${agentAttempt.conversationId}:${agentAttempt.key}`) === agentAttempt) uncertainAgent.current.delete(`${p.owner}:${agentAttempt.conversationId}:${agentAttempt.key}`);
              if (accepted.status !== "failed" && accepted.status !== "cancelled") {
                if (!direct) {
                  setMessage(old => draftRevision.current === sentRevision && old === text ? "" : old);
                  setImage(old => old === attached ? null : old);
                }
                setError(""); setDiagnostic(null);
              }
            } else if (agentAttempt && !knownRejected && e instanceof BusinessError && (e.transport !== "cancelled" || stopAfterAck.current)) {
              setError("发送状态尚未确认。再次发送相同内容会检查这次请求，不会重复创建任务。");
              setDiagnostic(null);
            }
            adoptConversation(restored);
            if (accepted && stopAfterAck.current) {
              stopAfterAck.current = false;
              if (accepted.status === "running") await stopRun(accepted.run_id);
            }
          }
        } catch {
          if (ticket === epoch.current && agentAttempt && !knownRejected && e instanceof BusinessError && (e.transport !== "cancelled" || stopAfterAck.current)) {
            setError("发送状态尚未确认。再次发送相同内容会检查这次请求，不会重复创建任务。");
            setDiagnostic(null);
          }
        }
      }
      // Draft and attachment remain available for an explicit retry.
    } finally {
      if (ticket === epoch.current) {
        sentDraft.current=null;
        setBusy(false);
        locked.current = false;
        request.current = null;
      }
    }
  };
  const stopRun = async (runId: string) => {
    const guard = currentKey.current;
    try {
      await api.session();
      api.beginOperation(crypto.randomUUID());
      await api.write("/agent-runs/" + runId + "/stop", {});
      api.completeOperation();
      if (guard === currentKey.current) await refreshConversation();
    } catch {
      if (guard === currentKey.current)
        setError("停止状态未确认，请恢复对话后检查。");
    }
  };
  const cancel = () => {
    const active = conversationRef.current?.runs.find(
      (r) => r.status === "running",
    ) ?? conversationRef.current?.runs.find(r => conversationRef.current?.messages.some(m => m.actions.some(a => a.job_id === r.job_id && a.status === "queued")));
    if (!locked.current && !active) return;
    if(locked.current && p.cloud && status.agent_mode && !active){stopAfterAck.current=true;setError("");return;}
    if (sentDraft.current) {
      const draft=sentDraft.current;
      setMessage(old=>old || draft.text);
      setImage(old=>old ?? draft.image);
      sentDraft.current=null;
    }
    epoch.current++;
    request.current?.abort();
    request.current = null;
    locked.current = false;
    setBusy(false);
    setError("");
    setDiagnostic(null);
    if (active) void stopRun(active.run_id);
    else if (p.cloud && conversationRef.current) {
      const guard = currentKey.current;
      void api
        .read<AgentConversation>(
          "/agent-conversations/" + conversationRef.current.conversation_id,
        )
        .then((next) => {
          if (guard !== currentKey.current) return;
          adoptConversation(next);
          const running = next.runs.find((r) => r.status === "running");
          if (running) void stopRun(running.run_id);
        })
        .catch(() => {
          /* ASGI disconnect also guards subsequent external stages. */
        });
    }
  };
  const activeRun =
    conversation?.runs.some((r) => r.status === "running") ?? false;
  const dismissAction = async (action: AgentAction) => {
    const current = conversationRef.current;
    if (!current || busy) return;
    const guard = currentKey.current;
    try {
      await api.session();
      api.beginOperation(crypto.randomUUID());
      const next = await api.write<AgentConversation>(
        `/agent-conversations/${current.conversation_id}/actions/${action.action_id}/dismiss`,
        {},
      );
      api.completeOperation();
      if (guard === currentKey.current) adoptConversation(next);
    } catch {
      if (guard === currentKey.current)
        setError("提议处理未确认，请恢复对话后核对。");
    }
  };
  return {
    mode,
    dismissAction,
    status,
    message,
    setMessage: (value: string) => { draftRevision.current++; setMessage(value); },
    messages,
    image,
    clearImage: () => setImage(null),
    attach,
    useSearch: status.search_ready && mode === "live",
    setUseSearch: (_value: boolean) => {},
    busy: busy || checking || restoring || activeRun,
    canCancel: Boolean(busy || activeRun || hasQueuedAction),
    canCancelTurn: Boolean(busy || activeRun),
    cancel,
    error:
      error ||
      (status.provider === "deepseek" && status.calls_allowed === false && !serviceHintDismissed
        ? "对话服务暂不可用。"
        : ""),
    diagnostic,
    dismissError: () => {
      for(const r of conversationRef.current?.runs ?? [])if(r.status==="failed")dismissedRuns.current.add(r.run_id);
      const ids=[...dismissedRuns.current].slice(-100);dismissedRuns.current=new Set(ids);
      try { if(dismissedKey)localStorage.setItem(dismissedKey,JSON.stringify(ids)); } catch { /* Closing still works when storage is disabled. */ }
      setError(""); setDiagnostic(null); setServiceHintDismissed(true);
    },
    hasHistory:Boolean(historyCursor),historyLoading,loadHistory,
    contextCompacted:Boolean(conversation?.context_compaction),
    elapsed,
    execution:
      conversation?.runs.find((r) => r.status === "running")?.execution ??
      (error && conversation?.runs.at(-1)?.status === "failed"
        ? conversation.runs.at(-1)?.execution
        : busy ? replyExecution : undefined),
    cooldown,
    statusFailed,
    refreshStatus: () => {
      setRefresh((v) => v + 1);
      setError("");
      setDiagnostic(null);
    },
    send,
    conversation,
    conversations,
    openConversation: async (id: string) => {
      // Server runs continue independently; browsing another thread does not stop them.
      requestedThread.current = id;
      epoch.current++; request.current?.abort(); request.current=null;
      locked.current=false;setBusy(false);
      const identity = `${p.cloud}:${p.owner}`;
      try {
        const next = await api.read<AgentConversation>(`/agent-conversations/${id}`);
        if (sessionIdentity.current !== identity || requestedThread.current !== id) return;
        epoch.current++; newGoalThread.current = !next.goal_id; adoptConversation(next);
        setMessage(""); setImage(null); setError("");
      } catch { if (requestedThread.current===id) setError("暂时无法打开这段对话，请重试。"); }
    },
    selectConversation: (id: string) => {
      if (busy || activeRun) return;
      const next = conversations.find((c) => c.conversation_id === id);
      if (next) {
        epoch.current++;
        adoptConversation(next);
        setMessage("");
        setImage(null);
        setError("");
      }
    },
    stopAction: (jobId: string) => {
      const run = conversationRef.current?.runs.find((r) => r.job_id === jobId);
      if (run) void stopRun(run.run_id);
    },
    refreshConversation,
    newConversation: () => {
      epoch.current++;request.current?.abort();request.current=null;locked.current=false;setBusy(false);
      requestedThread.current = null;
      try { localStorage.setItem(threadPreferenceKey(p.goalId || null), "__fresh__"); } catch { /* Optional UI preference. */ }
      conversationRef.current = null;
      setConversation(null);
      setMessages([]);
      setMessage(""); setImage(null); setDiagnostic(null);
      setError("");
      return true;
    },
    newGoal: () => {
      epoch.current++;request.current?.abort();request.current=null;locked.current=false;setBusy(false);
      newGoalThread.current = true;
      requestedThread.current = null;
      try { localStorage.setItem(threadPreferenceKey(null), "__fresh__"); } catch { /* Optional UI preference. */ }
      conversationRef.current = null;
      setConversation(null);
      setMessages([]);
      setMessage("");
      setImage(null);
      setError("");
      setDiagnostic(null);
      return true;
    },
  };
}
