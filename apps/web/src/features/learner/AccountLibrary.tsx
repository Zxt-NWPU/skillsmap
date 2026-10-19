import { useEffect, useRef, useState } from "react";
import { Archive, ArrowUpRight, MessageSquare, Pencil, Trash2 } from "lucide-react";
import type { AgentMemory, ConversationSummary, MemoryPage, ConversationPage } from "../../../../../packages/contracts/api/contracts";
import type { LearnerEvent } from "../skill-map/skill-graph";
import { BusinessClient } from "../../shared/api/business-client";
import { BRAND } from "../../shared/lib/brand";
import "./account-library.css";

export default function AccountLibrary(p: {
  view: "memory" | "history"; owner: string; goalId: string; revision: number;
  busy: boolean; onOpen: (conversation: ConversationSummary) => void;
  onNew: () => void; onChanged: () => void;
  learningEvents?: LearnerEvent[]; onCorrect?: (event: LearnerEvent) => void;
}) {
  const [api] = useState(() => new BusinessClient());
  const [memories, setMemories] = useState<AgentMemory[]>([]);
  const [threads, setThreads] = useState<ConversationSummary[]>([]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("全部");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [working, setWorking] = useState("");
  const [reload, setReload] = useState(0);
  const [edit, setEdit] = useState("");
  const [title, setTitle] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [tags, setTags] = useState<string[]>([]);
  const [legacyPage, setLegacyPage] = useState(false);
  const scope = `${p.owner}:${p.view}:${query}:${filter}:${p.goalId}:${p.revision}:${reload}`;
  const currentScope = useRef(scope); currentScope.current = scope;
  const path = (before?: string) => {
    const params = new URLSearchParams({paged:"true",limit:"50",q:query});
    if (before) params.set("before",before);
    if (p.view === "memory") { if (filter !== "全部") params.set("tag",filter); }
    else { params.set("filter",filter === "已归档" ? "archived" : filter === "当前目标" ? "goal" : "active");params.set("goal_id",p.goalId); }
    return (p.view === "memory" ? "/memories?" : "/agent-conversations/catalog?") + params.toString();
  };
  const readPage = async (before?: string) => {
    const result = await api.read<MemoryPage | ConversationPage | AgentMemory[] | ConversationSummary[]>(path(before));
    return Array.isArray(result) ? {items:result,next_cursor:null,total:result.length,legacy:true} : {...result,legacy:false};
  };
  const adopt = (result: Awaited<ReturnType<typeof readPage>>, append = false) => {
    setCursor(result.next_cursor);
    setLegacyPage(result.legacy);
    if (p.view === "memory") {
      const items = result.items as AgentMemory[];
      setMemories(old => append ? [...old,...items.filter(m => !old.some(o => o.memory_id === m.memory_id))] : items);
      setTags("tags" in result ? result.tags ?? [] : [...new Set(items.flatMap(m => m.tags))]);
    } else {
      const items = result.items as ConversationSummary[];
      setThreads(old => append ? [...old,...items.filter(t => !old.some(o => o.conversation_id === t.conversation_id))] : items);
    }
  };
  useEffect(() => { setQuery(""); setFilter("全部"); setEdit(""); }, [p.view]);
  useEffect(() => {
    let active = true;
    setLoading(true); setError(""); setCursor(null);
    const timer=setTimeout(() => {void api.session().then(() => readPage())
      .then(result => {if (active) adopt(result);})
      .catch(() => { if (active) setError("暂时无法读取，请重试。"); })
      .finally(() => { if (active) setLoading(false); });},250);
    return () => { active = false; clearTimeout(timer); };
  }, [scope]);
  useEffect(() => {setMemories([]);setThreads([]);},[p.owner,p.view]);
  const loadMore=async () => {
    if (!cursor || loading) return;
    const ticket=scope;setLoading(true);
    try { const result=await readPage(cursor);if(currentScope.current===ticket) adopt(result,true); }
    catch {if(currentScope.current===ticket)setError("暂时无法读取，请重试。");}
    finally {if(currentScope.current===ticket)setLoading(false);}
  };
  const change = async (id: string, path: string, body: unknown, method: string) => {
    setWorking(id); setError(""); api.beginOperation(crypto.randomUUID());
    try { await api.session(); await api.write(path, body, method); api.completeOperation();
      if (method === "DELETE") setMemories(items => items.filter(m => m.memory_id !== id));
      setEdit(""); setReload(v => v + 1); p.onChanged();
    } catch { setError("这项修改未完成，请刷新后再试。"); }
    finally { setWorking(""); }
  };
  const matches = (text: string) => text.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
  const filteredMemories = memories.filter(m => matches(m.content + " " + m.tags.join(" ")) && (filter === "全部" || m.tags.includes(filter)));
  const filteredThreads = threads.filter(t => (!legacyPage || matches(t.title + " " + t.preview)) &&
    (filter === "已归档" ? t.archived : !t.archived && (filter !== "当前目标" || t.goal_id === p.goalId)));
  return <section className="account-library" aria-label={p.view === "memory" ? "个人记忆" : "对话管理"}>
    <header><div><small>{BRAND.wordmark} · {BRAND.name}</small><h1>{p.view === "memory" ? "个人记忆" : "对话管理"}</h1></div>
      <button className="secondary" disabled={p.busy} onClick={p.onNew}><MessageSquare size={16}/>新对话</button></header>
    <div className="library-toolbar"><input aria-label={p.view === "memory" ? "搜索记忆" : "搜索对话"} placeholder="搜索…" value={query} onChange={e => setQuery(e.target.value)}/>
      <select aria-label="筛选内容" value={filter} onChange={e => setFilter(e.target.value)}>
        {(p.view === "memory" ? ["全部", ...tags] : ["全部", "当前目标", "已归档"]).map(f => <option key={f}>{f}</option>)}
      </select><button className="text-button" onClick={() => setReload(v => v + 1)}>刷新</button></div>
    {error && <p role="alert">{error}</p>}
    {loading && <p role="status">正在读取…</p>}
    {p.view === "memory" && <div className="memory-library">
      {!loading && !filteredMemories.length && <p className="library-empty">还没有相关记忆。聊聊你的基础、偏好或最近学过的内容。</p>}
      {filteredMemories.map(m => <article key={m.memory_id} className="memory-entry">
        <p>{m.content}</p><div className="memory-tags">{m.tags.map(t => <span key={t}>{t}</span>)}</div>
        <footer><time>{new Date(m.updated_at).toLocaleDateString("zh-CN")}</time>
          <button className="text-button" aria-label={`删除记忆：${m.content}`} disabled={Boolean(working)}
            onClick={() => void change(m.memory_id, `/memories/${m.memory_id}`, {base_memory_version: m.memory_version}, "DELETE")}><Trash2 size={15}/>删除</button></footer>
        <details><summary>记忆来源</summary>{m.quotes.map((q,i) => <blockquote key={i}>{q}</blockquote>)}</details>
      </article>)}
    </div>}
    {!loading && p.view === "memory" && Boolean(p.learningEvents?.length) && (
      <section className="library-learning-events" aria-label="已保存的学习自述">
        <h2>已保存的学习自述</h2>
        <p>这些记录来自你的说明，仍保持未验证状态。</p>
        <div className="memory-library">
          {p.learningEvents!.map(event => (
            <article className="memory-entry" key={event.id}>
              <strong>{event.title}</strong>
              <small>{event.scope} · 自述未验证</small>
              <p>{event.note}</p>
              <footer>
                <time dateTime={event.at}>{new Date(event.at).toLocaleDateString("zh-CN")}</time>
                {p.onCorrect && <button className="text-button" disabled={p.busy || Boolean(working)}
                  onClick={() => p.onCorrect?.(event)}>更正这条自述</button>}
              </footer>
            </article>
          ))}
        </div>
      </section>
    )}
    {!loading && p.view === "history" && <div className="conversation-library">
      {!filteredThreads.length && <p className="library-empty">没有相关对话。</p>}
      {filteredThreads.map(t => <article key={t.conversation_id} className="conversation-entry">
        {edit === t.conversation_id ? <form onSubmit={e => {e.preventDefault(); if (title.trim()) void change(t.conversation_id, `/agent-conversations/${t.conversation_id}`, {base_conversation_version:t.conversation_version,title:title.trim()}, "PATCH");}}>
          <input aria-label="对话名称" maxLength={200} value={title} onChange={e => setTitle(e.target.value)} autoFocus/>
          <button className="secondary" disabled={Boolean(working) || !title.trim()}>保存</button><button type="button" className="text-button" onClick={() => setEdit("")}>取消</button></form>
          : <button className="conversation-open" disabled={p.busy} onClick={() => p.onOpen(t)}><strong>{t.title}</strong><ArrowUpRight size={17}/></button>}
        <p>{t.preview || "开始一段新对话"}</p>
        <footer><time>{new Date(t.updated_at).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"})} · {t.message_count} 条消息{t.running && " · 处理中"}</time>
          <button className="text-button" aria-label={`重命名：${t.title}`} disabled={Boolean(working)} onClick={() => {setEdit(t.conversation_id);setTitle(t.title);}}><Pencil size={14}/></button>
          <button className="text-button" aria-label={`${t.archived ? "恢复" : "归档"}：${t.title}`} disabled={Boolean(working)} onClick={() => void change(t.conversation_id, `/agent-conversations/${t.conversation_id}`, {base_conversation_version:t.conversation_version,archived:!t.archived}, "PATCH")}><Archive size={14}/>{t.archived ? "恢复" : "归档"}</button></footer>
      </article>)}
    </div>}
    {cursor && <button className="secondary" disabled={loading} onClick={() => void loadMore()}>加载更多</button>}
  </section>;
}
