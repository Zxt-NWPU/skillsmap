import { useEffect, useRef, useState, type CSSProperties, type FormEvent, type PointerEvent as ReactPointerEvent } from 'react';
import {
  ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, BrainCircuit,
  Check, ChevronDown, ChevronRight, CircleHelp, Code2, Command, Compass,
  Expand, ExternalLink, GitBranch, Layers3, ListFilter, Maximize2, MessageCircle,
  Minus, Network, Orbit, Pause, Play, Plus, RotateCcw, Search, Send,
  ShieldCheck, Sparkles, Target, UserRound, X, History, Download, Settings2,
} from 'lucide-react';
import { GalaxyCanvas } from '../features/skill-map/GalaxyCanvas';
import {
  acceptChange, createGoal, createInitialState, createPracticeGoal, getVisibleNodes,
  mergeDomainTrees, proposeExpansion, readStoredState, recordAssessment,
  rejectChange, setLearningState, undoGraphChange, writeStoredState,
  type SkillNode, type SkillState,
} from '../features/skill-map/skill-model';
import { createMarkdownReport, getTimeline, layoutSkillHierarchy, proposeManualAddition } from '../features/skill-map/workbench-tools';

type Panel = 'node' | 'ai' | 'changes' | null;
type Modal = 'goal' | 'search' | 'profiles' | 'about' | 'export' | 'appearance' | 'manual' | 'merge' | 'rollback' | 'account' | null;
type Tab = 'map' | 'route' | 'abilities' | 'history';
type Relation = 'prerequisite' | 'composition' | 'application';
type Profile = { id: string; name: string };
const relationNames: Record<Relation, string> = { prerequisite: '先修基础', composition: '内部组成', application: '发展与应用' };
const learningNames = { 'not-started': '尚未学习', learning: '学习中', learned: '已自行标记' };

function safeGet(key: string) { try { return localStorage.getItem(key); } catch { return null; } }
function safeSet(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* persistence status is shown separately */ } }
function profileStorage(id: string): Storage {
  return {
    getItem: (key) => localStorage.getItem(`skillsmap:${id}:${key}`),
    setItem: (key, value) => localStorage.setItem(`skillsmap:${id}:${key}`, value),
    removeItem: (key) => localStorage.removeItem(`skillsmap:${id}:${key}`),
    clear: () => { /* never clear other profiles or origin data */ },
    key: () => null, length: 0,
  };
}
function initialProfiles(): Profile[] {
  try { const v = JSON.parse(safeGet('skillsmap-profiles') || 'null'); return Array.isArray(v) && v.length && v.every(p => typeof p.id === 'string' && typeof p.name === 'string') ? v : [{ id: 'explorer', name: '探索者' }]; } catch { return [{ id: 'explorer', name: '探索者' }]; }
}
function nodeIcon(node: SkillNode) {
  if (node.kind === 'application') return <ArrowUpRight size={16} />;
  if (/Python|代码|开发|前端/.test(node.title)) return <Code2 size={16} />;
  if (/模型|LLM|人工智能/.test(node.title)) return <BrainCircuit size={20} />;
  if (/数据|检索|RAG/.test(node.title)) return <Layers3 size={16} />;
  if (/Agent|智能体/.test(node.title)) return <Network size={16} />;
  return <Sparkles size={15} />;
}

export default function App() {
  const [profiles, setProfiles] = useState(initialProfiles);
  const [profileId, setProfileId] = useState(() => { const p = initialProfiles(); const id = safeGet('skillsmap-active-profile'); return p.some(x => x.id === id) ? id! : p[0].id; });
  const [state, setState] = useState<SkillState>(() => { const p = initialProfiles(); const id = safeGet('skillsmap-active-profile'); return readStoredState(profileStorage(p.some(x => x.id === id) ? id! : p[0].id)); });
  const [tab, setTab] = useState<Tab>('map');
  const [panel, setPanel] = useState<Panel>(null);
  const [modal, setModal] = useState<Modal>(null);
  const [editingGoal, setEditingGoal] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [paused, setPaused] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [relations, setRelations] = useState<Relation[]>(['prerequisite', 'composition', 'application']);
  const [treeMenu, setTreeMenu] = useState(false);
  const [size, setSize] = useState({ width: innerWidth, height: innerHeight - 148 });
  const [toast, setToast] = useState('');
  const [storageError, setStorageError] = useState(false);
  const [search, setSearch] = useState('');
  const [resourceType, setResourceType] = useState('all');
  const [resourceDifficulty, setResourceDifficulty] = useState('all');
  const [assessmentOpen, setAssessmentOpen] = useState(false);
  const [assessmentAnswer, setAssessmentAnswer] = useState('');
  const [chatInput, setChatInput] = useState('');
  const [chat, setChat] = useState<{ role: 'user' | 'assistant'; text: string }[]>([]);
  const [profileName, setProfileName] = useState('');
  const [travelling, setTravelling] = useState(false);
  const [layout, setLayout] = useState<'orbit' | 'hierarchy'>('orbit');
  const [detailTab, setDetailTab] = useState<'learning' | 'relations'>('learning');
  const [explanation, setExplanation] = useState(() => safeGet('skillsmap-web-b-explanation') || '结合我的目标举例');
  const [agentRatio, setAgentRatio] = useState(() => Math.max(.35, Math.min(.68, Number(safeGet('skillsmap-web-b-agent-ratio')) || .5)));
  const [skyTheme, setSkyTheme] = useState(() => safeGet('skillsmap-web-b-sky') || 'deep-space');
  const [manualTitle, setManualTitle] = useState('');
  const [mergeSourceId, setMergeSourceId] = useState<string | null>(null);
  const travelTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const resizeDrag = useRef<{ x: number; ratio: number } | null>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const lastExternalFocus = useRef<HTMLElement | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const dragRef = useRef<{ startX: number; startY: number; x: number; y: number; moved: boolean } | null>(null);

  const tree = state.trees.find(t => t.id === state.activeTreeId) ?? state.trees[0];
  const goal = state.goals.find(g => g.id === state.activeGoalId) ?? state.goals[0];
  const selected = selectedId ? state.nodes[selectedId] : null;
  const selectedInTree = !!selected && tree.nodeIds.includes(selected.id);
  const searchableNodes = Object.values(state.nodes).filter(n => state.trees.some(t => t.nodeIds.includes(n.id)));
  const profile = profiles.find(p => p.id === profileId) ?? profiles[0];
  const detail = zoom >= 1.3;
  const allVisibleNodes = getVisibleNodes(state, tree.id, detail ? 'detail' : 'overview');
  const topic = detail && focusedId ? state.nodes[focusedId] : null;
  const focusedTopic = topic?.kind === 'knowledge' && topic.parentId ? state.nodes[topic.parentId] : topic;
  const children = focusedTopic ? allVisibleNodes.filter(n => n.parentId === focusedTopic.id) : [];
  const orbitNodes = focusedTopic ? [
    { ...focusedTopic, x: 0, y: 0 },
    ...children.map((n, i) => ({ ...n, x: Math.cos(-Math.PI / 2 + (i + .5) * Math.PI * 2 / children.length) * 216, y: Math.sin(-Math.PI / 2 + (i + .5) * Math.PI * 2 / children.length) * 182 })),
  ] : allVisibleNodes;
  const nodes = layout === 'hierarchy' ? layoutSkillHierarchy(orbitNodes, state.edges) : orbitNodes;
  const graphNodes = nodes.filter(n => {
    if (n.x === 0 && n.y === 0) return true;
    const incoming = state.edges.filter(e => e.target === n.id);
    return incoming.length === 0 || incoming.some(e => relations.includes(e.kind));
  });
  const visibleIds = new Set(graphNodes.map(n => n.id));
  const positions = Object.fromEntries(graphNodes.map(n => [n.id, n]));
  const edges = state.edges.filter(e => visibleIds.has(e.source) && visibleIds.has(e.target) && relations.includes(e.kind));
  const learned = tree.nodeIds.filter(id => state.abilities[state.nodes[id]?.abilityId]?.learning === 'learned').length;
  const checked = tree.nodeIds.filter(id => state.abilities[state.nodes[id]?.abilityId]?.assessments.some(a => a.passed)).length;
  const route = goal.routeNodeIds.map(id => state.nodes[id]).filter(Boolean);
  const panelSpace = panel && size.width > 1000 ? (panel === 'ai' ? Math.max(360, size.width * agentRatio) : 420) : 0;
  const availableWidth = size.width - panelSpace;
  const mapScale = Math.max(.42, Math.min((availableWidth - (size.width > 700 ? 230 : 0)) / 940, (size.height - 135) / 620, 1.18));
  const anchorX = size.width < 700 ? availableWidth * .5 : availableWidth * .59;
  const anchorY = size.height * (size.width < 700 ? .58 : .49);
  const activeAbility = selected ? state.abilities[selected.abilityId] : null;
  const timeline = getTimeline(state);
  const selectedRelations = selected ? state.edges.filter(e => e.source === selected.id || e.target === selected.id) : [];
  const modalLabels = { goal: editingGoal ? '调整当前目标' : '探索新目标', search: '搜索技能', profiles: '本机学习档案', about: '关于这个原型', export: '导出学习地图', appearance: '星空外观设置', manual: '手动补充知识点', merge: '合并地图预览', rollback: '退回结构预览', account: '账号与同步' };

  function notify(message: string) {
    setToast(message);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(''), 3800);
  }
  useEffect(() => {
    setStorageError(!writeStoredState(state, profileStorage(profileId)));
    safeSet('skillsmap-active-profile', profileId);
  }, [state, profileId]);
  useEffect(() => { safeSet('skillsmap-profiles', JSON.stringify(profiles)); }, [profiles]);
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setSize({ width: entry.contentRect.width, height: entry.contentRect.height }));
    observer.observe(el); return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const media = matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(media.matches);
    media.addEventListener('change', update); return () => media.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setModal('search'); }
      if (event.key === 'Escape') { setModal(null); setPanel(null); setTreeMenu(false); setTravelling(false); }
    };
    window.addEventListener('keydown', keydown); return () => window.removeEventListener('keydown', keydown);
  }, []);
  useEffect(() => () => { if (toastTimer.current) clearTimeout(toastTimer.current); if (travelTimer.current) clearTimeout(travelTimer.current); }, []);
  useEffect(() => { setAssessmentOpen(false); setAssessmentAnswer(''); setResourceType('all'); setResourceDifficulty('all'); setDetailTab('learning'); }, [selectedId]);
  useEffect(() => { safeSet('skillsmap-web-b-explanation', explanation); }, [explanation]);
  useEffect(() => { safeSet('skillsmap-web-b-agent-ratio', String(agentRatio)); }, [agentRatio]);
  useEffect(() => { safeSet('skillsmap-web-b-sky', skyTheme); }, [skyTheme]);
  useEffect(() => {
    const remember = (event: FocusEvent) => {
      const target = event.target as HTMLElement;
      if (!target.closest('[role="dialog"]')) lastExternalFocus.current = target;
    };
    document.addEventListener('focusin', remember);
    return () => document.removeEventListener('focusin', remember);
  }, []);
  useEffect(() => {
    if (!modal) return;
    const previous = lastExternalFocus.current ?? document.querySelector<HTMLElement>('.search-trigger');
    const dialog = dialogRef.current;
    const focusable = () => Array.from(dialog?.querySelectorAll<HTMLElement>('button:not(:disabled),input,textarea,select,a[href]') ?? []).filter(el => el.getClientRects().length);
    const first = dialog?.querySelector<HTMLElement>('input,textarea') ?? focusable()[0];
    first?.focus();
    const trap = (event: KeyboardEvent) => {
      if (event.key !== 'Tab') return;
      const controls = focusable();
      const firstControl = controls[0], lastControl = controls.at(-1);
      if (event.shiftKey && document.activeElement === firstControl) { event.preventDefault(); lastControl?.focus(); }
      if (!event.shiftKey && document.activeElement === lastControl) { event.preventDefault(); firstControl?.focus(); }
    };
    dialog?.addEventListener('keydown', trap);
    return () => { dialog?.removeEventListener('keydown', trap); if (previous?.isConnected) previous.focus(); };
  }, [modal]);

  function selectNode(node: SkillNode, focus = false) {
    setSelectedId(node.id); setPanel('node'); setTab('map');
    if (focus) {
      setFocusedId(node.kind === 'knowledge' ? node.parentId ?? node.id : node.id); setZoom(1.45); setPan({ x: 0, y: 0 });
      if (travelTimer.current) clearTimeout(travelTimer.current);
      setTravelling(!reducedMotion && !paused);
      travelTimer.current = setTimeout(() => setTravelling(false), reducedMotion || paused ? 0 : 1050);
    }
  }
  function returnToGalaxy() { setFocusedId(null); setZoom(1); setPan({ x: 0, y: 0 }); setPanel(null); setTravelling(false); }
  function downloadExport(format: 'json' | 'markdown') {
    const body = format === 'json' ? JSON.stringify({ product: 'SkillsMap', mode: 'local-demo', exportedAt: new Date().toISOString(), state }, null, 2) : createMarkdownReport(state);
    const url = URL.createObjectURL(new Blob([body], { type: format === 'json' ? 'application/json;charset=utf-8' : 'text/markdown;charset=utf-8' }));
    const link = document.createElement('a'); link.href = url; link.download = `skillsmap-${format === 'json' ? 'map.json' : 'learning-report.md'}`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000); notify('已导出当前本机档案的演示数据');
  }
  function changeTree(id: string) {
    const next = state.trees.find(t => t.id === id)!;
    setState(s => ({ ...s, activeTreeId: id, activeGoalId: next.goalIds[0] ?? s.activeGoalId }));
    setSelectedId(null); setFocusedId(null); setPanel(null); setTreeMenu(false); setZoom(1); setPan({ x: 0, y: 0 });
  }
  function handleExpand() {
    if (!selected || !selectedInTree) return;
    const next = proposeExpansion(state, selected.id);
    if (!next.pendingChange) { notify('这个技能已细分，可以进入主题继续探索'); return; }
    setState(next); setPanel('changes'); setFocusedId(null); setZoom(1); setPan({ x: 0, y: 0 });
  }
  function switchProfile(id: string) {
    setState(readStoredState(profileStorage(id))); setProfileId(id);
    setModal(null); setPanel(null); setSelectedId(null); setFocusedId(null); setChat([]); setZoom(1); setPan({ x: 0, y: 0 });
    notify('已切换本机档案，学习记录独立保存');
  }
  function submitChat(event: FormEvent) {
    event.preventDefault(); const text = chatInput.trim(); if (!text) return;
    const target = Object.values(state.nodes).find(n => text.includes(n.title)) ?? selected;
    let answer: string;
    if (/学会|掌握|完成|学完/.test(text) && target) {
      setState(s => setLearningState(s, target.id, 'learned'));
      answer = `已将「${target.title}」记为自行标记。这个状态只表示你的学习自述，不等同于检查通过。你可以在节点详情更正，也可以发起一次简短自查。`;
    } else if (/展开|细分|扩展/.test(text) && target) {
      setState(s => proposeExpansion(s, target.id));
      answer = `已准备「${target.title}」的演示扩展建议。打开修改预览可查看新增节点与影响范围，接受后才会修改地图。`;
    } else if (target) {
      answer = `围绕「${target.title}」：${target.description}\n\n讲解偏好：${explanation}。你可以继续描述希望使用的例子或表达方式。当前为演示答复；真实个性化讲解需要接入 AI 服务。`;
    } else {
      answer = `你的当前目标是「${goal.title}」。先选择一个技能节点，我们就能围绕它查看学习路线、资源与进展。你也可以随时新建目标，修改学习边界。当前对话为本地演示。`;
    }
    setChat(c => [...c, { role: 'user', text }, { role: 'assistant', text: answer }]); setChatInput('');
  }
  function submitAssessment(event: FormEvent) {
    event.preventDefault(); if (!selected || !assessmentAnswer.trim()) return;
    const answer = assessmentAnswer.trim();
    const sufficient = answer.length >= 25;
    const feedback = sufficient ? '你已提供学习证据，演示流程已记录。此原型未判断答案正确性，请继续检查关键条件与例子。' : '目前的回答比较简短，请补充一个具体例子，以及它与先修知识的联系。此反馈由演示规则提供。';
    setState(s => recordAssessment(s, selected.id, { answer, feedback, scope: `${selected.title}：概念与一个例子`, passed: false }));
    notify('已保存本次自查回答；未自动认定掌握');
  }
  function pointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || (e.target as HTMLElement).closest('button,a,input,textarea,select,aside')) return;
    dragRef.current = { startX: e.clientX, startY: e.clientY, ...pan, moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function pointerMove(e: ReactPointerEvent<HTMLDivElement>) {
    if (resizeDrag.current) { setAgentRatio(Math.max(.35, Math.min(.68, resizeDrag.current.ratio - (e.clientX - resizeDrag.current.x) / size.width))); return; }
    const d = dragRef.current; if (!d) return;
    if (Math.abs(e.clientX - d.startX) + Math.abs(e.clientY - d.startY) > 4) d.moved = true;
    if (d.moved) setPan({ x: Math.max(-.65, Math.min(.65, d.x + (e.clientX - d.startX) / size.width)), y: Math.max(-.65, Math.min(.65, d.y + (e.clientY - d.startY) / size.height)) });
  }
  function pointerUp() { dragRef.current = null; resizeDrag.current = null; }

  return (
    <div className={`app-shell ${panel ? 'has-panel' : ''} ${focusedId ? 'scene-entered' : ''} ${travelling ? 'scene-travelling' : ''} ${paused || modal ? 'effects-paused' : ''}`} data-sky-theme={skyTheme} style={{ '--panel-space': `${panelSpace || 420}px` } as CSSProperties}>
      <header className="topbar">
        <button className="brand" aria-label="返回技能宇宙" onClick={() => { setTab('map'); returnToGalaxy(); }}>
          <span className="brand-mark"><Orbit size={28} strokeWidth={1.1} /></span><span>SkillsMap<span className="brand-dot">.</span></span>
        </button>
        <nav className="primary-nav" aria-label="主导航">
          <button className={tab === 'map' ? 'active' : ''} onClick={() => setTab('map')}><Compass size={15} />技能宇宙</button>
          <button className={tab === 'route' ? 'active' : ''} onClick={() => { setTab('route'); setPanel(null); }}><GitBranch size={15} />学习路线</button>
          <button className={tab === 'abilities' ? 'active' : ''} onClick={() => { setTab('abilities'); setPanel(null); }}><ShieldCheck size={15} />我的能力</button>
          <button className={tab === 'history' ? 'active' : ''} onClick={() => { setTab('history'); setPanel(null); }}><History size={15} />学习历史</button>
        </nav>
        <div className="topbar-actions">
          <button className="search-trigger" onClick={() => setModal('search')} aria-label="搜索技能"><Search size={16} /><span>搜索技能</span><kbd>⌘ K</kbd></button>
          <span className="demo-badge"><i />本地演示</span>
          <button className="icon-button" aria-label="星空外观设置" onClick={() => setModal('appearance')}><Settings2 size={17} /></button>
          <button className="icon-button" aria-label="导出学习地图" onClick={() => setModal('export')}><Download size={17} /></button>
          <button className="avatar" aria-label={`本机档案：${profile.name}`} onClick={() => setModal('profiles')}>{profile.name.slice(0, 1)}</button>
        </div>
      </header>

      <main ref={stageRef} className="map-stage" onPointerDown={pointerDown} onPointerMove={pointerMove} onPointerUp={pointerUp} onPointerCancel={pointerUp} onWheel={e => { if (tab !== 'map' || modal || (e.target as HTMLElement).closest('aside,.goal-hud')) return; setZoom(z => Math.max(.65, Math.min(1.7, z - e.deltaY * .0007))); }}>
        <GalaxyCanvas zoom={zoom} focus={focusedTopic ? { x: focusedTopic.x / 500, y: focusedTopic.y / 350 } : null} center={{ x: anchorX / size.width, y: anchorY / size.height }} pan={pan} travelling={travelling} paused={paused || tab !== 'map' || !!modal} reducedMotion={reducedMotion} />
        <div className="scene-vignette" />

        {tab === 'map' && <>
          <aside className="goal-hud">
            <div className="eyebrow"><span className="tiny-cross">+</span> YOUR NEXT FRONTIER</div>
            <h1>让每一步学习，<br /><span>彼此相连。</span></h1>
            <p className="hud-description">从你的目标出发，<br />探索属于自己的知识宇宙。</p>
            <div className="hud-divider" />
            <div className="section-label"><Target size={13} />当前学习目标</div>
            <button className="goal-title" onClick={() => { setEditingGoal(true); setModal('goal'); }}>{goal.title}<ArrowUpRight size={16} /></button>
            <span className="goal-boundary">{goal.boundary}</span>
            <button className="new-goal-button" onClick={() => { setEditingGoal(false); setModal('goal'); }}><Plus size={15} />探索新目标</button>
            <div className="tree-selector-wrap">
              <button className="tree-selector" onClick={() => setTreeMenu(!treeMenu)} aria-expanded={treeMenu}><Orbit size={16} /><span>{tree.title}<small>当前领域星系</small></span><ChevronDown size={14} /></button>
              {treeMenu && <div className="tree-menu">
                {state.trees.map(t => <button key={t.id} onClick={() => changeTree(t.id)}>{t.title}<small>{t.nodeIds.length} 个节点</small>{t.id === tree.id && <Check size={14} />}</button>)}
                {state.trees.some(t => t.domainId === tree.domainId && t.id !== tree.id) && <button className="merge-action" onClick={() => { const other = state.trees.find(t => t.domainId === tree.domainId && t.id !== tree.id)!; setMergeSourceId(other.id); setModal('merge'); setTreeMenu(false); }}><Layers3 size={14} />合并同领域地图</button>}
              </div>}
            </div>
            <div className="learning-progress"><div><span>已自行标记</span><span>{learned}<b> / {tree.nodeIds.length}</b></span></div><div className="progress-track"><span style={{ width: `${learned / tree.nodeIds.length * 100}%` }} /></div><small>检查通过 {checked} 个 · 能力跨目标共享</small></div>
          </aside>

          {focusedId && <button className="chapter-breadcrumb" onClick={returnToGalaxy}><ArrowLeft size={14} /><span>返回星系</span><i />{focusedTopic?.title ?? selected?.title}</button>}
          <div className="layout-switch" aria-label="地图布局"><button className={layout === 'orbit' ? 'active' : ''} aria-pressed={layout === 'orbit'} onClick={() => setLayout('orbit')}><Orbit size={13} />探索地图</button><button className={layout === 'hierarchy' ? 'active' : ''} aria-pressed={layout === 'hierarchy'} onClick={() => setLayout('hierarchy')}><GitBranch size={13} />层级结构</button><button aria-label="查看技能索引" onClick={() => setModal('search')}><Layers3 size={13} /></button></div>
          <div className="view-caption"><span className="view-index">0{detail ? '2' : '1'}</span><span>{detail ? '知识点视图' : '全局探索'}<small>{detail ? 'KNOWLEDGE VIEW' : 'EXPLORE YOUR UNIVERSE'}</small></span></div>
          <div className="map-plane" style={{ left: anchorX + pan.x * size.width, top: anchorY + pan.y * size.height, transform: `scale(${mapScale * zoom})` }}>
            <svg className="graph-lines" viewBox="-500 -350 1000 700" aria-hidden="true">
              <defs><marker id="arrow-prerequisite" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10" fill="#66dfff" /></marker><filter id="star-path-glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="1.4" /></filter></defs>
              <ellipse className="orbit-guide" cx="0" cy="0" rx="358" ry="251" />
              <ellipse className="orbit-guide second" cx="0" cy="0" rx="236" ry="173" />
              {edges.map(e => {
                const a = positions[e.source], b = positions[e.target];
                const mx = (a.x + b.x) / 2 + (b.y - a.y) * .15, my = (a.y + b.y) / 2 - (b.x - a.x) * .15;
                const active = selectedId === a.id || selectedId === b.id;
                const path = `M ${a.x} ${a.y} Q ${mx} ${my} ${b.x} ${b.y}`;
                const lit = state.abilities[a.abilityId]?.learning === 'learned' && state.abilities[b.abilityId]?.learning === 'learned';
                return <g key={e.id} className={`star-route ${lit ? 'route-lit' : ''}`}><path className={`relation-line route-aura ${e.kind} ${active ? 'highlighted' : ''}`} d={path} filter="url(#star-path-glow)" /><path className={`relation-line ${e.kind} ${active ? 'highlighted' : ''}`} d={path} markerEnd={e.kind === 'prerequisite' ? 'url(#arrow-prerequisite)' : undefined} />{!reducedMotion && !paused && !modal && <circle className={`star-traveller ${e.kind}`} r={active ? 2.2 : 1.4}><animateMotion dur={`${5 + e.id.length % 4}s`} repeatCount="indefinite" path={path} /></circle>}</g>;
              })}
              {state.pendingChange?.treeId === tree.id && state.pendingChange.addedNodes.map(n => <path key={`preview-${n.id}`} className="relation-line preview" d={`M ${state.nodes[state.pendingChange!.parentId]?.x ?? 0} ${state.nodes[state.pendingChange!.parentId]?.y ?? 0} L ${n.x} ${n.y}`} />)}
            </svg>
            {graphNodes.map(node => {
              const learning = state.abilities[node.abilityId]?.learning ?? 'not-started';
              const centered = node.x === 0 && node.y === 0;
              return <button key={node.id} className={`skill-node ${centered ? 'central' : ''} ${node.kind} ${learning} ${selectedId === node.id ? 'selected' : ''}`} style={{ left: node.x, top: node.y }} onClick={() => selectNode(node, true)} onDoubleClick={() => selectNode(node, true)} aria-label={`${node.title}，${learningNames[learning]}，查看详情`} data-node-id={node.id}>
                <span className="node-beacon"><span className="planet-surface" /><span className="planet-orbit" /><span className="beacon-ring" />{centered ? nodeIcon(node) : learning === 'learned' ? <Check size={12} /> : node.kind === 'application' ? <ArrowUpRight size={12} /> : <span className="beacon-core" />}</span>
                <span className="node-label"><small>{node.subtitle}</small><strong>{node.title}</strong><span className="node-status">{node.kind === 'application' ? '可转为实践目标' : learning === 'learned' ? '✓ 已自行标记' : learning === 'learning' ? '◌ 正在探索' : node.kind === 'topic' ? '点击进入主题' : node.estimatedTime}</span></span>
              </button>;
            })}
            {state.pendingChange?.treeId === tree.id && state.pendingChange.addedNodes.map(n => <div key={n.id} className="preview-node" style={{ left: n.x, top: n.y }}><Plus size={13} />{n.title}</div>)}
          </div>

          <div className="relation-legend" aria-label="关系筛选">
            <span className="legend-label">地图关系</span>
            {(Object.keys(relationNames) as Relation[]).map(kind => <button key={kind} className={`${kind} ${relations.includes(kind) ? 'enabled' : ''}`} aria-pressed={relations.includes(kind)} onClick={() => setRelations(r => r.includes(kind) ? r.filter(k => k !== kind) : [...r, kind])}><i />{relationNames[kind]}</button>)}
          </div>
          <div className="map-controls">
            <button aria-label="缩小地图" onClick={() => setZoom(z => Math.max(.65, z - .15))}><Minus size={16} /></button><span>{Math.round(zoom * 100)}%</span><button aria-label="放大地图" onClick={() => setZoom(z => Math.min(1.7, z + .15))}><Plus size={16} /></button><i /><button aria-label="恢复全局视图" onClick={returnToGalaxy}><Maximize2 size={15} /></button><button aria-label={paused ? '播放星系动效' : '暂停星系动效'} onClick={() => setPaused(!paused)}>{paused ? <Play size={14} /> : <Pause size={14} />}</button>
          </div>
          <div className="map-help"><span className="mouse-symbol" />滚轮缩放<span>·</span>拖动探索<span>·</span>点击星球进入技能</div>
          {!panel && <button className="assistant-launcher" onClick={() => setPanel('ai')}><span className="assistant-orb"><Sparkles size={18} /></span><span>和 AI 一起探索<small>目标澄清 · 讲解 · 学习自述</small></span><ArrowRight size={16} /></button>}
        </>}

        {tab === 'route' && <section className="workspace-view">
          <div className="eyebrow">YOUR LEARNING ORBIT</div><h1>每一步，都通向你的目标。</h1><p>{goal.title}</p>
          <div className="route-goal-switch"><label htmlFor="route-goal">当前目标</label><select id="route-goal" value={state.activeGoalId} onChange={e => { const g = state.goals.find(g => g.id === e.target.value)!; setState(s => ({ ...s, activeGoalId: g.id, activeTreeId: g.treeId })); }}>{state.goals.map(g => <option key={g.id} value={g.id}>{g.title}</option>)}</select></div>
          <div className="route-list">{route.map((node, i) => <button key={node.id} onClick={() => selectNode(node)}><span className="route-number">{String(i + 1).padStart(2, '0')}</span><span className={`route-icon ${state.abilities[node.abilityId]?.learning}`}>{nodeIcon(node)}</span><span><strong>{node.title}</strong><small>{state.abilities[node.abilityId]?.learning === 'learned' ? '已有基础，可复用已有学习记录' : i === route.length - 1 ? '将知识用于你的目标' : '建议先完成这一基础'}</small></span><span className="route-state">{learningNames[state.abilities[node.abilityId]?.learning ?? 'not-started']}</span><ArrowUpRight size={16} /></button>)}</div>
          <div className="workspace-note"><CircleHelp size={15} />这是演示路线；发展与应用分支可选，不计入当前目标必修范围。</div>
        </section>}

        {tab === 'abilities' && <section className="workspace-view abilities-view">
          <div className="eyebrow">KNOWLEDGE THAT STAYS WITH YOU</div><h1>你的积累，不止属于一张地图。</h1><p>个人能力跨目标复用。自行标记和自查记录分别保存。</p>
          <div className="ability-stats"><div><span>已自行标记</span><strong>{Object.values(state.abilities).filter(a => a.learning === 'learned').length}<small>项能力</small></strong></div><div><span>自查记录</span><strong>{Object.values(state.abilities).reduce((sum, a) => sum + a.assessments.length, 0)}<small>次回答</small></strong></div><div><span>我的领域地图</span><strong>{state.trees.length}<small>张地图</small></strong></div></div>
          <div className="ability-list">{Object.entries(state.abilities).filter(([, a]) => a.learning !== 'not-started' || a.assessments.length).map(([id, ability]) => { const node = Object.values(state.nodes).find(n => n.abilityId === id)!; return <button key={id} onClick={() => { const t = state.trees.find(t => t.nodeIds.includes(node.id)); if (t) setState(s => ({ ...s, activeTreeId: t.id, activeGoalId: t.goalIds[0] })); selectNode(node); }}><span className="ability-glyph">{nodeIcon(node)}</span><span><strong>{node.title}</strong><small>{state.trees.filter(t => t.nodeIds.some(nid => state.nodes[nid].abilityId === id)).length} 张地图可复用</small></span><span>{learningNames[ability.learning]}</span><span className="evidence-state">{ability.assessments.length ? `${ability.assessments.length} 次自查 · 查看范围` : '暂无检查证据'}</span><ChevronRight size={15} /></button>; })}</div>
          {!Object.values(state.abilities).some(a => a.learning !== 'not-started' || a.assessments.length) && <div className="empty-state">从一个技能节点开始，记录你的第一次学习。</div>}
        </section>}

        {tab === 'history' && <section className="workspace-view history-view"><div className="eyebrow">EVERY CONNECTION HAS A STORY</div><h1>每一次探索，都留下轨迹。</h1><p>学习自述、自查回答与地图变更分别保留。</p><div className="history-list">{timeline.map(entry => <article key={entry.id}><span className={`history-icon ${entry.kind}`}>{entry.kind === 'graph' ? <GitBranch size={17} /> : entry.kind === 'assessment' ? <ShieldCheck size={17} /> : <Sparkles size={17} />}</span><div><small>{entry.kind === 'graph' ? '地图结构' : entry.kind === 'assessment' ? '自查记录 · 演示' : '学习自述'} · {entry.timestamp ? new Date(entry.timestamp).toLocaleString('zh-CN', { hour12: false }) : `结构记录 ${entry.order} · 未记录时间`}</small><h3>{entry.title}</h3><p>{entry.description}</p></div>{entry.nodeId && state.nodes[entry.nodeId] && <button className="icon-button" aria-label={`查看历史技能：${entry.title}`} onClick={() => { const node = state.nodes[entry.nodeId!]!; const t = state.trees.find(t => t.nodeIds.includes(node.id)); if (t) setState(s => ({ ...s, activeTreeId: t.id, activeGoalId: t.goalIds[0] })); selectNode(node); }}><ArrowUpRight size={16} /></button>}</article>)}</div>{!timeline.length && <div className="empty-state"><Orbit size={28} /><p>点亮一颗技能星球，或记录一次自查。你的第一段轨迹会出现在这里。</p><button className="secondary-button" onClick={() => { setTab('map'); returnToGalaxy(); }}>返回技能宇宙<ArrowRight size={14} /></button></div>}</section>}

        {panel && <aside className={`detail-panel ${panel === 'ai' ? 'agent-panel' : ''}`} aria-label={panel === 'node' ? '节点详情' : panel === 'ai' ? 'AI 探索助手' : '地图修改预览'}>
          {panel === 'ai' && size.width > 1000 && <div className="agent-resize-handle" role="separator" tabIndex={0} aria-label="调整 AI 对话宽度" aria-orientation="vertical" aria-valuemin={35} aria-valuemax={68} aria-valuenow={Math.round(agentRatio * 100)} onPointerDown={e => { e.preventDefault(); e.stopPropagation(); resizeDrag.current = { x: e.clientX, ratio: agentRatio }; e.currentTarget.setPointerCapture(e.pointerId); }} onPointerMove={pointerMove} onPointerUp={pointerUp} onPointerCancel={pointerUp} onKeyDown={e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); setAgentRatio(r => Math.max(.35, Math.min(.68, r + (e.key === 'ArrowLeft' ? .025 : -.025)))); } if (e.key === 'Home') setAgentRatio(.5); }} />}
          <div className="panel-top"><span className="eyebrow">{panel === 'node' ? 'SKILL INSIGHT' : panel === 'ai' ? 'YOUR EXPLORATION COPILOT' : 'EVOLVE YOUR MAP'}</span><button className="icon-button" aria-label="关闭面板" onClick={() => setPanel(null)}><X size={18} /></button></div>
          <div className="panel-tabs"><button className={panel === 'node' ? 'active' : ''} onClick={() => setPanel(selected ? 'node' : 'ai')}>节点详情</button><button className={panel === 'ai' ? 'active' : ''} onClick={() => setPanel('ai')}>AI 答疑<span className="tab-dot" /></button><button className={panel === 'changes' ? 'active' : ''} onClick={() => setPanel('changes')}>修改预览{state.pendingChange && <b>1</b>}</button></div>

          {panel === 'node' && selected && <div className="panel-scroll">
            <div className="detail-hero">
            <div className="detail-node-icon">{nodeIcon(selected)}</div><span className="detail-node-type">{selected.kind === 'application' ? '发展与应用' : selected.kind === 'knowledge' ? '知识点' : '技能主题'}</span><h2>{selected.title}</h2><p className="detail-description">{selected.description}</p>
            <div className="detail-meta"><span><Orbit size={12} />{selected.estimatedTime}</span><button onClick={() => selectNode(selected, true)}><Expand size={12} />进入主题</button></div>
            </div>
            <div className="detail-inner-tabs" role="tablist" aria-label="技能详情内容"><button role="tab" aria-selected={detailTab === 'learning'} className={detailTab === 'learning' ? 'active' : ''} onClick={() => setDetailTab('learning')}><BookOpen size={13} />学习与资源</button><button role="tab" aria-selected={detailTab === 'relations'} className={detailTab === 'relations' ? 'active' : ''} onClick={() => setDetailTab('relations')}><Network size={13} />知识关系<span>{selectedRelations.length}</span></button></div>
            {detailTab === 'learning' && <>
            <div className="panel-section"><div className="section-heading"><h3>我的学习状态</h3><small>跨目标共享</small></div><div className="state-options">{(['not-started', 'learning', 'learned'] as const).map(status => <button className={activeAbility?.learning === status ? 'active' : ''} aria-pressed={activeAbility?.learning === status} key={status} onClick={() => { setState(s => setLearningState(s, selected.id, status)); notify('学习状态已保存，可随时更正'); }}>{status === 'learned' && <Check size={11} />}{status === 'learned' ? '我已学会' : learningNames[status]}</button>)}</div><p className="scope-note">自行标记与自查结果分别保存。</p></div>
            <div className="panel-section"><div className="section-heading"><h3>学习资源</h3><span>{selected.resources.length} 个入口</span></div><div className="resource-filters"><ListFilter size={13} /><select aria-label="筛选资源类型" value={resourceType} onChange={e => setResourceType(e.target.value)}><option value="all">全部类型</option><option value="documentation">文档</option><option value="code">代码</option><option value="video">视频</option></select><select aria-label="筛选资源难度" value={resourceDifficulty} onChange={e => setResourceDifficulty(e.target.value)}><option value="all">全部难度</option><option value="入门">入门</option><option value="进阶">进阶</option></select></div>
              {selected.resources.filter(r => (resourceType === 'all' || r.type === resourceType) && (resourceDifficulty === 'all' || r.difficulty === resourceDifficulty)).map(r => <a className="resource-card" key={r.id} href={r.url} target="_blank" rel="noopener noreferrer"><span className="resource-icon">{r.type === 'code' ? <Code2 size={16} /> : r.type === 'video' ? <Play size={16} /> : <BookOpen size={16} />}</span><span><strong>{r.title}</strong><small>{r.platform} · {r.difficulty}{r.search ? ' · 搜索入口' : ''}</small><span className="resource-quality">{r.qualityBasis}</span><span className="resource-prerequisites">基础：{r.prerequisites}</span></span><ExternalLink size={13} /></a>)}
              {!selected.resources.filter(r => (resourceType === 'all' || r.type === resourceType) && (resourceDifficulty === 'all' || r.difficulty === resourceDifficulty)).length && <p className="empty-state">{selected.resources.length ? '当前筛选没有资源，试试其他类型或难度。' : '这个知识点的资源入口尚待补充。'}</p>}
            </div>
            <div className="panel-section"><div className="section-heading"><h3>简短自查</h3><button onClick={() => setAssessmentOpen(!assessmentOpen)}>{assessmentOpen ? '收起' : '开始自查'}<ArrowRight size={12} /></button></div><p className="scope-note">用自己的话解释「{selected.title}」，再举一个例子。</p>{assessmentOpen && <form className="assessment-form" onSubmit={submitAssessment}><textarea aria-label="自查回答" placeholder="写下你的理解和例子…" value={assessmentAnswer} onChange={e => setAssessmentAnswer(e.target.value)} required /><button className="primary-button" type="submit"><ShieldCheck size={13} />保存自查回答</button><small>演示反馈不判断真实掌握程度。</small></form>}{activeAbility?.assessments.slice(-1).map((a, i) => <div className="assessment-feedback" key={i}><strong>已记录 · {a.scope}</strong><p>{a.feedback}</p></div>)}</div>
            </>}
            {detailTab === 'relations' && <div className="related-skills">{(Object.keys(relationNames) as Relation[]).map(kind => <section key={kind}><div className="section-heading"><h3>{relationNames[kind]}</h3><small>{kind === 'application' ? '可选方向' : kind === 'composition' ? '整体与部分' : '基础与后继'}</small></div>{selectedRelations.filter(e => e.kind === kind).map(edge => { const related = state.nodes[edge.source === selected.id ? edge.target : edge.source]; return related ? <button key={edge.id} onClick={() => selectNode(related, true)}><span className={`relation-glyph ${kind}`}>{nodeIcon(related)}</span><span><strong>{related.title}</strong><small>{kind === 'prerequisite' ? (edge.target === selected.id ? '建议先学这项基础' : '可继续学习这一技能') : kind === 'composition' ? (edge.source === selected.id ? '当前技能的内部组成' : '所属的上层主题') : '可以转为新的实践目标'}</small></span><ArrowUpRight size={14} /></button> : null; })}{!selectedRelations.some(e => e.kind === kind) && <p className="scope-note">当前尚无这一类连接，可通过修改建议补充。</p>}</section>)}</div>}
            {!selectedInTree && <p className="scope-note">此节点已从地图撤回，学习证据继续保留。</p>}<div className="node-actions"><button className="primary-button" disabled={!selectedInTree} onClick={handleExpand}><Plus size={14} />细分这个技能</button>{selected.kind === 'application' ? <button className="secondary-button" onClick={() => { setState(s => createPracticeGoal(s, selected.id)); returnToGalaxy(); notify('实践目标已创建，复用现有能力记录'); }}><ArrowUpRight size={14} />转为实践目标</button> : <button className="secondary-button" onClick={() => setPanel('ai')}><MessageCircle size={14} />请 AI 讲解</button>}<button className="text-button" disabled={!selectedInTree} onClick={() => { setManualTitle(''); setModal('manual'); }}><Plus size={12} />手动补充知识点</button></div>
          </div>}

          {panel === 'ai' && <><div className="chat-context"><span className="assistant-orb"><Sparkles size={16} /></span><div><strong>一起探索下一步</strong><small>演示助手 · {selected?.title ?? goal.title}</small></div><button className="icon-button" aria-label="恢复 AI 半屏" onClick={() => setAgentRatio(.5)}><Expand size={14} /></button></div><div className="agent-preferences"><label htmlFor="explanation-preference">讲解方式</label><input id="explanation-preference" value={explanation} onChange={e => setExplanation(e.target.value)} placeholder="例如：从零解释，结合我的项目" maxLength={200} /><div>{['从零解释', '结合我的目标举例', '先问我几个问题'].map(value => <button key={value} className={explanation === value ? 'active' : ''} onClick={() => setExplanation(value)}>{value}</button>)}</div></div><div className="chat-messages"><div className="chat-message assistant">{selected ? `你正在探索「${selected.title}」。想要我举例讲解、细分知识点，还是记录你刚刚学会的内容？` : '你的目标不必一开始就很清晰。告诉我想做什么，或者先选择一个感兴趣的技能。'}<span>当前使用本地演示答复</span></div>{chat.map((message, i) => <div key={i} className={`chat-message ${message.role}`}>{message.text}</div>)}{!chat.length && <div className="chat-suggestions">{[selected ? '用一个具体例子解释这个技能' : '我想修改目标和学习边界', selected ? '我已经学会了这个技能' : '怎样开始我的学习路线？', selected ? '请帮我细分这个技能' : '创建一个新的学习目标'].map(text => <button key={text} onClick={() => { if (/目标|边界/.test(text)) { setEditingGoal(!/新/.test(text)); setModal('goal'); } else setChatInput(text); }}>{text}<ArrowUpRight size={12} /></button>)}</div>}</div><form className="chat-form" onSubmit={submitChat}><textarea aria-label="向演示助手提问" placeholder="提问，或告诉我最近学会了什么…" value={chatInput} onChange={e => setChatInput(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submitChat(e); } }} /><button type="submit" aria-label="发送消息" disabled={!chatInput.trim()}><ArrowUpRight size={18} /></button></form><p className="chat-footnote">自由描述讲解方式 · Shift + Enter 换行</p></>}

          {panel === 'changes' && <div className="panel-scroll"><div className="change-header"><span className="change-icon"><GitBranch size={24} /></span><h2>让地图随你成长</h2><p>先看清变化，再决定是否接纳。</p></div>{state.pendingChange ? <><span className="change-status"><i />待你确认 · 演示建议</span><h3 className="change-label">新增技能节点</h3>{state.pendingChange.addedNodes.map(n => <div className="change-item" key={n.id}><span><Plus size={14} /></span><div><strong>{n.title}</strong><small>{n.description}</small></div></div>)}<div className="change-explanation"><strong>为什么这样展开？</strong><p>将当前主题拆成更小的可学习单元，便于关联资源和记录进展。新增节点不会继承整个主题的“学会”状态。</p><small>已有能力证据和其他目标保留。</small></div><div className="node-actions"><button className="primary-button" onClick={() => { setFocusedId(state.pendingChange?.parentId ?? null); setState(acceptChange); setZoom(1.4); setPan({ x: 0, y: 0 }); notify('已接受扩展，原有学习记录保留'); }}><Check size={14} />接受修改</button><button className="secondary-button" onClick={() => { setState(rejectChange); notify('已否决建议，地图保持原样'); }}>否决建议</button></div></> : <div className="empty-change"><Network size={32} /><strong>每一次展开，都由你决定。</strong><p>选择一个节点，点击“细分这个技能”，即可预览修改范围。</p><button className="secondary-button" onClick={() => setPanel(selected ? 'node' : 'ai')}>继续探索<ArrowRight size={14} /></button></div>}<div className="change-history"><div className="section-heading"><h3>地图版本</h3><span>{state.history.length} 次变更</span></div><p>退回最近一次图结构变更，学习记录继续保留。</p><button className="secondary-button" disabled={!state.history.length} onClick={() => setModal('rollback')}><RotateCcw size={13} />退回上个版本</button></div></div>}
        </aside>}
      </main>

      <footer className="statusbar"><span><i className={storageError ? 'warning' : ''} />{storageError ? '保存不可用 · 当前记录仅在内存中' : '你的探索已保存在本机'}<span className="footer-profile">/ {profile.name}</span></span><span className="footer-motto">A UNIVERSE OF POSSIBILITIES.</span><button onClick={() => setModal('about')}><CircleHelp size={13} />关于这个原型<ArrowUpRight size={12} /></button></footer>
      {toast && <div className="toast" role="status"><Check size={14} />{toast}</div>}

      {modal && <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) setModal(null); }}><section ref={dialogRef} className={`modal ${modal === 'goal' ? 'goal-modal' : ''}`} role="dialog" aria-modal="true" aria-label={modalLabels[modal]}><button className="modal-close icon-button" aria-label="关闭对话框" onClick={() => setModal(null)}><X size={20} /></button>
        {modal === 'export' && <><div className="eyebrow">TAKE YOUR UNIVERSE WITH YOU</div><h2>把探索带走。</h2><p className="modal-description">导出当前本机档案的地图与记录，或将当前目标整理成可阅读的学习报告。</p><div className="export-options"><button className="secondary-button" onClick={() => downloadExport('json')}><Network size={19} /><span>地图与记录 JSON<small>节点、三类关系、目标与个人证据</small></span><Download size={16} /></button><button className="secondary-button" onClick={() => downloadExport('markdown')}><BookOpen size={19} /><span>学习报告 Markdown<small>路线、学习自述与自查覆盖范围</small></span><Download size={16} /></button></div><p className="scope-note">导出内容为本地演示记录，自行点亮技能不等于能力认证。</p></>}
        {modal === 'appearance' && <><div className="eyebrow">THE WAY YOU SEE YOUR UNIVERSE</div><h2>星空，随你而变。</h2><p className="modal-description">选择星球与界面的光色。外观偏好独立保存，学习记录保持原样。</p><div className="appearance-options">{[{ id: 'deep-space', label: '深空蓝', subtitle: '蓝青色星光' }, { id: 'violet', label: '紫色星云', subtitle: '紫色轨道与星球' }, { id: 'quiet', label: '静谧星空', subtitle: '柔和低亮度' }].map(skin => <button key={skin.id} className={skyTheme === skin.id ? 'active' : ''} aria-pressed={skyTheme === skin.id} onClick={() => setSkyTheme(skin.id)}><span className={`appearance-orb ${skin.id}`} /><strong>{skin.label}</strong><small>{skin.subtitle}</small>{skyTheme === skin.id && <Check size={14} />}</button>)}</div><label className="motion-preference"><input type="checkbox" checked={!paused} onChange={e => setPaused(!e.target.checked)} />播放星系动效</label><p className="scope-note">{reducedMotion ? '系统已开启减少动态效果：穿入、鼠标引力和流光自动简化。' : '暂停时停止星系旋转、鼠标引力和连线流光。触屏设备不显示鼠标跟随。'}</p></>}
        {modal === 'manual' && selected && <><div className="eyebrow">A NEW CONNECTION</div><h2>补充一颗知识星球。</h2><p className="modal-description">为「{selected.title}」添加一个内部知识点。先生成修改预览，由你决定是否接受。</p><form onSubmit={e => { e.preventDefault(); const next = proposeManualAddition(state, selected.id, manualTitle); if (next === state) { notify(state.pendingChange ? '请先处理已有修改建议' : '请输入有效的知识点名称'); return; } setState(next); setModal(null); setPanel('changes'); }}><input aria-label="知识点名称" placeholder="例如：事件委托与冒泡" value={manualTitle} onChange={e => setManualTitle(e.target.value)} maxLength={120} required /><button className="primary-button" type="submit" disabled={!manualTitle.trim() || !!state.pendingChange}><Plus size={14} />生成修改预览</button></form><p className="scope-note">新知识点不会继承父技能的已学状态；这里是本机手动候选，不代表 AI 已核验。</p></>}
        {modal === 'merge' && <><div className="eyebrow">BRING YOUR WORLDS TOGETHER</div><h2>合并前，先看清连接。</h2><p className="modal-description">将「{state.trees.find(t => t.id === mergeSourceId)?.title ?? '所选地图'}」并入「{tree.title}」。仅允许相同领域，原目标与个人能力证据保留。</p><p className="scope-note">合并成员关系不等于自动确认技能等价，也不会复制能力状态。</p><div className="node-actions"><button className="primary-button" disabled={!mergeSourceId || !!state.pendingChange} onClick={() => { if (mergeSourceId) setState(s => mergeDomainTrees(s, mergeSourceId, s.activeTreeId)); setModal(null); returnToGalaxy(); notify('同领域地图已合并，原目标与能力记录保留'); }}><Layers3 size={14} />确认合并</button><button className="secondary-button" onClick={() => setModal(null)}>保留原地图</button></div>{state.pendingChange && <p className="scope-note">请先接受或否决当前修改建议，再合并地图。</p>}</>}
        {modal === 'rollback' && <><div className="eyebrow">YOUR STORY STAYS</div><h2>退回结构，保留积累。</h2><p className="modal-description">撤回最近一次结构变更：{state.history.at(-1)?.title ?? '暂无结构变更'}。已发生的学习自述、自查记录与后续目标依赖继续保留。</p><div className="node-actions"><button className="primary-button" disabled={!state.history.length} onClick={() => { setState(undoGraphChange); setModal(null); returnToGalaxy(); setPanel('changes'); notify('旧结构已恢复，学习记录与后续目标保留'); }}><RotateCcw size={14} />确认退回结构</button><button className="secondary-button" onClick={() => setModal(null)}>保留当前结构</button></div></>}
        {modal === 'account' && <><div className="eyebrow">YOUR PERSONAL SPACE</div><h2>账号与同步。</h2><p className="modal-description">当前 SkillsMap 星空原型使用本机档案，尚未连接服务器账号。现有主应用提供账号工作台，可在独立页面查看。</p><a className="primary-button" href="http://127.0.0.1:5173/" target="_blank" rel="noopener noreferrer">打开已有主应用<ExternalLink size={14} /></a><p className="scope-note">本机记录不会自动上传；真实 AI 与跨设备同步尚未接入此原型。</p></>}
        {modal === 'goal' && <GoalComposer editing={editingGoal} initialTitle={editingGoal ? goal.title : ''} onCreate={(title, boundary) => { setState(s => editingGoal ? { ...s, goals: s.goals.map(g => g.id === goal.id ? { ...g, title, boundary } : g) } : createGoal(s, { title, boundary })); setModal(null); setPanel(null); setSelectedId(null); setFocusedId(null); setTravelling(false); setZoom(1); setPan({ x: 0, y: 0 }); setTab('map'); notify(editingGoal ? '目标与学习边界已更新，现有地图与记录保留' : '演示目标骨架已创建，可以继续细分'); }} currentBoundary={editingGoal ? goal.boundary : ''} />}
        {modal === 'search' && <><div className="eyebrow">FIND YOUR NEXT CONNECTION</div><h2>探索一个技能</h2><div className="search-input"><Search size={18} /><input autoFocus aria-label="搜索关键词" placeholder="搜索主题、知识点或应用…" value={search} onChange={e => setSearch(e.target.value)} /><kbd>ESC</kbd></div><div className="search-results">{searchableNodes.filter(n => !search.trim() || `${n.title} ${n.subtitle}`.toLowerCase().includes(search.toLowerCase())).slice(0, 10).map(n => <button key={n.id} onClick={() => { const t = state.trees.find(t => t.nodeIds.includes(n.id))!; setState(s => ({ ...s, activeTreeId: t.id, activeGoalId: t.goalIds[0] })); selectNode(n, true); setModal(null); }}><span>{nodeIcon(n)}</span><strong>{n.title}</strong><small>{n.kind === 'knowledge' ? '知识点' : n.kind === 'application' ? '应用方向' : '技能主题'}</small><ArrowUpRight size={15} /></button>)}{!searchableNodes.some(n => `${n.title} ${n.subtitle}`.toLowerCase().includes(search.toLowerCase())) && <div className="empty-state">尚未找到这个技能。可以通过新目标创建演示地图。</div>}</div></>}
        {modal === 'profiles' && <><div className="eyebrow">YOUR PERSONAL SPACE</div><h2>本机学习档案</h2><p className="modal-description">每个档案单独保存地图和学习记录。当前原型使用本机档案，尚未连接账号服务。</p><div className="profile-list">{profiles.map(p => <button key={p.id} onClick={() => switchProfile(p.id)}><span className="avatar">{p.name.slice(0, 1)}</span><strong>{p.name}</strong>{p.id === profileId ? <Check size={17} /> : <ArrowRight size={17} />}</button>)}</div><form className="profile-form" onSubmit={e => { e.preventDefault(); if (!profileName.trim()) return; const id = crypto.randomUUID(); setProfiles(p => [...p, { id, name: profileName.trim() }]); setProfileName(''); switchProfile(id); }}><input aria-label="新档案名称" placeholder="为新档案起个名字" value={profileName} onChange={e => setProfileName(e.target.value)} maxLength={20} required /><button className="primary-button" type="submit"><Plus size={14} />新建档案</button></form><button className="text-button" onClick={() => setModal('account')}><UserRound size={14} />账号与同步<ArrowUpRight size={14} /></button></>}
        {modal === 'about' && <><div className="eyebrow">SKILLSMAP / INTERACTIVE PROTOTYPE</div><h2>让每一步学习，彼此相连。</h2><p className="modal-description">这是依据 SkillsMap 需求制作的前端交互原型。示例地图与学习数据为模拟数据，AI 对话、目标生成和自查反馈为本地演示。</p><div className="about-list"><span><Check size={15} />三类关系与多尺度地图</span><span><Check size={15} />个人能力、图结构与自查证据分别保存</span><span><Check size={15} />外部资源、扩展预览、否决与退回</span><span><Network size={15} />账号、真实 AI 与服务端持久化待接入</span></div><div className="reference-credit">视觉与交互参考用户指定的 <a href="https://www.douyin.com/user/self?modal_id=7226996134596627771&amp;showTab=record" target="_blank" rel="noopener noreferrer">BlueYard 星空网页视频<ExternalLink size={11} /></a>。粒子、鼠标引力与技能交互独立实现。</div></>}
      </section></div>}
    </div>
  );
}

function GoalComposer({ onCreate, currentBoundary, initialTitle, editing }: { onCreate: (title: string, boundary: string) => void; currentBoundary: string; initialTitle: string; editing: boolean }) {
  const [step, setStep] = useState(0), [title, setTitle] = useState(initialTitle), [foundation, setFoundation] = useState(currentBoundary.match(/^(刚刚开始|会一些基础|有过项目经验)；/)?.[1] ?? '会一些基础'), [boundary, setBoundary] = useState(currentBoundary.replace(/^(刚刚开始|会一些基础|有过项目经验)；/, ''));
  return <><div className="goal-symbol"><Orbit size={35} strokeWidth={1} /></div><div className="eyebrow">A NEW WORLD STARTS WITH A QUESTION</div><h2>{step === 0 ? (editing ? '调整你的探索方向。' : '你想探索什么？') : '让这条路线，更适合你。'}</h2><p className="modal-description">{step === 0 ? '一个想法、一项技能，或一个你想做出来的作品。' : '我们先了解基础和边界，地图可以在学习中继续生长。'}</p><span className="dialog-demo-label">演示对话</span>{step === 0 ? <form onSubmit={e => { e.preventDefault(); if (title.trim()) setStep(1); }}><textarea className="goal-input" aria-label="新的学习目标" autoFocus placeholder="例如：我想用 AI 做一个论文阅读助手…" value={title} onChange={e => setTitle(e.target.value)} maxLength={120} required /><div className="goal-examples">{['做一个 AI 应用', '学习交互设计', '理解机器学习'].map(t => <button type="button" key={t} onClick={() => setTitle(t)}>{t}<ArrowUpRight size={11} /></button>)}</div><button className="primary-button goal-continue" type="submit">一起规划下一步<ArrowRight size={15} /></button></form> : <form onSubmit={e => { e.preventDefault(); onCreate(title.trim(), `${foundation}；${boundary.trim() || '先了解主要知识，再按需深入'}`); }}><div className="goal-user-message">{title}</div><div className="clarification-question"><span><Sparkles size={14} /></span>你现在有哪些基础？</div><div className="foundation-options">{['刚刚开始', '会一些基础', '有过项目经验'].map(f => <button key={f} className={foundation === f ? 'active' : ''} type="button" onClick={() => setFoundation(f)}>{foundation === f && <Check size={12} />}{f}</button>)}</div><label className="boundary-label" htmlFor="goal-boundary">这次想学到什么程度？有哪些暂时不学的内容？</label><textarea id="goal-boundary" className="boundary-input" value={boundary} onChange={e => setBoundary(e.target.value)} placeholder="例如：先做出可运行作品，暂时不深入模型训练。" /><div className="goal-modal-actions"><button className="text-button" type="button" onClick={() => setStep(0)}><ArrowLeft size={14} />修改目标</button><button className="primary-button" type="submit"><Sparkles size={14} />{editing ? '保存目标与边界' : '创建演示地图'}</button></div><p className="scope-note">{editing ? '保存边界，保留现有图；自动调整地图待接入 AI。' : '创建可探索的示例骨架；真实开放领域生成待接入 AI。'}</p></form>}</>;
}
