import {
  buildAccountExport,
  accountExportMarkdown,
} from "../features/auth/account-export";
import { visibleSkills } from "../features/skill-map/visible-skills";
import { treeLayout } from "../features/skill-map/tree-layout";
import {initialHandles,skillNodeSize} from "../features/skill-map/node-handles";
import useMapPerformance from "../shared/hooks/useMapPerformance";
import { eventKey, indexEvents } from "../features/learner/event-index";
import "../features/skill-map/map-performance.css";
import AgentPane from "../features/tutor/AgentPane";
import GoalConversationDialog from "../features/goals/GoalConversationDialog";
import AgentWorkbench from "../features/tutor/AgentWorkbench";

import useAIChat from "../features/tutor/use-ai-chat";
import useAgentWorkspaceSync from "../features/tutor/useAgentWorkspaceSync";
import MapChangeReplay from "../features/graph-changes/MapChangeReplay";
import ResourceEvidence from "../features/learner/ResourceEvidence";
import useLearningFootprints from "../features/learner/useLearningFootprints";
import { FootprintLayer, FootprintHistory } from "../features/learner/LearningFootprints";
import LearningStudio, { StudioMapPreview, type StudioMode } from "../features/learner/LearningStudio";
import useLearningStudio from "../features/learner/useLearningStudio";
import LearningInsights, {BlindSpotLayer, type BlindFilter} from "../features/learner/LearningInsights";
import useLearningInsights, {type InsightMode} from "../features/learner/useLearningInsights";
import "../features/learner/learning-discovery.css";
import { matchesFootprint, type FootprintFilter } from "../features/learner/footprint-model";
import { Footprints, Flag, Radar, GitCompareArrows } from "lucide-react";
import useAgentSplit from "../shared/hooks/useAgentSplit";
import type { CSSProperties } from "react";
import { resolveThemeLayout } from "../themes/theme-types";
import { getTheme } from "../themes/registry";
import JourneyViews from "../features/learner/JourneyViews";
import useLearningWorkspace from "../features/learner/useLearningWorkspace";
import LearnerPosition from "../features/learner/LearnerPosition";
import AccountLibrary from "../features/learner/AccountLibrary";
import { safeSourceUrl } from "../features/graph-changes/candidate-review";
import SelfReportDialog, {
  type ReportTarget,
} from "../features/learner/SelfReportDialog";
import { effectiveEvents } from "../features/learner/evidence-state";
import { learningQueue } from "../features/learner/learning-queue";
import {
  prerequisiteLabels,
  prerequisiteSections,
} from "../features/learner/prerequisites";
import GameChrome from "./GameChrome";
import { organicLayout } from "../features/skill-map/organic-layout";
import useThemeView from "../shared/hooks/useThemeView";
import { useCallback, useEffect, useMemo, useState, useRef } from "react";
import ServerWorkspace from "../features/auth/ServerWorkspace";
import useAccountWorkspace from "../features/auth/useAccountWorkspace";
import { BRAND } from "../shared/lib/brand";
import { publicRequestMessage } from "../shared/components/RequestDiagnostics";
import AccountAccess, {
  AccountCandidate,
} from "../features/auth/AccountAccess";
import { emptyGoal, emptySelection, workingGraph, workingPatchId } from "../features/auth/account-workspace";
import { currentTargetEvidence, currentTargetLabel, currentTargetState } from "../features/learner/learning-evidence";
import RulePracticeDialog from "../features/assessment/RulePracticeDialog";
import AgentPracticeDialog, { type PracticeDraft } from "../features/assessment/AgentPracticeDialog";
import PracticeReviewHint from "../features/assessment/PracticeReviewHint";
import useRulePracticeHistory from "../features/assessment/useRulePracticeHistory";
import EvidenceWorkspace from "../features/assessment/EvidenceWorkspace";
import type {
  GoalInput,
  ViewState,
  GraphPatch,
  GoalMemoryImpact,
  AgentNodeResource,
} from "../../../../packages/contracts/api/contracts";
import { resourceTitle, resourceDifficulty } from "../features/learner/resource-metadata";
import { BusinessClient } from "../shared/api/business-client";
import "../styles/account-workbench.css";
import {
  ReactFlow,
  getNodesBounds,
  getViewportForBounds,
  Background,
  BackgroundVariant,
  MiniMap,
  MarkerType,
  useReactFlow,
  type Edge,
  type NodeChange,
  type Viewport,
} from "@xyflow/react";
import {
  ArrowUpRight,
  ArrowRight,
  Plus,
  Search,
  Map,
  Route,
  History as HistoryIcon,
  Fingerprint,
  Settings2,
  CircleHelp,
  ChevronDown,
  ChevronRight,
  Check,
  GitBranch,
  Sparkles,
  BookOpen,
  ExternalLink,
  X,
  Compass,
  Clock3,
  Send,
  Download,
  Focus,
  ZoomIn,
  ZoomOut,
  List,
  RotateCcw,
  Combine,
  SlidersHorizontal,
  CircleDot,
  LoaderCircle,
  AlertTriangle,
  Layers3,
  MessageSquare,
  PanelRightClose,
  Network,
  Link2,
  PanelLeftOpen,
  Move,
} from "lucide-react";
import {
  acceptProposal,
  checkFor,
  makeExpansion,
  relationLabels,
  resourcesFor,
  uid,
  type Goal,
  type Proposal,
  type Skill,
  type Workspace,
  type LearnerEvent,
} from "../features/skill-map/skill-graph";
import {
  exportFile,
  loadWorkspace,
  saveWorkspace,
} from "../shared/lib/workspace-storage";
import {
  generateGoal,
  proposeExpansion,
  type MockScenario,
} from "../shared/api/mock-service";
import SkillNode, { type FlowSkillNode } from "../features/skill-map/SkillNode";
import Modal from "../shared/components/Modal";
import ThemeBackdrop from "../features/skill-map/ThemeBackdrop";
import {orbOffset,visibleMapRect,focusEase} from "../features/skill-map/map-focus-geometry";
import { useTheme, ThemeSwitcher } from "./ThemeProvider";
import ThemeFrame from "../shared/components/ThemeFrame";
import GameIcon from "../shared/components/GameIcon";
import SkillGlyph from "../shared/components/SkillGlyph";
import HoverTooltip from "../shared/components/HoverTooltip";
import LuminousEdge from "../features/skill-map/LuminousEdge";

const nodeTypes = { skill: SkillNode };
const edgeTypes = { luminous: LuminousEdge };
const initial = loadWorkspace();
type Tab = "map" | "route" | "memory" | "history";
type NewGoalInput = {
  title: string;
  purpose: string;
  level: string;
  boundary: string;
  domain: string;
  included?: string;
  excluded?: string;
  depth?: GoalInput["boundary"]["target_depth"];
};
type LearningResourceCard = {
  title: string;
  url: string;
  verification_status: string;
  platform: string;
  difficulty: string;
  type: string;
  rankingReasons: string[];
  rank: number | null;
  sourceKind: "ranked" | "reference";
  evidence?: AgentNodeResource;
};

export default function App() {
  const { theme } = useTheme();
  const agentSplit = useAgentSplit();
  const themeDefinition = getTheme(theme);
  const skin = themeDefinition.base;
  const atlasLayout = resolveThemeLayout(themeDefinition) === "atlas";
  const separateView = atlasLayout || skin !== "water";
  const colors = themeDefinition.relations;
  const [serverOpen, setServerOpen] = useState(false);
  const [agentWorkbenchOpen, setAgentWorkbenchOpen] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const account = useAccountWorkspace();
  const cloud = account.active;
  const [accountOpen, setAccountOpen] = useState(false);
  const [localWorkspace, setWorkspace] = useState<Workspace>(initial.workspace);
  const workspace = cloud ? account.workspace : localWorkspace;
  const goal =
    workspace.goals.find((g) => g.id === workspace.activeGoalId) ??
    (!cloud ? workspace.goals[0] : undefined) ??
    emptyGoal;
  const [selectedId, setSelectedId] = useState(goal.skills[4]?.id);
  const [selectionRevision,setSelectionRevision]=useState(0);
  const selected =
    goal.skills.find((s) => s.id === selectedId) ??
    goal.skills[0] ??
    emptySelection;
  const [cloudView, setCloudView] = useState<ViewState | null>(null);
  const geometryGuardUntil = useRef(0);
  const [viewDirty, setViewDirty] = useState(false);
  const viewSaveInFlight = useRef(false);
  const viewSaveAttempts = useRef({key: "", signature: "", count: 0});
  const [viewSaveTick, setViewSaveTick] = useState(0);
  const [viewEpoch, setViewEpoch] = useState(0);
  const [tab, setTab] = useState<Tab>("map");
  const [detailTab, setDetailTab] = useState<"learn" | "relations">("learn");
  const [modal, setModal] = useState<
    | "new"
    | "edit"
    | "check"
    | "rule-check"
    | "agent-check"
    | "manual"
    | "export"
    | "merge"
    | "settings"
    | null
  >(null);
  const [includeExportEvents, setIncludeExportEvents] = useState(true);
  const [includeExportPractices, setIncludeExportPractices] = useState(false);
  const [practiceDraft, setPracticeDraft] = useState<(PracticeDraft & {owner:string;goalId:string;nodeId:string;conversationId:string}) | null>(null);
  const [reportTarget, setReportTarget] = useState<ReportTarget | null>(null);
  const [agentGoalDraftId, setAgentGoalDraftId] = useState<string | null>(null);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [newStep, setNewStep] = useState(0);
  const [input, setInput] = useState<NewGoalInput>({
    title: "",
    purpose: "",
    level: "",
    boundary: "",
    domain: "自定义领域",
  });
  const [job, setJob] = useState("");
  const [toast, setToast] = useState(initial.warning ?? "");
  const [zoom, setZoom] = useState(0.65);
  const [showDetails, setShowDetails] = useState(false);
  const [arrivals, setArrivals] = useState<Record<string, number>>({});
  const [layout, setLayout] = useState<"map" | "tree">("map");
  const [editingLayout, setEditingLayout] = useState(false);
  const [deletingGoal,setDeletingGoal]=useState<Goal|null>(null);
  const [deletionMemories,setDeletionMemories]=useState<GoalMemoryImpact|null>(null);
  const [deletionError,setDeletionError]=useState("");
  const [memoryHandling,setMemoryHandling]=useState<"keep_shared"|"delete">("keep_shared");
  useEffect(() => {
    let cancelled=false;
    setDeletionMemories(null);setDeletionError("");setMemoryHandling("keep_shared");
    if (deletingGoal && cloud) account.goalMemoryImpact(deletingGoal.id).then(value => {
      if(!cancelled)setDeletionMemories(value);
    }).catch(() => {if(!cancelled)setDeletionError("暂时无法读取相关记忆，请关闭后重试。");});
    return () => {cancelled=true;};
  },[deletingGoal?.id,cloud]);
  const [dragPositions, setDragPositions] = useState<Record<string, {x: number; y: number}>>({});
  const [nodeMeasurements, setNodeMeasurements] = useState<Record<string, {width: number; height: number}>>({});
  const measureNodes = useCallback((changes: NodeChange<FlowSkillNode>[]) => {
    setNodeMeasurements(previous => {
      let next = previous;
      for (const change of changes) {
        if (change.type !== "dimensions" || !change.dimensions) continue;
        const {width, height} = change.dimensions;
        if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) continue;
        if (next[change.id]?.width === width && next[change.id]?.height === height) continue;
        if (next === previous) next = {...previous};
        next[change.id] = {width, height};
      }
      return next;
    });
  }, []);
  const [asList, setAsList] = useState(false);
  const [query, setQuery] = useState("");
  const [rightOpen, setRightOpen] = useState(false);
  useEffect(() => {
    if (tab !== "map") setRightOpen(false);
  }, [tab]);
  const [navExpanded, setNavExpanded] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const mapRegion = useRef<HTMLElement>(null);
  const [style, setStyle] = useState("用直觉和类比");
  const [learningStyle, setLearningStyle] = useState(style);
  useEffect(() => {
    const timer = window.setTimeout(() => setLearningStyle(style), 300);
    return () => window.clearTimeout(timer);
  }, [style]);
  const assistant = useAIChat({
    open: chatOpen,
    cloud,
    owner: account.session?.user?.user_id ?? "",
    goalId: goal.id === emptyGoal.id ? "" : goal.id,
    selected,
    nodeId: account.tree && workingGraph(account.tree)?.nodes.some((n) => n.node_id === selected.id) ? selected.id : null,
    contextRevision:selectionRevision,
    style,
  });
  const [resourceType, setResourceType] = useState("全部");
  const [resourceEvidence,setResourceEvidence]=useState<AgentNodeResource|null>(null);
  const [replayOpen,setReplayOpen]=useState(false),[replayIds,setReplayIds]=useState<string[]>([]);
  const [footprintsOpen,setFootprintsOpen]=useState(false),[footprintNode,setFootprintNode]=useState<string|null>(null);
  const [footprintFilter,setFootprintFilter]=useState<FootprintFilter>("all");
  const openFootprint=useCallback((id:string)=>setFootprintNode(id),[]);
  useEffect(()=>{setFootprintsOpen(false);setFootprintNode(null);setFootprintFilter("all");},[account.goalId,account.session?.user?.user_id]);
  const focusReplay=useCallback((ids:string[])=>setReplayIds(old=>JSON.stringify(old)===JSON.stringify(ids)?old:ids),[]);
  const [practiceActivity,setPracticeActivity]=useState<"exercise"|"project">("exercise");
  const [studioMode,setStudioMode]=useState<StudioMode|null>(null),[studioMap,setStudioMap]=useState(false);
  const [studioIntent,setStudioIntent]=useState<{owner:string;goal:string;node:string;message:string;bridge?:import("../../../../packages/contracts/api/contracts").AgentBridgeContext}|null>(null);
  const [insightMode,setInsightMode]=useState<InsightMode|null>(null),[blindMap,setBlindMap]=useState(false);
  const [blindFilter,setBlindFilter]=useState<BlindFilter>("all"),[blindNode,setBlindNode]=useState<string|null>(null);
  const [bridgeNavigation,setBridgeNavigation]=useState<{owner:string;goal:string;node:string}|null>(null);
  const openBlindNode=useCallback((id:string)=>{setBlindNode(id);setInsightMode("blind");},[]);
  useEffect(()=>{setInsightMode(null);setBlindMap(false);setBlindNode(null);setBlindFilter("all");},[account.goalId,account.session?.user?.user_id]);
  useEffect(()=>{
    if(!bridgeNavigation || account.goalId!==bridgeNavigation.goal)return;
    setBridgeNavigation(null);
    if(bridgeNavigation.owner!==account.session?.user?.user_id)return;
    setSelectedId(bridgeNavigation.node);setRightOpen(true);
  },[bridgeNavigation,account.goalId,account.session?.user?.user_id]);
  useEffect(()=>{setStudioMode(null);setStudioMap(false);setStudioIntent(null);},[account.goalId,account.session?.user?.user_id]);
  const projectPending=useRef<{owner:string;goal:string;node:string;thread:string;question:string;known:Set<string>}|null>(null);
  const replayPatches=useMemo(()=>account.tree?.patches.filter(p=>account.tree?.jobs.some(j=>
    j.result_patch_id===p.patch_id && j.status==="succeeded") && (p.status==="proposed" || p.status==="accepted")) ?? [],[account.tree]);
  useEffect(()=>{setReplayOpen(false);setReplayIds([]);setResourceEvidence(null);projectPending.current=null;},[account.goalId,account.session?.user?.user_id]);
  useEffect(()=>setResourceEvidence(null),[selected.id]);
  const mapTaskRunning = Boolean(cloud && account.currentJob && ["queued", "running"].includes(account.currentJob.status));
  const [pendingThread, setPendingThread] = useState<{conversation_id:string;goal_id:string|null}|null>(null);
  const mapSync=useAgentWorkspaceSync({enabled:cloud,owner:account.session?.user?.user_id ?? "",goalId:account.goalId,
    conversation:assistant.conversation,busy:account.busy,
    reload:id=>account.goalId ? account.sync() : account.loadGoal(id)});
  useEffect(()=>{
    const pending=projectPending.current;
    if(!pending || assistant.busy)return;
    if(pending.owner!==account.session?.user?.user_id || pending.goal!==account.goalId || pending.node!==selected.id ||
      pending.thread!==assistant.conversation?.conversation_id){projectPending.current=null;return;}
    const record=assistant.conversation.messages.flatMap(m=>m.actions).filter(a=>a.status==="completed" && a.kind==="practice")
      .map(a=>a.data.practice as import("../../../../packages/contracts/api/contracts").AgentPracticeRecord|undefined)
      .find(r=>r?.activity==="project" && r.stage==="feedback" && r.question_id===pending.question && !pending.known.has(r.record_id));
    if(!record){if(assistant.error)projectPending.current=null;return;}
    projectPending.current=null;
    if(record.validity?.status!=="current")return;
    void assistant.send("根据作品反馈，继续调整学习路线。",`请读取已保存的小项目反馈 ${record.record_id}，按真实作品中表现出的薄弱范围检查当前路线，必要时只调整受影响的节点，给出下一步。不把AI反馈当作独立掌握，不重复出题。`).then(()=>refreshAccountLearning());
  },[assistant.conversation,assistant.busy,assistant.error,account.goalId,account.session?.user?.user_id,selected.id]);
  useEffect(() => {
    if (!pendingThread || pendingThread.goal_id && pendingThread.goal_id !== goal.id) return;
    const id = pendingThread.conversation_id;
    setPendingThread(null); void assistant.openConversation(id);
  }, [pendingThread, goal.id, assistant.busy]);
  useEffect(() => {
    if (cloud && modal === "new" && account.session?.user && assistant.status.agent_mode && !agentGoalDraftId) {
      setModal(null);
      setChatOpen(true);
      beginNewGoal();
    }
  }, [cloud, modal, agentGoalDraftId, account.session?.user?.user_id, assistant.status.agent_mode]);
  const practices = useRulePracticeHistory(
    cloud &&
      Boolean(account.session?.user) &&
      goal.id !== emptyGoal.id &&
      (tab === "history" || modal === "export"),
    goal.id,
    `${account.session?.user?.user_id ?? ""}:${account.restore}:${modal}`,
  );
  const [learnerRevision, setLearnerRevision] = useState(0);
  const insights=useLearningInsights({mode:cloud ? insightMode ?? (blindMap?"blind":null) : null,
    owner:account.session?.user?.user_id ?? "",goalId:account.goalId,goalVersion:account.tree?.goal.goal_version ?? 1,
    graphVersion:account.tree?.goal.graph_version ?? 0,patchId:workingPatchId(account.tree),
    revision:`${account.dataRevision}:${assistant.conversation?.conversation_version ?? 0}:${learnerRevision}`});
  const blindById=useMemo(()=>new globalThis.Map((blindMap && !insights.error ? insights.blind?.nodes ?? []:[]).map(n=>[n.node_id,n])),[blindMap,insights.blind,insights.error]);
  const studio=useLearningStudio({enabled:cloud && Boolean(studioMode || studioMap),owner:account.session?.user?.user_id ?? "",
    goalId:account.goalId,goalVersion:account.tree?.goal.goal_version ?? 1,graphVersion:account.tree?.goal.graph_version ?? 0,
    patchId:workingPatchId(account.tree),revision:`${account.dataRevision}:${assistant.conversation?.conversation_version ?? 0}:${learnerRevision}`});
  const studioRoles=useMemo(()=>new globalThis.Map((studioMap && studio.preview ? studio.preview.route.steps : []).map(x=>[x.node_id,x.role])),[studioMap,studio.preview]);
  useEffect(()=>{
    if(!studioIntent || assistant.busy || selected.id!==studioIntent.node)return;
    setStudioIntent(null);
    if(studioIntent.owner!==account.session?.user?.user_id || studioIntent.goal!==account.goalId)return;
    void assistant.send(studioIntent.message,undefined,undefined,studioIntent.bridge).then(()=>refreshAccountLearning());
  },[studioIntent,selected.id,assistant.busy,account.goalId,account.session?.user?.user_id]);
  const footprints=useLearningFootprints({enabled:cloud && footprintsOpen,owner:account.session?.user?.user_id ?? "",
    goalId:account.goalId,nodeId:footprintNode,goalVersion:account.tree?.goal.goal_version ?? 1,
    graphVersion:account.tree?.goal.graph_version ?? 0,patchId:workingPatchId(account.tree),
    revision:`${account.dataRevision}:${assistant.conversation?.conversation_version ?? 0}:${learnerRevision}`});
  const footprintsById=useMemo(()=>new globalThis.Map((footprintsOpen && !footprints.error ? footprints.value?.nodes ?? []:[]).map(n=>[n.node_id,n])),[footprintsOpen,footprints.value,footprints.error]);
  const learning = useLearningWorkspace(
    cloud && Boolean(account.session?.user) && goal.id !== emptyGoal.id,
    goal.id,
    goal.skills.some((s) => s.id === selected.id) ? selected.id : null,
    `${account.session?.user?.user_id ?? ""}:${goal.version}:${account.tree?.goal.goal_version ?? 0}:${account.tree?.goal.graph_version ?? 0}:${workingPatchId(account.tree)}:${account.restore}:${workspace.events.length}:${assistant.conversation?.conversation_version ?? 0}:${learningStyle}:${learnerRevision}`,
  );
  const refreshAccountLearning = useCallback(async () => {
    await account.sync();
    await learning.refresh();
  }, [account.sync, learning.refresh]);
  const learnerState = learning.learnerState;
  const currentSkill = goal.skills.find(s => s.id === learnerState?.position.node_id) ?? goal.skills.find(s => s.kind === "goal");
  const selectedResources = useMemo(() => {
    if (!cloud) return resourcesFor(selected).map((resource): LearningResourceCard => ({
      ...resource,
      verification_status: "unverified",
      rankingReasons: [],
      rank: null,
      sourceKind: "reference",
    }));
    const graph = account.tree ? workingGraph(account.tree) : null;
    const refs = new Set(graph?.nodes.find(n => n.node_id === selected.id)?.evidence_refs ?? []);
    const plan = learning.value?.agent_plan;
    if (!learning.value?.agent_plan_stale)
      for (const step of plan?.steps ?? []) if (step.node_id === selected.id) for (const id of step.source_ids) refs.add(id);
    const chatSources = assistant.messages.filter(m => m.contextTitle === selected.title || m.actions?.some(a => a.node_id === selected.id)).flatMap(m => m.result?.sources ?? []);
    const ranked=(learning.value?.resources ?? []).flatMap((entry, index) => {
      const item = entry && typeof entry === "object" ? entry as Record<string, unknown> : {};
      const value = item.resource && typeof item.resource === "object" ? item.resource as Record<string, unknown> : null;
      if (!value || typeof value.title !== "string" || typeof value.url !== "string" || typeof value.verification_status !== "string") return [];
      const ranking = item.ranking && typeof item.ranking === "object" ? item.ranking as Record<string, unknown> : {};
      return [{title:value.title,url:value.url,verification_status:value.verification_status,
        platform:typeof value.platform === "string" ? value.platform : "外部来源",
        difficulty:typeof value.difficulty === "string" ? value.difficulty : "",
        type:/bilibili\.com\/video|youtube\.com\/watch|youtu\.be/i.test(value.url)?"视频检索":/github\.com/i.test(value.url)?"代码检索":"文档",
        rankingReasons:Array.isArray(ranking.reasons) ? ranking.reasons.filter((reason):reason is string=>typeof reason === "string") : [],
        rank:index + 1, sourceKind:"ranked" as const}];
    });
    const fallback = [
      ...(graph?.sources ?? []).filter(s => refs.has(s.source_id)),
      ...(!learning.value?.agent_plan_stale?plan?.sources ?? []:[]).filter(s => refs.has(s.source_id)),
      ...chatSources,
      ...(learning.value?.node_resources ?? []).filter(r=>r.node_id===selected.id).map(r=>r.source),
    ].map(s=>({title:s.title,url:s.url,verification_status:s.verification_status,
      platform:"外部来源",difficulty:"",
      type:/bilibili\.com\/video|youtube\.com\/watch|youtu\.be/i.test(s.url)?"视频检索":/github\.com/i.test(s.url)?"代码检索":"文档",
      rankingReasons:[] as string[],rank:null,sourceKind:"reference" as const} as LearningResourceCard));
    const bound=(learning.value?.node_resources ?? []).filter(r=>r.node_id===selected.id);
    const staleUrls=new Set(bound.filter(r=>r.validity?.status==="needs_update").map(r=>r.source.url));
    const sources = [...ranked, ...fallback].filter(r=>!staleUrls.has(r.url)).map(r=>({...r,evidence:bound.find(b=>b.source.url===r.url)}));
    const unavailable=new Set(sources.filter(s=>s.verification_status==='unreachable').map(s=>s.url));
    const byUrl = new globalThis.Map<string, LearningResourceCard>();
    for (const source of sources) {
      const title = resourceTitle(source.title);
      if (title && !byUrl.has(source.url) && !unavailable.has(source.url) && safeSourceUrl(source.url) && !/search\.bilibili\.com|github\.com\/search|[?&](?:q|keyword)=/i.test(source.url)) byUrl.set(source.url, {...source, title, difficulty:resourceDifficulty(source.difficulty)});
    }
    return [...byUrl.values()].map(s => ({
      ...s,
      platform:new URL(s.url).hostname,
    }));
  }, [cloud, selected, account.tree, learning.value, assistant.messages]);
  useEffect(() => {
    if (cloud && assistant.conversation && !assistant.busy)
      void assistant.refreshConversation();
  }, [cloud, goal.id, goal.version, workspace.events.length]);
  const [answer, setAnswer] = useState<number | null>(null);
  const [checked, setChecked] = useState(false);
  const [manual, setManual] = useState("");
  const [scenario, setScenario] = useState<MockScenario>("normal");
  const [reduced, setReduced] = useState(
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [saved, setSaved] = useState(true);
  const previousGoalId = useRef(goal.id);
  const flow = useReactFlow<FlowSkillNode, Edge>();
  const rendering = useMapPerformance(
    goal.skills.length,
    goal.links.length,
    reduced,
  );
  const duration = rendering.motion ? 450 : 0;
  const density = zoom < 0.55 ? "overview" : zoom < 1.05 ? "topics" : "detail";
  const detailVisible = showDetails || zoom >= 0.9;
  const allRelationsVisible = zoom >= 1.25;
  const activeGoal = useRef(goal.id);
  activeGoal.current = goal.id;
  const busy =
    Boolean(job) || (cloud && (account.busy || Boolean(account.job)));
  const beginNewGoal = () => {
    if (busy || assistant.busy || !assistant.newGoal()) return;
    account.startNewGoal();
    setTab("map"); setAsList(false); setRightOpen(false);
    setChatOpen(true); setQuery("");
  };
  useEffect(() => { setEditingLayout(false); setDragPositions({}); }, [goal.id, layout]);
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = (event: MediaQueryListEvent) => setReduced(event.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  useEffect(() => {
    setSaved(initial.readOnly ? false : saveWorkspace(localWorkspace));
  }, [localWorkspace]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 6000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    if (!Object.keys(arrivals).length) return;
    const timer = setTimeout(() => setArrivals({}), 1700);
    return () => clearTimeout(timer);
  }, [arrivals]);
  useEffect(() => {
    setSelectedId(goal.skills[4]?.id ?? goal.skills[0]?.id);
    setArrivals({});
    setProposal(null);
    setShowDetails(false);
    setQuery("");
    if (previousGoalId.current !== goal.id) {
      previousGoalId.current = goal.id;
      setRightOpen(false);
    }
    setModal(null);
    setReportTarget(null);
  }, [goal.id, cloud]);
  const previousNodes=useRef({goalId:goal.id,ids:new Set(goal.skills.map(s=>s.id))});
  useEffect(()=>{
    const before=previousNodes.current;
    const added=goal.skills.filter(s=>!before.ids.has(s.id));
    previousNodes.current={goalId:goal.id,ids:new Set(goal.skills.map(s=>s.id))};
    if(cloud && (before.goalId===goal.id || before.goalId===emptyGoal.id) && added.length)
      setArrivals(Object.fromEntries(added.map((s,index)=>[s.id,index])));
  },[cloud,goal.id,goal.skills]);
  useEffect(() => setReportTarget(null), [account.session?.user?.user_id]);
  useEffect(() => {
    if (!cloud) {
      setCloudView(null);
      setViewDirty(false);
      return;
    }
    const view = account.tree?.view ?? null;
    geometryGuardUntil.current = Date.now() + 600;
    setCloudView(view);
    setViewEpoch((v) => v + 1);
    setViewDirty(false);
    setLayout(view?.layout ?? "map");
    setSelectedId(view?.focused_node_id ?? goal.skills[0]?.id);
    setRightOpen(false);
    // Restoration is explicit; ordinary event/patch refreshes preserve the user's viewport.
  }, [cloud, goal.id, account.restore]);
  const activeEvents = useMemo(
    () => effectiveEvents(workspace.events),
    [workspace.events],
  );
  const learningIndex = useMemo(
    () => indexEvents(activeEvents, cloud),
    [activeEvents, cloud],
  );
  const eventsFor = useCallback(
    (node: Skill) => {
      const key = eventKey(goal.id, node, cloud);
      return key ? (learningIndex.get(key) ?? []) : [];
    },
    [learningIndex, cloud, goal.id],
  );
  const advice = cloud ? account.tree?.advice : undefined;
  const recommendedNodeIds = advice?.actions.map(a=>a.node_id).filter((id): id is string=>!!id) ?? [];
  const algorithmNext=learning.value?.plan?.selected_action as {target_node_id?:string}|undefined;
  const stateFor = useCallback(
    (node: Skill): "new" | "reported" | "checked" => {
      if (cloud) {
        return currentTargetState(currentTargetEvidence(learning.value, node.id));
      }
      const events = eventsFor(node);
      return events.some((e) => e.type === "check" && e.result)
        ? "checked"
        : events.some((e) => e.type === "self-report")
          ? "reported"
          : "new";
    },
    [eventsFor, cloud, learning.value],
  );
  const nextQueue = useMemo(() => learningQueue(goal,new Set(goal.skills.filter(s => stateFor(s)==="checked").map(s => s.id)),
    learnerState?.position?.node_id ?? algorithmNext?.target_node_id ??
    (!learning.value?.agent_plan_stale ? learning.value?.agent_plan?.steps[0]?.node_id : null) ?? recommendedNodeIds[0]),
    [goal,stateFor,learning.value,learnerState,algorithmNext?.target_node_id,recommendedNodeIds.join("|")]);
  const nextSkill=nextQueue.order[0];
  const reported = useMemo(
    () => goal.skills.filter((s) => stateFor(s) !== "new").length,
    [goal.skills, stateFor],
  );
  const linkLabels = useMemo(
    () => prerequisiteLabels(goal.links),
    [goal.links],
  );
  const searchResults = useMemo(
    () =>
      query
        ? goal.skills
            .filter((s) => s.title.toLowerCase().includes(query.toLowerCase()))
            .slice(0, 6)
        : [],
    [goal.skills, query],
  );
  const visible = useMemo(
    () => {
      const items = visibleSkills(
        goal.skills,
        selected,
        detailVisible,
        showDetails,
        rendering.economy,
        query,
      );
      if (!query && cloud && currentSkill) {
        const known = new Set(items.map(s => s.id));
        let current: Skill | undefined = currentSkill;
        while (current && !known.has(current.id)) {
          items.push(current); known.add(current.id);
          current = goal.skills.find(s => s.id === current?.parent);
        }
      }
      return items;
    },
    [
      goal.skills,
      selected,
      detailVisible,
      showDetails,
      rendering.economy,
      query,
      currentSkill,
      cloud,
    ],
  );
  const visibleIds = useMemo(
    () => new Set(visible.map((s) => s.id)),
    [visible],
  );
  const focusIntent=useRef<{goalId:string;nodeId:string}|null>(null);
  const select = useCallback(
    (id: string) => {
      focusIntent.current={goalId:goal.id,nodeId:id};
      setSelectionRevision(value=>value+1);
      setSelectedId(id);
      setRightOpen(true);
      setDetailTab("learn");
      if (cloud) setViewDirty(true);
    },
    [cloud,goal.id],
  );
  const { view: guestThemeView, updateView: updateThemeView } = useThemeView(
    goal.id,
    theme,
    !cloud,
    layout,
  );
  const cloudThemeView = useMemo(
    () => ({
      viewport: cloudView && cloudView.view_version > 0 ? cloudView.layout===layout ? cloudView.viewport : cloudView.layouts?.[layout]?.viewport : undefined,
      positions: Object.fromEntries(
        (cloudView?.layout===layout ? cloudView.positions : cloudView?.layouts?.[layout]?.positions ?? []).map((p) => [
          p.node_id,
          { x: p.x, y: p.y },
        ]),
      ),
    }),
    [cloudView,layout],
  );
  const themeView = cloud ? cloudThemeView : guestThemeView;
  const atlasPositions = useMemo(
    () => organicLayout(goal.skills, goal.links),
    [goal.skills, goal.links],
  );
  const fittingTheme = useRef(false);
  const autoFitEpoch = useRef(0);
  const previousTheme = useRef(theme);
  useEffect(() => {
    if (previousTheme.current === theme) return;
    previousTheme.current = theme;
    fittingTheme.current = true;
    geometryGuardUntil.current = Date.now() + 600;
    const fitTicket = ++autoFitEpoch.current;
    const frame = requestAnimationFrame(() => {
      if (fitTicket !== autoFitEpoch.current) return;
      if (separateView && themeView.viewport)
        void flow.setViewport(themeView.viewport, { duration: 0 });
      else void flow.fitView({ padding: 0.18, maxZoom: 0.9, duration: 0 });
    });
    const timer = setTimeout(() => {
      if (fitTicket === autoFitEpoch.current) fittingTheme.current = false;
    }, 250);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    };
  }, [theme, flow, themeView.viewport, separateView]);
  const treePositions = useMemo(() => treeLayout(goal.skills, goal.links), [goal.skills, goal.links]);
  const positionFor = useCallback(
    (s: Skill) => {
      if (layout === "tree") return treePositions[s.id] ?? s.position;
      if (dragPositions[s.id]) return dragPositions[s.id];
      const stored = themeView.positions?.[s.id];
      if (layout === "map")
        return !separateView
          ? s.position
          : (stored ?? atlasPositions[s.id] ?? s.position);
      return stored ?? treePositions[s.id] ?? s.position;
    },
    [
      goal.skills,
      layout,
      theme,
      themeView.positions,
      atlasPositions,
      treePositions,
      separateView,
      dragPositions,
      cloud,
      cloudView?.layout,
    ],
  );
  const nodes = useMemo<FlowSkillNode[]>(
    () =>
      visible.map((s) => ({
        id: s.id,
        type: "skill",
        className: [replayIds.includes(s.id)?"change-focus":"",studioRoles.has(s.id)?`studio-${studioRoles.get(s.id)}`:""].filter(Boolean).join(" ") || undefined,
        position: positionFor(s),
        data: {
          skill: s,
          state: stateFor(s),
          active: s.id === selected.id,
          currentPosition: cloud && s.id === currentSkill?.id,
          positionKnown: Boolean(learnerState?.position.node_id),
          vertical: layout === "tree",
          density,
          arrival: arrivals[s.id],
          onSelect: select,
          motion: rendering.motion,
          editing: editingLayout,
          footprint: footprintsById.get(s.id),
          footprintMatch: footprintsById.has(s.id) ? matchesFootprint(footprintsById.get(s.id)!,footprintFilter) : undefined,
          onFootprint: openFootprint,
          blindSpot:blindById.get(s.id),
          blindMatch:blindById.has(s.id)?blindFilter==="all"||blindById.get(s.id)?.status===blindFilter:undefined,
          onBlindSpot:openBlindNode,
        },
        selected: s.id === selected.id,
        draggable: layout === "map" && editingLayout,
        ...skillNodeSize,
        handles:initialHandles(layout==="tree"),
        // Controlled-node updates must retain real DOM measurements, otherwise
        // React Flow clears cached handles even when the node has not resized.
        measured: nodeMeasurements[s.id],
      })),
    [
      visible,
      positionFor,
      stateFor,
      selected.id,
      currentSkill,
      learnerState?.position.node_id,
      layout,
      editingLayout,
      density,
      arrivals,
      select,
      rendering.motion,
      replayIds,
      studioRoles,
      blindById,blindFilter,openBlindNode,
      footprintsById,footprintFilter,openFootprint,
      nodeMeasurements,
    ],
  );
  const skillById = useMemo(() => new globalThis.Map(goal.skills.map(n => [n.id, n])), [goal.skills]);
  const edges = useMemo<Edge[]>(
    () =>
      goal.links
        .filter((l) => visibleIds.has(l.source) && visibleIds.has(l.target))
        .map((l) => ({
          id: l.id,
          source: l.source,
          target: l.target,
          ...(() => {
            const source = skillById.get(l.source);
            const target = skillById.get(l.target);
            if (!source || !target) return {};
            const a = positionFor(source), b = positionFor(target);
            const dx = b.x - a.x, dy = b.y - a.y;
            const side = Math.abs(dx) > Math.abs(dy) ? (dx >= 0 ? "right" : "left") : (dy >= 0 ? "bottom" : "top");
            const opposite = {right:"left",left:"right",bottom:"top",top:"bottom"}[side];
            return {sourceHandle:`source-${side}`,targetHandle:`target-${opposite}`};
          })(),
          type: "luminous",
          data: {
            active: l.source === selected.id || l.target === selected.id,
            motion: rendering.motion,
            arrival: arrivals[l.source] !== undefined || arrivals[l.target] !== undefined,
          },
          style: {
            stroke: colors[l.relation],
            strokeWidth: l.relation === "prerequisite" ? 2 : 1.5,
            strokeDasharray:
              l.requirement === "optional"
                ? "10 5"
                : l.relation === "composition"
                  ? "4 6"
                  : l.relation === "application"
                    ? "10 5"
                    : undefined,
          },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: colors[l.relation],
            width: 14,
            height: 14,
          },
          label:
            detailVisible &&
            (l.source === selected.id ||
              l.target === selected.id ||
              allRelationsVisible)
              ? l.relation === "prerequisite"
                ? linkLabels.get(l.id)
                : relationLabels[l.relation]
              : undefined,
          labelStyle: {
            fill: themeDefinition.edgeLabel.text,
            fontSize: 12,
          },
          labelBgStyle: {
            fill: themeDefinition.edgeLabel.background,
            fillOpacity: 0.9,
          },
          labelBgPadding: [6, 4],
          labelBgBorderRadius: 4,
        })),
    [
      skillById,
      goal.links,
      positionFor,
      visibleIds,
      selected.id,
      detailVisible,
      allRelationsVisible,
      theme,
      rendering.motion,
      arrivals,
      linkLabels,
    ],
  );
  const currentFitNodes = useRef(nodes);
  currentFitNodes.current = nodes;
  const fitCurrentCanvas = useCallback((options: {padding: number; maxZoom?: number; duration?: number}) => {
    const surface = mapRegion.current?.querySelector<HTMLElement>(':scope > .react-flow');
    if (!surface?.clientWidth || !surface.clientHeight || !currentFitNodes.current.length) return Promise.resolve(false);
    const viewport = getViewportForBounds(getNodesBounds(currentFitNodes.current), surface.clientWidth,
      surface.clientHeight, 0.25, options.maxZoom ?? 1.7, options.padding);
    return flow.setViewport(viewport, {duration: options.duration ?? 0});
  }, [flow]);
  const wasChatOpen = useRef(chatOpen);
  const previousSplitWidth = useRef(agentSplit.width);
  const mapFitKey = `${goal.id}:${viewEpoch}:${layout}:${nodes.map(n => n.id).join(',')}`;
  const previousMapFitKey = useRef(mapFitKey);
  const previousFitCount=useRef(nodes.length);
  useEffect(() => {
    const paneChanged = wasChatOpen.current !== chatOpen || previousSplitWidth.current !== agentSplit.width;
    const unsavedMapChanged = cloud && (!cloudView || cloudView.view_version === 0) && previousMapFitKey.current !== mapFitKey;
    const initialMapExpanded=cloud && previousFitCount.current<=1 && nodes.length>1;
    previousFitCount.current=nodes.length;
    wasChatOpen.current = chatOpen;
    previousSplitWidth.current = agentSplit.width;
    previousMapFitKey.current = mapFitKey;
    if (!paneChanged && !unsavedMapChanged && !initialMapExpanded) return;
    if (tab !== "map" || asList) return;
    if (focusIntent.current?.goalId === goal.id) return;
    fittingTheme.current = true;
    geometryGuardUntil.current = Date.now() + 600;
    const fitTicket = ++autoFitEpoch.current;
    const fitTimer = setTimeout(() => {
      if (fitTicket !== autoFitEpoch.current) return;
      void fitCurrentCanvas({
        padding: 0.18,
        maxZoom: 0.8,
        duration: rendering.motion ? 180 : 0,
      });
    }, 60);
    const release = setTimeout(() => {
      if (fitTicket === autoFitEpoch.current) fittingTheme.current = false;
    }, 350);
    return () => {
      clearTimeout(fitTimer);
      clearTimeout(release);
      fittingTheme.current = false;
    };
  }, [chatOpen, agentSplit.width, cloud, cloudView?.view_version, mapFitKey, tab, asList, fitCurrentCanvas, rendering.motion]);
  const focusPoint=positionFor(selected);
  useEffect(()=>{
    const intent=focusIntent.current;
    if(!intent || intent.goalId!==goal.id || intent.nodeId!==selected.id || tab!=="map" || asList || editingLayout)return;
    if(chatOpen && innerWidth<=760)return;
    const ticket=++autoFitEpoch.current;
    fittingTheme.current=true;
    geometryGuardUntil.current=Date.now()+900;
    let first=0,second=0;
    const finish=()=>{
      if(ticket!==autoFitEpoch.current)return;
      fittingTheme.current=false;geometryGuardUntil.current=0;
      updateViewport(null,flow.getViewport());
    };
    first=requestAnimationFrame(()=>{
      second=requestAnimationFrame(()=>{
        if(ticket!==autoFitEpoch.current)return;
        const surface=mapRegion.current?.querySelector<HTMLElement>(":scope > .react-flow");
        const node=surface?.querySelector<HTMLElement>(`.react-flow__node[data-id="${CSS.escape(intent.nodeId)}"]`);
        const orb=node?.querySelector<HTMLElement>(".node-orb");
        const internal=flow.getInternalNode(intent.nodeId);
        if(!surface || !internal){finish();return;}
        const offset=node&&orb?orbOffset(node,orb):{x:90,y:selected.kind==="goal"?44:28};
        const rect=visibleMapRect(surface,Array.from(document.querySelectorAll<HTMLElement>(".detail-panel,.agent-pane")));
        if(rect.width<80 || rect.height<60){finish();return;}
        const position=internal.internals.positionAbsolute,viewport=flow.getViewport();
        const next={x:rect.x-(position.x+offset.x)*viewport.zoom,y:rect.y-(position.y+offset.y)*viewport.zoom,zoom:viewport.zoom};
        const resizing=Boolean(document.querySelector('.agent-resizer[data-resizing="true"]'));
        void flow.setViewport(next,{duration:rendering.motion&&!resizing?620:0,ease:focusEase,interpolate:"linear"}).then(finish,finish);
      });
    });
    return ()=>{
      cancelAnimationFrame(first);cancelAnimationFrame(second);
      if(ticket===autoFitEpoch.current){autoFitEpoch.current++;fittingTheme.current=false;geometryGuardUntil.current=0;}
    };
  },[selectionRevision,selected.id,goal.id,tab,asList,layout,theme,chatOpen,rightOpen,agentSplit.width,editingLayout,
    focusPoint.x,focusPoint.y,nodeMeasurements[selected.id]?.height,rendering.motion,flow]);
  const recordHistory = (text: string, goalId = goal.id) =>
    !cloud &&
    setWorkspace((w) => ({
      ...w,
      history: [
        { id: uid(), goalId, text, at: new Date().toISOString() },
        ...w.history,
      ],
    }));
  const notify = (text: string) => setToast(text);
  const switchGoal = (id: string) => {
    if (busy) {
      notify("请等待当前模拟任务结束。");
      return;
    }
    if (cloud) {
      account.selectGoal(id);
      setTab("map");
      return;
    }
    setWorkspace((w) => ({ ...w, activeGoalId: id }));
    setTab("map");
  };
  const requestExpansion = async () => {
    if (busy) return;
    if (!selected.id) return;
    if (cloud) {
      if (assistant.status.agent_mode) {
        setChatOpen(true);
        await assistant.send(`继续细分${selected.title}，按我的目标补充合适的知识点和例子。`).then(() => account.sync());
        return;
      }
      await account.queue("expand", selected.id);
      return;
    }
    setJob("正在梳理局部知识点…");
    try {
      const p = await proposeExpansion(goal, selected, scenario);
      if (activeGoal.current === p.goalId) setProposal(p);
    } catch (e) {
      notify((e as Error).message);
    } finally {
      setJob("");
    }
  };
  const handleAccept = () => {
    if (cloud) return;
    if (!proposal) return;
    try {
      setWorkspace(acceptProposal(workspace, proposal));
      setProposal(null);
      if (!rendering.economy) setShowDetails(true);
      if (proposal.type === "expand") {
        setArrivals(
          Object.fromEntries(proposal.skills.map((s, index) => [s.id, index])),
        );
        const focusIds = [
          { id: selected.id },
          ...proposal.skills.map((s) => ({ id: s.id })),
        ];
        setTimeout(() => {
          if (activeGoal.current === proposal.goalId)
            void flow.fitView({
              nodes: focusIds,
              padding: 0.25,
              duration,
              maxZoom: 1,
            });
        }, 80);
      }
      notify(
        proposal.type === "rollback"
          ? "已回退图结构，学习记录全部保留。"
          : "变更已接受，原有学习记录保持不变。",
      );
    } catch (e) {
      notify((e as Error).message);
    }
  };
  const reject = () => {
    if (!proposal) return;
    recordHistory(`${proposal.title} · 用户拒绝，正式图未改变`);
    setProposal(null);
    notify("已拒绝候选，图与学习记录没有变化。");
  };
  const recordReport = () => {
    if (!selected.id || busy) return;
    if (cloud && assistant.status.agent_mode) {
      setChatOpen(true);
        void assistant.send(`我已经学过「${selected.title}」，请和我聊聊具体学到了什么，帮我记住实际情况。`);
      return;
    }
    const scope = selected.scopeDetails ?? {
      capability_id: null,
      coverage: selected.scope.split("、").filter(Boolean),
      depth: "unspecified" as const,
      context: "本地演示",
    };
    setReportTarget({
      goalId: goal.id,
      nodeId: selected.id,
      title: selected.title,
      scope,
      choices: [...new Set(scope.coverage)],
    });
  };
  const correctReport = (event: LearnerEvent) => {
    if (
      busy ||
      event.type !== "self-report" ||
      !activeEvents.some((e) => e.id === event.id)
    )
      return;
    const scope = event.scopeDetails ?? {
      capability_id: null,
      coverage: event.scope.split("、").filter(Boolean),
      depth: "unspecified" as const,
      context: "本地演示",
    };
    const current = workspace.goals
      .find((g) => g.id === event.goalId)
      ?.skills.find((n) => n.id === event.nodeId)?.scopeDetails;
    const compatible =
      current &&
      current.capability_id === scope.capability_id &&
      current.depth === scope.depth &&
      current.context === scope.context;
    setReportTarget({
      goalId: event.goalId,
      nodeId: event.nodeId || null,
      title: event.title,
      scope,
      choices: [
        ...new Set([
          ...scope.coverage,
          ...(compatible ? current.coverage : []),
        ]),
      ],
      oldId: event.id,
      note: event.note,
      at: event.at,
    });
  };
  const question = checkFor(selected);
  const submitAnswer = () => {
    if (cloud) return;
    if (answer === null || checked) return;
    const result = answer === question.correct;
    setWorkspace((w) => ({
      ...w,
      events: [
        ...w.events,
        {
          id: uid(),
          goalId: goal.id,
          nodeId: selected.id,
          title: selected.title,
          scope: selected.scope,
          type: "check",
          result,
          coverage: question.coverage,
          note: `模拟检查：${question.question}；${result ? "本题答对" : "本题答错"}，只覆盖本题；评分规则 prototype-v1`,
          at: new Date().toISOString(),
        },
      ],
    }));
    setChecked(true);
  };
  const startCheck = () => {
    setPracticeActivity("exercise");
    if (cloud) {
      if (assistant.status.agent_mode) {
        assistant.dismissError();
        setModal("agent-check");
        return;
      }
      setModal("rule-check");
      return;
    }
    setAnswer(null);
    setChecked(false);
    setModal("check");
  };
  const create = async () => {
    if (!input.title.trim()) return;
    if (cloud) {
      if (busy || !account.session?.user) {
        setAccountOpen(true);
        return;
      }
      const topics = (text = "") => [
        ...new Set(
          text
            .split(/[\n，,、]/)
            .map((t) => t.trim())
            .filter(Boolean),
        ),
      ];
      const spec: GoalInput = {
        title: input.title.trim(),
        domain: input.domain.trim(),
        purpose: input.purpose.trim() || "暂未说明",
        current_level: input.level.trim() || "暂不确定",
        boundary: {
          included_topics: topics(input.included),
          excluded_topics: topics(input.excluded),
          target_depth: input.depth ?? "unspecified",
          notes: input.boundary,
        },
        explanation_preference: style,
      };
      const ok =
        modal === "edit"
          ? await account.revise(spec)
          : await account.create(spec);
      if (ok) {
        setModal(null);
        setNewStep(0);
        setTab("map");
      }
      return;
    }
    if (modal === "edit") {
      setWorkspace((w) => ({
        ...w,
        goals: w.goals.map((g) =>
          g.id === goal.id
            ? {
                ...g,
                purpose: input.purpose,
                level: input.level,
                boundary: input.boundary,
                domain: input.domain,
              }
            : g,
        ),
        history: [
          {
            id: uid(),
            goalId: goal.id,
            text: "修改能力起点与学习边界；现有图与学习事件保留，路线待重新评估",
            at: new Date().toISOString(),
          },
          ...w.history,
        ],
      }));
      setModal(null);
      notify(
        "学习边界已保存，现有图和证据保留。真实路线重规划将在接入算法后实现。",
      );
      return;
    }
    setJob("正在生成演示路线…");
    try {
      const next = await generateGoal(input, scenario);
      setWorkspace((w) => ({
        ...w,
        goals: [...w.goals, next],
        activeGoalId: next.id,
        history: [
          {
            id: uid(),
            goalId: next.id,
            text: "确认边界并创建模拟图",
            at: new Date().toISOString(),
          },
          ...w.history,
        ],
      }));
      setModal(null);
      setNewStep(0);
      setTab("map");
      notify("演示地图已创建。");
    } catch (e) {
      notify((e as Error).message);
    } finally {
      setJob("");
    }
  };
  const addManual = () => {
    if (cloud) {
      if (!selected.id || busy || !manual.trim()) return;
      void account.queue("manual", selected.id, manual.trim())?.then((ok) => {
        if (ok) {
          setModal(null);
          setManual("");
        }
      });
      return;
    }
    const titles = manual
      .split(/[\n，,]/)
      .map((t) => t.trim())
      .filter(Boolean);
    if (!titles.length) return;
    setProposal(
      makeExpansion(goal, selected, [...new Set(titles)].slice(0, 6)),
    );
    setModal(null);
    setManual("");
  };
  const rollback = () => {
    if (cloud) {
      if (assistant.status.agent_mode) {
        setChatOpen(true);
        void assistant.send("撤销上一轮地图修改，恢复之前的结构，保留学习记录。").then(() => account.sync());
        return;
      }
      const target = account.tree?.versions
        .filter((v) => v.graph_version < goal.version)
        .sort((a, b) => b.graph_version - a.graph_version)[0];
      if (!target) {
        notify("还没有可回退的账号图版本。");
        return;
      }
      void account.queue(
        "rollback",
        null,
        "恢复历史图结构，保留学习记录",
        target.graph_version,
      );
      return;
    }
    const target = goal.snapshots.at(-2);
    if (!target) {
      notify("当前只有初始图，还没有可回退的版本。");
      return;
    }
    setProposal({
      id: uid(),
      goalId: goal.id,
      baseVersion: goal.version,
      type: "rollback",
      title: `回退到 v${target.version} 的图结构`,
      targetVersion: target.version,
      skills: [],
      links: [],
      reason:
        "只恢复历史结构，所有自述与检查事件保留。历史中已移除节点的证据仍可查询。",
    });
  };
  const merge = async (other: Goal) => {
    if (cloud) {
      const ok = await account.mergeGoal(other.id);
      if (ok) { setModal(null); void learning.refresh(); }
      return;
    }
    const existingTitles = new Set(goal.skills.map((s) => s.title));
    const skills = other.skills
      .filter((s) => !existingTitles.has(s.title))
      .map((s, i) => ({
        ...s,
        position: { x: s.position.x, y: s.position.y + 950 + (i % 2) * 20 },
      }));
    const allowed = new Set([...goal.skills, ...skills].map((s) => s.id));
    const mapping = new globalThis.Map(
      other.skills.map((s) => [
        s.id,
        goal.skills.find((n) => n.title === s.title)?.id ?? s.id,
      ]),
    );
    const links = other.links
      .map((l) => ({
        ...l,
        id: uid(),
        source: mapping.get(l.source)!,
        target: mapping.get(l.target)!,
      }))
      .filter(
        (l) =>
          l.source !== l.target &&
          allowed.has(l.source) &&
          allowed.has(l.target) &&
          !goal.links.some(
            (a) =>
              a.source === l.source &&
              a.target === l.target &&
              a.relation === l.relation,
          ),
      );
    setProposal({
      id: uid(),
      goalId: goal.id,
      baseVersion: goal.version,
      type: "merge",
      title: `合并「${other.title}」到当前树`,
      skills,
      links,
      reason:
        "仅相同领域可选。演示按精确标题对齐，真实等价／范围映射必须由 B 校验；原树和学习事件保留。",
    });
    setModal(null);
  };
  const focusSelected = () => {
    if (!selected.id) return;
    if (!rendering.economy) setShowDetails(true);
    setQuery("");
    select(selected.id);
  };
  const moveCanvas = (action: () => Promise<boolean>) => {
    focusIntent.current=null;
    autoFitEpoch.current++;
    geometryGuardUntil.current = 0;
    fittingTheme.current = false;
    void action();
  };
  const fit = () => {
    moveCanvas(() => fitCurrentCanvas({ padding: 0.2, duration }));
  };
  const updateViewport = (_: unknown, v: Viewport) => {
    setZoom(v.zoom);
    if (cloud) {
      if (fittingTheme.current || Date.now() < geometryGuardUntil.current) return;
      setCloudView((current) =>
        current ? { ...current, viewport: v } : current,
      );
      setViewDirty(true);
      return;
    }
    if (fittingTheme.current) return;
    if (layout === "tree") { updateThemeView({viewport:v});return; }
    if (separateView) {
      updateThemeView({ viewport: v });
      return;
    }
    setWorkspace((w) => ({
      ...w,
      goals: w.goals.map((g) =>
        g.id === goal.id ? { ...g, viewport: v, viewStyle: "water-v1" } : g,
      ),
    }));
  };
  const viewSaveKey = cloud ? `${account.session?.user?.user_id}:${goal.id}:${account.restore}` : "";
  const changeLayout=(next:"map"|"tree")=>{
    if(next===layout)return;
    if(cloud && cloudView){
      const cached=cloudView.layouts?.[next];
      setCloudView(current=>current ? {...current,layout:next,positions:cached?.positions ?? [],
        viewport:cached?.viewport ?? {x:0,y:0,zoom:.65},layouts:{...current.layouts,[current.layout]:{positions:current.positions,viewport:current.viewport}}} : current);
      setViewDirty(true);
      if(!cached)requestAnimationFrame(()=>requestAnimationFrame(()=>void flow.fitView({padding:.18,maxZoom:.8,duration:0})));
    }
    setLayout(next);setTab("map");
  };
  const viewPayload = cloudView && account.tree ? {
    ...cloudView, layout, focused_node_id: selected.id || null,
    positions: (cloudView.layout === layout ? cloudView.positions : cloudView.layouts?.[layout]?.positions ?? []).filter(p => goal.skills.some(n => n.id === p.node_id)),
    layouts:Object.fromEntries(Object.entries({...cloudView.layouts,[cloudView.layout]:{positions:cloudView.positions,viewport:cloudView.viewport}}).map(([name,state])=>[name,{...state,positions:state.positions.filter(p=>goal.skills.some(n=>n.id===p.node_id))}])),
  } : null;
  const viewSignature = viewPayload ? JSON.stringify({...viewPayload, view_version: 0}) : "";
  const latestViewSave = useRef({key:viewSaveKey, signature:viewSignature, state:viewPayload});
  latestViewSave.current = {key:viewSaveKey, signature:viewSignature, state:viewPayload};
  useEffect(() => {
    if (!cloud || !viewDirty || !viewPayload || viewSaveInFlight.current) return;
    if (viewSaveAttempts.current.key !== viewSaveKey || viewSaveAttempts.current.signature !== viewSignature)
      viewSaveAttempts.current = {key:viewSaveKey, signature:viewSignature, count:0};
    if (viewSaveAttempts.current.count >= 3) return;
    const timer = window.setTimeout(async () => {
      if (latestViewSave.current.key !== viewSaveKey || !latestViewSave.current.state) return;
      viewSaveInFlight.current = true;
      viewSaveAttempts.current.count++;
      const signature = latestViewSave.current.signature, state = latestViewSave.current.state;
      try {
        const saved = await account.saveViewAutomatically(goal.id, state);
        if (saved && latestViewSave.current.key === viewSaveKey) {
          setCloudView(current => current ? {...current, view_version:saved.view_version,
            ...(latestViewSave.current.signature === signature ? {layout:saved.layout,positions:saved.positions,viewport:saved.viewport,layouts:saved.layouts} : {})} : current);
          if (latestViewSave.current.signature === signature) setViewDirty(false);
        }
      } catch {
        if (latestViewSave.current.key === viewSaveKey && viewSaveAttempts.current.count === 3)
          notify("视图暂未同步，连接恢复后会继续保存。");
      } finally {
        viewSaveInFlight.current = false;
        setViewSaveTick(value => value + 1);
      }
    }, viewSaveAttempts.current.count ? 3000 : 650);
    return () => window.clearTimeout(timer);
  // Serialize changes and only clear the exact revision that was saved.
  }, [cloud, viewDirty, viewSaveKey, viewSignature, viewSaveTick, account.saveViewAutomatically]);
  useEffect(() => {
    const retry = () => { viewSaveAttempts.current.count = 0; setViewSaveTick(value => value + 1); };
    window.addEventListener("online", retry);
    return () => window.removeEventListener("online", retry);
  }, []);
  const exportCurrent = (format: "json" | "markdown") => {
    if (!cloud) {
      exportFile(workspace, format);
      return;
    }
    const tree = account.tree;
    if (!tree) {
      notify("请先创建账号学习目标。");
      return;
    }
    if (account.busy || account.error || !account.session?.user)
      throw new Error("请先刷新账号数据，再导出。");
    if (
      includeExportEvents &&
      includeExportPractices &&
      (practices.busy || practices.error)
    )
      throw new Error("请等待练习历史加载完成，再导出。");
    const data = buildAccountExport(tree, account.events, {
      includeEvents: includeExportEvents,
      viewDirty,
      practices:
        includeExportEvents && includeExportPractices
          ? practices.items
          : undefined,
    });
    const text =
      format === "json"
        ? JSON.stringify(data, null, 2)
        : accountExportMarkdown(data);
    const url = URL.createObjectURL(
      new Blob([text], {
        type:
          format === "json"
            ? "application/json"
            : "text/markdown;charset=utf-8",
      }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = `zhituvia-account-${goal.id}.${format === "json" ? "json" : "md"}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  if (serverOpen)
    return (
      <ServerWorkspace
        onClose={() => {
          setServerOpen(false);
          void account.open();
        }}
      />
    );
  return (
    <div
      className={`app water-theme ${skin}-theme ${atlasLayout ? "atlas-layout" : ""} ${navExpanded ? "nav-expanded" : ""} ${reduced ? "reduced-motion" : ""} ${chatOpen ? "agent-open" : ""} ${rendering.economy ? "map-economy" : ""} ${rendering.motion ? "" : "map-still"}`}
      style={{ "--agent-width": `${agentSplit.width}px` } as CSSProperties}
      data-agent={chatOpen}
      data-view={tab}
      data-list={asList}
      data-details={rightOpen && !chatOpen}
      data-storage={cloud ? "account" : "guest"}
      data-map-quality={rendering.economy ? "economy" : "full"}
      data-map-editing={editingLayout}
      data-layout={layout}
    >
      <HoverTooltip reduced={reduced} />
      <ThemeSwitcher />
      {agentWorkbenchOpen && cloud && <AgentWorkbench key={`${account.session?.user?.user_id}:${goal.id}`} goalId={workspace.goals.length ? goal.id : null} nodeId={workspace.goals.length ? selected.id : null}
        onClose={()=>setAgentWorkbenchOpen(false)} onChanged={()=>void refreshAccountLearning()}/>}
      {evidenceOpen && cloud && <EvidenceWorkspace key={`${account.session?.user?.user_id}:${goal.id}:${selected.id}`}
        trees={account.trees} goalId={account.tree?.goal.goal_id??""} nodeId={selected.id}
        scope={account.tree?.graph?.nodes.find(n=>n.node_id===selected.id)?.scope??null}
        onClose={()=>setEvidenceOpen(false)} onChanged={()=>void refreshAccountLearning()}/>}
      {atlasLayout && (
        <GameChrome
          goal={goal}
          goals={workspace.goals}
          tab={tab}
          busy={busy}
          next={nextSkill}
          reviews={cloud ? learning.reviewPlan?.items.filter(item=>item.due)
            .map(item=>goal.skills.find(skill=>skill.id===item.node_id)).filter((skill):skill is Skill=>Boolean(skill))
            .slice(0,3).map(skill=>({id:skill.id,title:skill.title})) : undefined}
          onReview={id=>{select(id);setTab("map");setRightOpen(true);setShowDetails(true);
            assistant.dismissError();setModal(assistant.status.agent_mode ? "agent-check" : "rule-check");}}
          onTab={setTab}
          onGoal={switchGoal}
          onNew={() => {
            if (cloud && !account.session?.user) {
              setAccountOpen(true);
              void account.open();
              return;
            }
            setNewStep(0);
            setInput({
              title: "",
              purpose: "",
              level: "",
              boundary: "",
              domain: "自定义领域",
            });
            setModal("new");
          }}
          onAccount={() => {
            setAccountOpen(true);
            void account.open();
          }}
          onSettings={() => setModal("settings")}
          onDeleteGoal={id => setDeletingGoal(workspace.goals.find(g => g.id === id) ?? null)}
          onChat={() => {
            setTab("map"); setChatOpen(true);
            setRightOpen(true);
          }}
          onNext={() => {
            const next = nextSkill;
            if (next) {
              if (!rendering.economy) setShowDetails(true);
              select(next.id);
              setTab("map");
            }
          }}
        />
      )}
      <aside className="sidebar">
        <button
          className="rail-toggle icon-button"
          aria-label={navExpanded ? "收起导航" : "展开导航"}
          aria-expanded={navExpanded}
          onClick={() => setNavExpanded((v) => !v)}
        >
          <PanelLeftOpen size={20} />
        </button>
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            setTab("map");
          }}
        >
          <span className="brand-icon">
            <Network size={23} />
          </span>
          <span>
            {BRAND.name}<small>{BRAND.tagline}</small>
          </span>
        </a>
        <button
          className="new-goal"
          aria-label="创建学习目标"
          data-tooltip={navExpanded ? undefined : "创建学习目标"}
          onClick={() => {
            setNewStep(0);
            setInput({
              title: "",
              purpose: "",
              level: "",
              boundary: "",
              domain: "自定义领域",
            });
            setModal("new");
          }}
          disabled={busy}
        >
          <Plus size={18} />
          <span className="new-goal-label">创建学习目标</span>
        </button>
        <div className="nav-label">我的工作台</div>
        <nav aria-label="工作台导航">
          {(
            [
              { id: "map", icon: Map, label: "技能地图" },
              { id: "memory", icon: Fingerprint, label: "个人记忆" },
              { id: "history", icon: HistoryIcon, label: "对话管理" },
            ] as const
          ).map((n) => (
            <button
              key={n.id}
              className={`nav-item ${tab === n.id ? "active" : ""}`}
              aria-label={n.label}
              data-tooltip={navExpanded ? undefined : n.label}
              onClick={() => setTab(n.id)}
            >
              <n.icon size={18} />
              <span>{n.label}</span>
              {n.id === "map" && <span className="nav-dot" />}
            </button>
          ))}
          <button
            className="nav-item"
            aria-label="账号空间"
            data-tooltip={navExpanded ? undefined : "账号空间"}
            onClick={() => {
              setAccountOpen(true);
              void account.open();
            }}
          >
            <Fingerprint size={18} />
            <span>账号空间</span>
          </button>
        </nav>
        <div className="goal-heading">
          <span className="nav-label">我的领域树</span>
          <span>{workspace.goals.length}</span>
        </div>
        <div className="goal-list">
          {workspace.goals.map((g, i) => (
            <button
              key={g.id}
              disabled={busy}
              className={`goal-item ${goal.id === g.id ? "active" : ""}`}
              aria-label={`${g.title} ${g.domain} · ${g.skills.length} 个节点`}
              data-tooltip={navExpanded ? undefined : g.title}
              onClick={() => switchGoal(g.id)}
            >
              <span className={`goal-marker color-${i % 3}`}>
                <GitBranch size={16} />
              </span>
              <span>
                <strong>{g.title}</strong>
                <small>
                  {g.domain} · {g.skills.length} 个节点
                </small>
              </span>
              {goal.id === g.id && <ChevronRight size={15} />}
            </button>
          ))}
        </div>
        <div className="sidebar-bottom">
          <div className="local-notice">
            <span className="live-dot" />
            {cloud ? "账号工作台" : "本地交互原型"}
            <small>
              {cloud
                ? "已连接"
                : assistant.mode === "live"
                  ? "地图保存在此浏览器 · 图文答疑已启用"
                  : "地图保存在此浏览器 · 本地答疑为模拟"}
            </small>
          </div>
          <button
            className="profile"
            aria-label="显示设置"
            data-tooltip={navExpanded ? undefined : "显示设置"}
            onClick={() => setModal("settings")}
          >
            <span className="avatar">S</span>
            <span>
              <strong>
                {cloud
                  ? (account.session?.user?.username ?? "请登录")
                  : "学习者"}
              </strong>
              <small>{cloud ? "账号身份" : "本地演示身份"}</small>
            </span>
            <Settings2 size={17} />
          </button>
        </div>
      </aside>
      <main className="workspace">
        <div className="prototype-indicator">
          {cloud
            ? "账号空间"
            : assistant.mode === "live"
              ? "本地示例地图 · AI 答疑"
              : "本地原型 · 模拟 AI"}
          {!cloud && !saved && (
            <span className="error">未保存，请导出备份</span>
          )}
        </div>
        <header className="topbar">
          <div className="breadcrumb">
            我的空间
            <ChevronRight size={13} />
            <span>{goal.domain}</span>
          </div>
          <div className="top-actions">
            <span className={`saved ${!saved ? "error" : ""}`}>
              <span className="live-dot" />
              {cloud
                ? viewDirty
                  ? "正在同步"
                  : "账号数据"
                : saved
                  ? "已保存到此浏览器"
                  : "存储失败，请导出备份"}
            </span>
            <button
              className="icon-button"
              aria-label="原型说明与设置"
              onClick={() => setModal("settings")}
            >
              <CircleHelp size={18} />
            </button>
            <span className="small-avatar">S</span>
          </div>
        </header>
        <section className="goal-toolbar">
          <div>
            <div className="title-line">
              <span className="tag">{goal.domain}</span>
              <span className="version">图版本 v{goal.version}</span>
            </div>
            <h1>{goal.title}</h1>
            <p>
              {goal.purpose || "按你的目标探索学习路径"}
              <span className="separator">/</span>
              {reported} 个节点有学习证据
            </p>
          </div>
          <div className="toolbar-actions">
            <button className="secondary" onClick={() => setModal("export")}>
              <Download size={15} />
              导出
            </button>
            <button
              className="primary"
              onClick={() => {
                setChatOpen(true);
                setRightOpen(true);
              }}
            >
              <Sparkles size={16} />与 AI 一起规划
            </button>
          </div>
        </section>
        <section className="viewbar">
          <div className="view-tabs">
            <button
              className={layout === "map" ? "selected" : ""}
              onClick={() => {
                changeLayout("map");
              }}
            >
              <Compass size={15} />
              探索地图
            </button>
            <button
              className={layout === "tree" ? "selected" : ""}
              onClick={() => {
                changeLayout("tree");
              }}
            >
              <GitBranch size={15} />
              层级结构
            </button>
          </div>
          {cloud && goal.skills.length > 0 && tab === "map" && <LearnerPosition state={learnerState} title={currentSkill?.title} busy={assistant.busy}
            onLocate={() => { if (currentSkill) { setQuery(""); select(currentSkill.id); } }}
            onExplore={() => {
              setChatOpen(true);
              void assistant.send("结合你已经记住的基础和我的学习目标，继续了解我的实际能力、做过的任务和困难，一次问一个最关键的问题，并更新我的学习位置。");
            }}/>
          }
          <div className="view-options">
            {layout === "map" && <button className={`text-button map-edit-toggle ${editingLayout ? "on" : ""}`}
              aria-label={editingLayout ? "完成布局调整" : "调整节点布局"}
              aria-pressed={editingLayout} disabled={!goal.skills.length}
              onClick={() => setEditingLayout(v => !v)}>
              <Move size={15} />{editingLayout ? "完成调整" : "调整布局"}
            </button>}
            <button
              className={showDetails ? "text-button on" : "text-button"}
              onClick={() => setShowDetails((v) => !v)}
            >
              <Layers3 size={15} />
              {showDetails
                ? "收起知识点"
                : rendering.economy
                  ? "显示全部知识点"
                  : "显示知识点"}
            </button>
            <button
              className="icon-button"
              aria-label="打开节点列表"
              onClick={() => {
                setAsList((v) => !v);
                setTab("map");
              }}
            >
              <List size={18} />
            </button>
            <button
              className="icon-button"
              aria-label="模拟状态设置"
              onClick={() => setModal("settings")}
            >
              <SlidersHorizontal size={17} />
            </button>
          </div>
        </section>
        <div className="content-layout">
          <section ref={mapRegion} className="map-region" aria-label="学习工作区">
            {cloud && tab==="map" && <div className="map-status-tools">
              {!!goal.skills.length && <details className="map-learning-tools"><summary><Compass size={14}/>学习探索</summary><div>
                <button aria-label="打开学习路线沙盘" onClick={()=>{setStudioMode("sandbox");setInsightMode(null);setBlindMap(false);setReplayOpen(false);setFootprintsOpen(false);setFootprintNode(null);setEditingLayout(false);setRightOpen(false);}}><Compass size={14}/>路线沙盘</button>
                <button aria-label="打开目标冲刺" onClick={()=>{setStudioMode("sprint");setInsightMode(null);setBlindMap(false);setReplayOpen(false);setFootprintsOpen(false);setFootprintNode(null);setEditingLayout(false);setRightOpen(false);}}><Flag size={14}/>目标冲刺</button>
                <button aria-label="打开能力盲区地图" onClick={()=>{setInsightMode("blind");setStudioMode(null);setStudioMap(false);setFootprintsOpen(false);setFootprintNode(null);setReplayOpen(false);setEditingLayout(false);setRightOpen(false);}}><Radar size={14}/>能力盲区</button>
                <button aria-label="打开多目标知识桥" onClick={()=>{setInsightMode("bridges");setBlindMap(false);setStudioMode(null);setStudioMap(false);setFootprintsOpen(false);setFootprintNode(null);setReplayOpen(false);setRightOpen(false);}}><GitCompareArrows size={14}/>知识桥</button>
              </div></details>}
              {mapSync.pending && <button onClick={mapSync.refresh}>正在同步地图 · 刷新</button>}
              {!chatOpen && account.error && !mapSync.pending && <button onClick={()=>setChatOpen(true)}>查看消息 <MessageSquare size={14}/></button>}
              {!!goal.skills.length && <button aria-label="查看学习足迹" aria-pressed={footprintsOpen} onClick={()=>{setStudioMap(false);setBlindMap(false);setInsightMode(null);setFootprintsOpen(v=>!v);setFootprintNode(null);setReplayOpen(false);setReplayIds([]);setEditingLayout(false);setRightOpen(false);}}><Footprints size={14}/>学习足迹</button>}
              {replayPatches.length>0 && <button aria-label="查看路径变化" onClick={()=>{setStudioMap(false);setBlindMap(false);setInsightMode(null);setReplayOpen(v=>!v);setFootprintsOpen(false);setFootprintNode(null);}}><GitBranch size={14}/>路径变化</button>}
            </div>}
            {cloud && studioMap && studio.preview && tab==="map" && <StudioMapPreview value={studio.preview}
              onOpen={()=>setStudioMode("sandbox")} onClose={()=>{setStudioMap(false);studio.clearPreview();}}/>}
            {cloud && blindMap && insights.blind && tab==="map" && <BlindSpotLayer value={insights.blind} filter={blindFilter} onFilter={setBlindFilter}
              onOpen={()=>setInsightMode("blind")} onClose={()=>{setBlindMap(false);setInsightMode(null);}}/>}
            {cloud && footprintsOpen && tab==="map" && <FootprintLayer nodes={footprints.value?.nodes ?? []} loading={footprints.loading} error={footprints.error}
              filter={footprintFilter} onFilter={setFootprintFilter} onRefresh={footprints.refresh} onClose={()=>{setFootprintsOpen(false);setFootprintNode(null);}}/>}
            {cloud && footprintsOpen && footprintNode && <FootprintHistory title={goal.skills.find(n=>n.id===footprintNode)?.title ?? "知识点"}
              value={footprints.value} loading={footprints.loading} error={footprints.error} onMore={()=>void footprints.more()}
              onRefresh={footprints.refresh} onClose={()=>setFootprintNode(null)}/>}
            {cloud && replayOpen && tab==="map" && <MapChangeReplay goalId={account.goalId} patches={replayPatches}
              conversation={assistant.conversation} motion={rendering.motion} busy={assistant.busy || account.busy}
              onFocus={focusReplay} onUndo={rollback} onClose={()=>{setReplayOpen(false);setReplayIds([]);}}/>}
            <ThemeBackdrop
              nodeId={tab==="map" && !asList ? (visibleIds.has(selected.id) ? selected.id : visible[0]?.id) : undefined}
              geometryKey={`${layout}:${chatOpen}:${agentSplit.width}:${rightOpen}`}
              economy={rendering.economy}
              reduced={
                !rendering.motion ||
                tab !== "map" ||
                asList ||
                (chatOpen && window.innerWidth <= 760)
              }
            />
            {cloud && (
              <>
                {!goal.skills.length && tab === "map" && (
                  <div className="account-empty">
                    <Compass size={32} />
                    <h2>
                      {account.busy
                        ? "正在读取账号…"
                        : account.session?.user
                          ? account.tree
                            ? mapSync.pending ? "正在同步学习地图" : "正在准备学习地图"
                            : "从一个学习目标开始"
                          : "登录你的账号空间"}
                    </h2>
                    <p>
                      {account.tree
                        ? mapSync.pending ? "地图更新后会自动显示。" : "继续和助手聊聊。"
                        : "告诉助手你想学什么。"}
                    </p>
                    <button
                      className="primary"
                      disabled={busy}
                      onClick={() => {
                        if (!account.session?.user) {
                          setAccountOpen(true);
                          void account.open();
                        } else if (!account.tree) {
                          setNewStep(0);
                          setInput({
                            title: "",
                            purpose: "",
                            level: "",
                            boundary: "",
                            domain: "自定义领域",
                          });
                          setModal("new");
                        } else if (!assistant.status.agent_mode) {
                          if (account.tree.goal.status === "draft") void account.confirm();
                          else void account.queue("initial");
                        } else {
                          setChatOpen(true);
                          assistant.setMessage("帮我继续完善学习目标并生成地图");
                        }
                      }}
                    >
                      {!account.session?.user
                        ? "登录 / 注册"
                        : !account.tree
                          ? "创建学习目标"
                          : assistant.status.agent_mode ? "继续对话"
                            : account.tree.goal.status === "draft" ? "确认边界并生成候选" : "生成候选地图"}
                    </button>
                  </div>
                )}
              </>
            )}
            {tab === "map" && !asList && (
              <>
                <div className="map-search">
                  <Search size={15} />
                  <input
                    aria-label="搜索地图节点"
                    placeholder="寻找知识点…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                  {query && (
                    <button
                      className="icon-button small"
                      aria-label="清空搜索"
                      onClick={() => setQuery("")}
                    >
                      <X size={13} />
                    </button>
                  )}
                  {query && (
                    <div
                      className="map-search-results"
                      aria-label="地图搜索结果"
                    >
                      {searchResults.length ? (
                        searchResults.map((node) => (
                          <button
                            key={node.id}
                            onClick={() => {
                              select(node.id);
                              if (!rendering.economy) setShowDetails(true);
                              setQuery("");
                            }}
                          >
                            定位 {node.title}
                          </button>
                        ))
                      ) : (
                        <p>没有匹配的节点</p>
                      )}
                    </div>
                  )}
                </div>
                <ReactFlow<FlowSkillNode, Edge>
                  key={`${cloud ? `account-${viewEpoch}` : "guest"}-${goal.id}-${layout}`}
                  nodes={nodes}
                  edges={edges}
                  onNodesChange={measureNodes}
                  onlyRenderVisibleElements={rendering.virtualize}
                  nodeTypes={nodeTypes}
                  edgeTypes={edgeTypes}
                  fitView={
                    cloud ? !cloudThemeView.viewport :
                    layout === "tree" ? !themeView.viewport :
                    (separateView
                      ? !themeView.viewport
                      : goal.viewStyle !== "water-v1" || !goal.viewport)
                  }
                  defaultViewport={
                    cloud ? cloudThemeView.viewport : layout === "map"
                      ? separateView
                        ? themeView.viewport
                        : goal.viewStyle === "water-v1"
                          ? goal.viewport
                          : undefined
                      : themeView.viewport
                  }
                  fitViewOptions={{ padding: 0.18, maxZoom: 0.8 }}
                  minZoom={0.25}
                  maxZoom={1.7}
                  onInit={(instance) => setZoom(instance.getViewport().zoom)}
                  onMove={(_, v) =>
                    setZoom((previous) =>
                      Math.round(previous * 100) === Math.round(v.zoom * 100)
                        ? previous
                        : v.zoom,
                    )
                  }
                  onMoveEnd={updateViewport}
                  onMoveStart={event => {
                    if (event) { focusIntent.current=null;autoFitEpoch.current++; fittingTheme.current = false; geometryGuardUntil.current = 0; }
                  }}
                  onNodeClick={(_, n) => { if (!editingLayout) select(n.id); }}
                  onNodeDragStart={() => { if (layout === "tree") return; focusIntent.current=null;autoFitEpoch.current++; fittingTheme.current = false; geometryGuardUntil.current = 0; }}
                  onNodeDrag={(_, n) => setDragPositions(current => ({...current, [n.id]: n.position}))}
                  onNodeDragStop={(_, n) => {
                    if (layout === "tree") return;
                    if (cloud) {
                      setCloudView((current) =>
                        current
                          ? {
                              ...current,
                              layout,
                              viewport: flow.getViewport(),
                              layouts:{...current.layouts,[current.layout]:{positions:current.positions,viewport:current.viewport}},
                              positions: [
                                ...(current.layout === layout ? current.positions : current.layouts?.[layout]?.positions ?? []).filter(
                                  (p) => p.node_id !== n.id,
                                ),
                                { node_id: n.id, ...n.position },
                              ],
                            }
                          : current,
                      );
                      setViewDirty(true);
                      return;
                    }
                    if (separateView) {
                      updateThemeView({
                        positions: {
                          ...themeView.positions,
                          [n.id]: n.position,
                        },
                      });
                      return;
                    }
                    setWorkspace((w) => ({
                      ...w,
                      goals: w.goals.map((g) =>
                        g.id === goal.id
                          ? {
                              ...g,
                              skills: g.skills.map((s) =>
                                s.id === n.id
                                  ? { ...s, position: n.position }
                                  : s,
                              ),
                            }
                          : g,
                      ),
                    }));
                  }}
                  nodesConnectable={false}
                  deleteKeyCode={null}
                  colorMode={themeDefinition.colorScheme}
                  onPaneClick={() => setQuery("")}
                >
                  <MiniMap
                    nodeColor={(n) =>
                      (n.data.skill as Skill).kind === "application"
                        ? themeDefinition.relations.application
                        : themeDefinition.relations.prerequisite
                    }
                    maskColor={themeDefinition.minimapMask}
                    pannable
                    zoomable
                    ariaLabel="技能地图缩略图"
                  />
                </ReactFlow>
                <div className="map-scale-chip" aria-hidden="true">
                  <span />
                  {density === "overview"
                    ? "概览"
                    : density === "topics"
                      ? "主题"
                      : "知识点"}
                  <i />
                  {rendering.economy && !showDetails && !query
                    ? "当前分支 · "
                    : ""}
                  {visible.length}
                  {rendering.economy ? ` / ${goal.skills.length}` : ""} 个节点
                </div>
                {visible.length === 0 && goal.skills.length > 0 && (
                  <div className="map-empty">
                    <Search size={23} />
                    <strong>未找到节点</strong>
                    <button className="secondary" onClick={() => setQuery("")}>
                      清空搜索
                    </button>
                  </div>
                )}
                <div className="map-bottom">
                  <div className="legend">
                    <span>
                      <i className="solid" />
                      先修
                    </span>
                    <span>
                      <i className="dotted" />
                      组成
                    </span>
                    <span>
                      <i className="dashed" />
                      发展 / 应用
                    </span>
                  </div>
                  <div className="canvas-controls">
                    <button
                      aria-label="缩小地图"
                      onClick={() => moveCanvas(() => flow.zoomOut({ duration }))}
                    >
                      <ZoomOut size={16} />
                    </button>
                    <span>{Math.round(zoom * 100)}%</span>
                    <button
                      aria-label="放大地图"
                      onClick={() => moveCanvas(() => flow.zoomIn({ duration }))}
                    >
                      <ZoomIn size={16} />
                    </button>
                    <span className="control-divider" />
                    <button aria-label="查看全图" onClick={fit}>
                      <Focus size={17} />
                    </button>
                  </div>
                </div>
                <div className="map-tip">
                  <CircleDot size={12} />
                  点击节点查看学习资料，放大或展开探索知识点
                </div>
              </>
            )}
            {cloud && account.session?.user && (tab === "memory" || tab === "history") ? (
              <AccountLibrary key={`${account.session.user.user_id}:${tab}`} view={tab} owner={account.session.user.user_id}
                goalId={goal.id} revision={assistant.conversation?.conversation_version ?? 0} busy={assistant.busy}
                learningEvents={activeEvents.filter(e=>e.goalId===goal.id&&e.type==="self-report")}
                onCorrect={correctReport}
                onNew={() => {assistant.newConversation(); setChatOpen(true);}}
                onChanged={() => {setLearnerRevision(v => v + 1); void assistant.refreshConversation();}}
                onOpen={thread => {
                  if (thread.goal_id && thread.goal_id !== goal.id) account.selectGoal(thread.goal_id);
                  if (!thread.goal_id) account.startNewGoal();
                  setPendingThread(thread);setTab("map");setChatOpen(true);
                }} />
            ) : (tab !== "map" || asList) && (
              <JourneyViews
                key={`${goal.id}-${tab}`}
                view={tab === "map" ? "nodes" : tab}
                workspace={workspace}
                learning={learning.value}
                learningError={cloud ? learning.error : ""}
                learningLoading={cloud && learning.loading}
                onRetryLearning={() => void learning.refresh()}
                practices={practices.items}
                practiceError={practices.error}
                goal={goal}
                selectedId={selected.id}
                stateFor={stateFor}
                recommendedNodeIds={cloud ? recommendedNodeIds : undefined}
                planningReason={advice?.summary}
                onCorrect={correctReport}
                canRecord={!busy && goal.id !== emptyGoal.id}
                onReport={() => {
                  if (cloud && assistant.status.agent_mode) { setChatOpen(true); void assistant.send("我想记录最近的学习，先和我聊一下实际完成了哪些内容。"); return; }
                  setReportTarget({
                    goalId: goal.id,
                    nodeId: null,
                    title: goal.title,
                    scope: {
                      capability_id: null,
                      coverage: [],
                      depth: "unspecified",
                      context: cloud ? "学习自述" : "本地演示",
                    },
                    choices: [],
                  });
                }}
                onSelect={select}
                onMap={() => {
                  setAsList(false);
                  setTab("map");
                }}
                onRollback={rollback}
                onContinue={(id) => {
                  setAsList(false);
                  select(id);
                  setTab("map");
                }}
              />
            )}
            {!rightOpen && tab === "map" && !asList && (
              <button
                className={`reopen-details secondary ${tab === "map" && !asList ? "" : "list-reopen"}`}
                onClick={() => setRightOpen(true)}
              >
                <BookOpen size={16} />
                节点详情
              </button>
            )}
            {!chatOpen && (mapTaskRunning || job) && (
              <button className="map-task-indicator" onClick={() => setChatOpen(true)} aria-label="查看地图更新进度">
                <LoaderCircle size={17} className="spin" />
                {cloud ? "地图更新中" : job}<ChevronRight size={14} />
              </button>
            )}
          </section>
          {rightOpen && !chatOpen && Boolean(selected.id) && (
            <aside className="detail-panel">
              {skin === "game" && <ThemeFrame />}
              <div className="detail-top">
                <span>
                  <span className="live-dot" />
                  节点详情
                </span>
                {cloud && <button className="icon-button mobile-footprint" aria-label="查看学习足迹"
                  onClick={()=>{setBlindMap(false);setStudioMap(false);setInsightMode(null);setRightOpen(false);setFootprintsOpen(true);setFootprintNode(null);setEditingLayout(false);setReplayOpen(false);setReplayIds([]);}}><Footprints size={16}/></button>}
                <button
                  className="icon-button"
                  aria-label="收起节点详情"
                  onClick={() => setRightOpen(false)}
                >
                  <PanelRightClose size={17} />
                </button>
              </div>
              <>
                <div className="node-summary" key={selected.id}>
                  {atlasLayout && (
                    <div
                      className={
                        skin === "game" && themeDefinition.nodeIcons !== "glyph"
                          ? "detail-game-emblem"
                          : "detail-atlas-emblem"
                      }
                    >
                      {skin === "game" &&
                      themeDefinition.nodeIcons !== "glyph" ? (
                        <GameIcon skill={selected} />
                      ) : (
                        <SkillGlyph skill={selected} />
                      )}
                    </div>
                  )}
                  <span className="node-category">
                    {selected.kind === "application"
                      ? "发展与应用"
                      : selected.kind === "detail"
                        ? "组成知识点"
                        : selected.kind === "goal"
                          ? "你的学习目标"
                          : "当前学习主题"}
                  </span>
                  <h2>{selected.title}</h2>
                  <p>{selected.description}</p>
                  <div className="node-meta">
                    <Clock3 size={13} />
                    {selected.minutes}
                    <span>·</span>
                    <Link2 size={13} />
                    {
                      goal.links.filter(
                        (l) =>
                          l.source === selected.id || l.target === selected.id,
                      ).length
                    }{" "}
                    个关联
                  </div>
                </div>
                <div className="detail-tabs">
                  <button
                    className={detailTab === "learn" ? "selected" : ""}
                    onClick={() => setDetailTab("learn")}
                  >
                    学习与资源
                  </button>
                  <button
                    className={detailTab === "relations" ? "selected" : ""}
                    onClick={() => setDetailTab("relations")}
                  >
                    知识关系
                  </button>
                </div>
                {detailTab === "learn" ? (
                  <div className="detail-scroll">
                    <section className="progress-section">
                      <div className="section-title">
                        <h3>我的学习状态</h3>
                        <span className={`state-tag ${stateFor(selected)}`}>
                          {cloud && learning.loading
                            ? "正在读取状态…"
                            : cloud && learning.error
                              ? "状态暂不可用"
                              : cloud
                            ? currentTargetLabel(
                                currentTargetEvidence(learning.value, selected.id),
                                eventsFor(selected).length > 0,
                              )
                            : stateFor(selected) === "new"
                              ? "能力未知"
                              : stateFor(selected) === "reported"
                                ? "自述未验证"
                                : "模拟检查通过"}
                        </span>
                      </div>
                      {cloud && (learning.loading || learning.error) && (
                        <p className="evidence-note" role="status">
                          {learning.error || "正在读取当前范围的学习状态…"}
                          {learning.error && (
                            <button className="text-button" onClick={() => void learning.refresh()}>
                              重试读取
                            </button>
                          )}
                        </p>
                      )}
                      {cloud && learning.value && (() => {
                        const evidence = currentTargetEvidence(learning.value, selected.id);
                        if (!evidence?.event_refs.length && !evidence?.conflicts.length) return null;
                        return <small className="evidence-note">
                          {evidence?.event_refs.length ? `${evidence.event_refs.length} 条关联记录` : ""}
                          {evidence?.conflicts.length ? " · 请先查看冲突记录" : ""}
                        </small>;
                      })()}
                      <div className="learning-buttons">
                        <button
                          className="secondary"
                          disabled={busy}
                          onClick={recordReport}
                        >
                          <Check size={15} />
                          我已学过
                        </button>
                        <button className="secondary" onClick={startCheck}>
                          <CircleHelp size={15} />
                          简单自查
                        </button>
                        {cloud && assistant.status.agent_mode && <button className="secondary" onClick={()=>{
                          setPracticeActivity("project");assistant.dismissError();setModal("agent-check");
                        }}><GitBranch size={15}/>项目实践</button>}
                        {cloud&&<button className="secondary" onClick={()=>setEvidenceOpen(true)}>范围检查</button>}
                      </div>
                      {cloud && <PracticeReviewHint item={learning.value?.review_plan?.items.find(item=>item.node_id===selected.id)}/>}
                      {eventsFor(selected).length > 0 && (
                        <small className="evidence-note">
                          {eventsFor(selected).length} 条证据 ·
                          仅支持已记录的覆盖范围
                        </small>
                      )}
                    </section>
                    <section className="resources">
                      <div className="section-title">
                        <h3>开始学习</h3>
                        <span className="subtle">外部资源</span>
                      </div>
                      <div className="filter-chips">
                        {["全部", "文档", "视频检索", "代码检索"].map((t) => (
                          <button
                            key={t}
                            className={resourceType === t ? "active" : ""}
                            onClick={() => setResourceType(t)}
                          >
                            {t === "视频检索"
                              ? "视频"
                              : t === "代码检索"
                                ? "代码"
                                : t}
                          </button>
                        ))}
                      </div>
                      {selectedResources
                        .filter(
                          (r) =>
                            resourceType === "全部" || r.type === resourceType,
                        )
                        .map((r, i) => (
                          <div key={r.url} className="resource-entry"><a
                            className="resource-card"
                            onPointerMove={(event) => {
                              const box =
                                event.currentTarget.getBoundingClientRect();
                              event.currentTarget.style.setProperty(
                                "--glow-x",
                                `${event.clientX - box.left}px`,
                              );
                              event.currentTarget.style.setProperty(
                                "--glow-y",
                                `${event.clientY - box.top}px`,
                              );
                            }}
                            href={r.url}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            <span className={`resource-platform p${i}`}>
                              <BookOpen size={16} />
                            </span>
                            <div>
                              <strong>{r.title}</strong>
                              <small>{r.platform}{r.difficulty ? ` · ${r.difficulty}` : ""}</small>
                            </div>
                            <ExternalLink size={13} />
                          </a>{r.evidence && <button className="text-button" onClick={()=>setResourceEvidence(r.evidence!)}>查看依据</button>}</div>
                        ))}
                      {cloud && selectedResources.length === 0 && <button className="text-button" disabled={assistant.busy || busy} onClick={() => {
                        setChatOpen(true);
                        void assistant.send(`给我找几份学习「${selected.title}」的具体资料，直接链接到具体章节、课程、文章或仓库。`).then(() => account.sync());
                      }}>帮我找学习资料 <Sparkles size={14} /></button>}
                      {cloud && learning.value?.node_resources?.some(r=>r.node_id===selected.id && r.validity?.status==="needs_update") &&
                        <details className="resource-notes"><summary>历史资料 · 需要重新匹配</summary>
                          {learning.value.node_resources.filter(r=>r.node_id===selected.id && r.validity?.status==="needs_update").map(r=>
                            <button className="text-button" key={r.source.url} onClick={()=>setResourceEvidence(r)}>{r.source.title}</button>)}
                        </details>}
                    </section>
                    <section className="expand-section">
                      <span className="feature-icon">
                        <GitBranch size={20} />
                      </span>
                      <div>
                        <h3>继续探索</h3>
                      </div>
                      <button
                        className="primary full"
                        onClick={() => void requestExpansion()}
                        disabled={busy}
                      >
                        <Sparkles size={15} />让 AI 细分这个节点
                      </button>
                      <button
                        className="text-button"
                        onClick={() => { if (cloud) account.dismissFeedback(); setModal("manual"); }}
                      >
                        <Plus size={14} />
                        自己补充知识点
                      </button>
                    </section>
                    {selected.kind === "application" && (
                      <button
                        className="secondary full"
                        onClick={() => {
                          setInput({
                            title: selected.title,
                            purpose: "把这个方向变成新的学习目标",
                            level: goal.level,
                            boundary: "先完成一个可验证的小作品",
                            domain: goal.domain,
                          });
                          setNewStep(1);
                          setModal("new");
                        }}
                      >
                        把这个应用设为新目标
                        <ArrowUpRight size={15} />
                      </button>
                    )}
                    <button
                      className="text-button merge-link"
                      onClick={() => setModal("merge")}
                    >
                      <Combine size={15} />
                      合并同领域地图
                    </button>
                  </div>
                ) : (
                  <div className="detail-scroll">
                    {(
                      ["prerequisite", "composition", "application"] as const
                    ).map((r) => (
                      <section key={r} className="relation-group">
                        <h3>
                          <i style={{ background: colors[r] }} />
                          {relationLabels[r]}
                        </h3>
                        {(r === "prerequisite"
                          ? [
                              ...prerequisiteSections(goal.links, selected.id),
                              {
                                key: "outgoing",
                                label: "后续学习",
                                links: goal.links.filter(
                                  (l) =>
                                    l.relation === r &&
                                    l.source === selected.id,
                                ),
                              },
                            ]
                          : [
                              {
                                key: r,
                                label: "",
                                links: goal.links.filter(
                                  (l) =>
                                    l.relation === r &&
                                    (l.source === selected.id ||
                                      l.target === selected.id),
                                ),
                              },
                            ]
                        )
                          .filter((group) => group.links.length)
                          .map((group) => (
                            <div
                              className="relation-subgroup"
                              key={group.key}
                              role="group"
                              aria-label={group.label || relationLabels[r]}
                            >
                              {group.label && <h4>{group.label}</h4>}
                              {group.links.map((l) => {
                                const other = goal.skills.find(
                                  (s) =>
                                    s.id ===
                                    (l.source === selected.id
                                      ? l.target
                                      : l.source),
                                )!;
                                return (
                                  <button
                                    key={l.id}
                                    onClick={() => select(other.id)}
                                  >
                                    <span>
                                      {other.title}
                                      <small>
                                        {r === "prerequisite"
                                          ? l.target === selected.id
                                            ? linkLabels.get(l.id)
                                            : "接下来可学习"
                                          : r === "composition"
                                            ? l.source === selected.id
                                              ? "包含此知识点"
                                              : "属于此主题"
                                            : "可选应用方向"}
                                      </small>
                                    </span>
                                    <ArrowUpRight size={14} />
                                  </button>
                                );
                              })}
                            </div>
                          ))}
                        {!goal.links.some(
                          (l) =>
                            l.relation === r &&
                            (l.source === selected.id ||
                              l.target === selected.id),
                        ) && <p>当前未定义，可提出补充建议。</p>}
                      </section>
                    ))}
                    <button className="secondary full" onClick={focusSelected}>
                      <Focus size={15} />
                      聚焦此节点与知识点
                    </button>
                  </div>
                )}
                <div className="detail-footer">
                  <Sparkles size={15} />
                  <button onClick={() => setChatOpen(true)}>
                    不理解？换一种方式讲给你听
                  </button>
                  <ArrowRight size={15} />
                </div>
              </>
            </aside>
          )}
        </div>
      </main>
      {chatOpen && (
        <AgentPane
          title={selected.title}
          style={style}
          setStyle={setStyle}
          messages={assistant.messages}
          hasHistory={assistant.hasHistory}
          historyLoading={assistant.historyLoading}
          contextCompacted={assistant.contextCompacted}
          onLoadHistory={assistant.loadHistory}
          patches={cloud ? account.tree?.patches : undefined}
          message={assistant.message}
          setMessage={assistant.setMessage}
          busy={assistant.busy || (cloud ? account.busy : Boolean(job))}
          processing={assistant.canCancel || mapTaskRunning}
          mode={assistant.mode}
          model={assistant.status.text_model}
          error={assistant.error || (account.error ? publicRequestMessage(account.error, true) : "")}
          onDismissError={() => { assistant.dismissError(); account.dismissFeedback(); }}
          diagnostic={assistant.diagnostic}
          elapsed={assistant.elapsed}
          execution={assistant.execution ?? (mapTaskRunning ? account.currentJob?.execution : undefined)}
          executionJobId={mapTaskRunning ? account.currentJob?.job_id : undefined}
          cooldown={assistant.cooldown}
          statusFailed={assistant.statusFailed}
          onRefreshStatus={assistant.refreshStatus}
          image={assistant.image}
          onAttach={assistant.attach}
          onClearImage={assistant.clearImage}
          visionReady={assistant.status.vision_ready}
          searchProvider={assistant.status.search_provider}
          searchReady={
            assistant.status.search_ready && assistant.mode === "live"
          }
          useSearch={assistant.useSearch}
          onSearch={assistant.setUseSearch}
          onSend={() => {
            if (cloud && !account.session?.user) {
              setAccountOpen(true);
              void account.open();
              return;
            }
            void assistant.send().then((id) => {
              if (cloud) { if (id && id !== account.goalId) void account.loadGoal(id); else void account.sync(); }
            });
          }}
          canCancel={assistant.canCancelTurn}
          onCancel={assistant.cancel}
          mapTaskRunning={mapTaskRunning}
          onStopMap={() => { if (account.currentJob) void account.cancelJob(account.currentJob.job_id); }}
          onNewGoal={() => {
            setAgentGoalDraftId(null);
            if (cloud && !account.session?.user) {
              setAccountOpen(true);
              void account.open();
              return;
            }
            if (cloud && assistant.status.agent_mode) {
              setChatOpen(true);
              beginNewGoal();
              return;
            }
            setNewStep(0);
            setInput({
              title: "",
              purpose: "",
              level: "",
              boundary: "",
              domain: "自定义领域",
            });
            setModal("new");
          }}
          onRefreshConversation={
            cloud
              ? () => {
                  void assistant.refreshConversation();
                  void account.sync();
                }
              : undefined
          }
          onNewConversation={cloud ? assistant.newConversation : undefined}
          onManageConversations={cloud ? () => {setTab("history"); setChatOpen(false);} : undefined}
          onEvidenceCheck={cloud&&account.session?.user ? ()=>setEvidenceOpen(true) : undefined}
          conversations={cloud ? assistant.conversations : undefined}
          conversationId={assistant.conversation?.conversation_id}
          onSelectConversation={assistant.selectConversation}
          onStopAction={assistant.stopAction}
          onDismissAction={cloud ? assistant.dismissAction : undefined}
          onVisitNode={(id) => {
            const node = goal.skills.find((s) => s.id === id);
            if (!node) return;
            setTab("map");
            setAsList(false);
            if (node.kind === "detail") setShowDetails(true);
            select(id);
          }}
          onReviewAction={async (action) => {
            if (action.goal_conversation_id) {
              setAgentGoalDraftId(action.goal_conversation_id);
              setModal("new");
            } else if (action.patch_id) {
              try {
                const patch = await new BusinessClient().read<GraphPatch>(
                  "/patches/" + action.patch_id,
                );
                account.setPreview(patch);
              } catch {
                notify("候选暂时无法读取，请更新进度后重试");
              }
            } else if (action.kind === "learning_report") {
              setReportTarget({
                goalId: goal.id,
                nodeId: null,
                title: "学习自述",
                scope: {
                  capability_id: null,
                  coverage: [],
                  depth: "unspecified",
                  context: "用户自述",
                },
                choices: [],
                note: action.instruction,
                agentConversationId: assistant.conversation?.conversation_id,
                agentActionId: action.action_id,
              });
            }
          }}
          onClose={() => {
            setChatOpen(false);
          }}
          width={agentSplit.width}
          minWidth={agentSplit.minWidth}
          maxWidth={agentSplit.maxWidth}
          onWidth={agentSplit.setWidth}
          onReset={agentSplit.reset}
        />
      )}
      {toast && (
        <div className="toast" role="status">
          <CircleDot size={17} />
          <span>{toast}</span>
          <button
            className="icon-button"
            aria-label="关闭通知"
            onClick={() => setToast("")}
          >
            <X size={15} />
          </button>
        </div>
      )}
      {accountOpen && (
        <AccountAccess
          account={account}
          onClose={() => setAccountOpen(false)}
          onActions={cloud ? ()=>{setAccountOpen(false);setAgentWorkbenchOpen(true);} : undefined}
          onEvidence={cloud ? ()=>{setAccountOpen(false);setEvidenceOpen(true);} : undefined}
          onLearning={cloud ? ()=>{setAccountOpen(false);setChatOpen(false);setTab("route");} : undefined}
          onAdvanced={() => {
            account.leaveForAdvanced();
            setAccountOpen(false);
            setServerOpen(true);
          }}
        />
      )}
      {cloud && account.preview && (
        <AccountCandidate key={account.preview.patch_id} account={account} />
      )}
      {reportTarget && (
        <SelfReportDialog
          target={reportTarget}
          busy={busy}
          error={cloud ? account.error : ""}
          canRetry={cloud && account.canRetry}
          onClose={() => setReportTarget(null)}
          onRetry={async () => Boolean(await account.retry())}
          onSave={async (body) => {
            if (cloud) {
              const ok = await account.report(
                body,
                reportTarget.agentConversationId,
                reportTarget.agentActionId,
              );
              if (ok) {
                void assistant.refreshConversation();
                await learning.refresh();
              }
              return ok;
            }
            setWorkspace((w) => ({
              ...w,
              events: [
                ...w.events,
                {
                  id: uid(),
                  goalId: body.goal_id,
                  nodeId: body.node_id ?? "",
                  title: reportTarget.title,
                  scope: body.scope.coverage.join("、"),
                  scopeDetails: body.scope,
                  type: "self-report",
                  note: body.note,
                  at: body.occurred_at,
                  supersedesEventId: body.supersedes_event_id,
                },
              ],
            }));
            notify(
              body.supersedes_event_id
                ? "自述已更正，原记录保留"
                : "已记录学习自述",
            );
            return true;
          }}
        />
      )}
      {cloud && modal === "new" && account.session?.user && (agentGoalDraftId || !assistant.status.agent_mode) && (
        <GoalConversationDialog
          initialConversationId={agentGoalDraftId ?? undefined}
          onClose={() => {
            setModal(null);
            setAgentGoalDraftId(null);
          }}
          onConfirmed={async (id) => {
            const ok = await account.loadGoal(id);
            if (ok) {
              setModal(null);
              setAgentGoalDraftId(null);
              setNewStep(0);
              setTab("map");
            }
            return ok;
          }}
        />
      )}
      {((modal === "new" && !cloud) || modal === "edit") && (
        <Modal
          title={
            modal === "edit"
              ? "调整能力起点与学习边界"
              : newStep === 0
                ? "你想学会什么？"
                : "从你的起点出发"
          }
          onClose={() => {
            if (!busy) setModal(null);
          }}
        >
          <div className="step-indicator">
            <span className={newStep === 0 ? "active" : "done"}>
              1 学习目标
            </span>
            <i />
            <span className={newStep === 1 ? "active" : ""}>2 能力与边界</span>
          </div>
          <p className="modal-intro">
            {newStep === 0
              ? "不需要先知道课程名称。告诉我们你想做什么，路线可以一起打磨。"
              : "说说你的起点，以及这次想学到哪里。"}
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (newStep === 0) setNewStep(1);
              else void create();
            }}
          >
            {newStep === 0 ? (
              <>
                <label className="field-label">
                  我想学习
                  <input
                    required
                    maxLength={80}
                    value={input.title}
                    placeholder="例如：理解大模型，做一个自己的 AI 应用"
                    onChange={(e) =>
                      setInput({ ...input, title: e.target.value })
                    }
                  />
                </label>
                <label className="field-label">
                  希望把它用在什么地方？
                  <input
                    value={input.purpose}
                    maxLength={180}
                    placeholder="比如完成一个作品，或补齐某项工作能力"
                    onChange={(e) =>
                      setInput({ ...input, purpose: e.target.value })
                    }
                  />
                </label>
                <div className="suggestions">
                  试试：
                  {["理解并应用大模型", "构建交互式网页", "学习摄影"].map(
                    (t) => (
                      <button
                        type="button"
                        key={t}
                        onClick={() =>
                          setInput({
                            ...input,
                            title: t,
                            domain: /大模型/.test(t)
                              ? "人工智能"
                              : /网页/.test(t)
                                ? "Web 开发"
                                : "摄影",
                          })
                        }
                      >
                        {t}
                        <ArrowUpRight size={12} />
                      </button>
                    ),
                  )}
                </div>
              </>
            ) : (
              <>
                <label className="field-label">
                  你现在会什么？
                  <textarea
                    value={input.level}
                    placeholder="可以说学过的课程、做过的项目，或暂时不确定"
                    onChange={(e) =>
                      setInput({ ...input, level: e.target.value })
                    }
                  />
                </label>
                <label className="field-label">
                  学习边界与深度
                  <textarea
                    value={input.boundary}
                    placeholder="先掌握应用？希望了解原理？哪些内容暂时不学？"
                    onChange={(e) =>
                      setInput({ ...input, boundary: e.target.value })
                    }
                  />
                </label>
                <label className="field-label">
                  所属领域
                  <input
                    required
                    value={input.domain}
                    onChange={(e) =>
                      setInput({ ...input, domain: e.target.value })
                    }
                  />
                </label>
                {cloud && (
                  <>
                    <label className="field-label">
                      本次包含的主题
                      <input
                        value={input.included ?? ""}
                        placeholder="可选，用逗号分隔"
                        onChange={(e) =>
                          setInput({ ...input, included: e.target.value })
                        }
                      />
                    </label>
                    <label className="field-label">
                      本次暂不学习
                      <input
                        value={input.excluded ?? ""}
                        placeholder="可选，用逗号分隔"
                        onChange={(e) =>
                          setInput({ ...input, excluded: e.target.value })
                        }
                      />
                    </label>
                    <label className="field-label">
                      目标深度
                      <select
                        aria-label="目标深度"
                        value={input.depth ?? "unspecified"}
                        onChange={(e) =>
                          setInput({
                            ...input,
                            depth: e.target.value as NewGoalInput["depth"],
                          })
                        }
                      >
                        <option value="unspecified">暂不确定</option>
                        <option value="basic">基础理解</option>
                        <option value="application">能够应用</option>
                        <option value="deep">深入原理</option>
                      </select>
                    </label>
                  </>
                )}
                <div className="info-box">
                  <Sparkles size={16} />
                  <p>
                    {cloud
                      ? "先保存目标；确认学习边界后再生成候选。"
                      : "先生成演示路线，之后可以继续调整。"}
                  </p>
                </div>
              </>
            )}
            <div className="modal-actions">
              {newStep === 1 && modal === "new" && (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => setNewStep(0)}
                >
                  返回修改
                </button>
              )}
              <button
                className="primary"
                disabled={busy || !input.title.trim()}
              >
                {busy ? (
                  <LoaderCircle className="spin" size={16} />
                ) : (
                  <ArrowRight size={16} />
                )}{" "}
                {modal === "edit"
                  ? "保存边界"
                  : newStep === 0
                    ? "继续"
                    : cloud
                      ? "保存账号目标"
                      : "生成演示地图"}
              </button>
            </div>
          </form>
        </Modal>
      )}
      {resourceEvidence && cloud && <ResourceEvidence resource={learning.value?.node_resources?.find(r=>r.node_id===resourceEvidence.node_id && r.source.url===resourceEvidence.source.url) ?? resourceEvidence} onClose={()=>setResourceEvidence(null)}/>}
      {studioMode && cloud && <LearningStudio mode={studioMode} value={studio.value} preview={studio.preview}
        busy={studio.busy} error={studio.error} agentBusy={assistant.busy || account.busy} title={goal.title}
        onMode={setStudioMode} onClose={()=>{setStudioMode(null);setStudioMap(false);studio.clearPreview();}}
        onRefresh={studio.refresh} onSimulate={studio.simulate} onSave={studio.save}
        onMap={()=>{setStudioMap(true);setStudioMode(null);setRightOpen(false);setFootprintsOpen(false);setReplayOpen(false);}}
        onFocus={id=>{setSelectedId(id);setStudioMode(null);setRightOpen(true);}}
        onHistory={id=>{setStudioMode(null);setStudioMap(false);setFootprintsOpen(true);setFootprintNode(id);}}
        onContinue={(value,action)=>{
          const node=(action==="project" ? goal.skills.find(n=>n.kind==="goal")?.id ?? value.next_node_id : value.next_node_id) ?? goal.skills.find(n=>n.kind==="goal")?.id ?? goal.skills[0]?.id;
          if(!node)return;
          setSelectedId(node);setStudioMode(null);setStudioMap(false);studio.clearPreview();setFootprintsOpen(false);setReplayOpen(false);
          if(action==="exercise" || action==="project"){
            setPracticeActivity(action==="project"?"project":"exercise");assistant.dismissError();setModal("agent-check");return;
          }
          setChatOpen(true);assistant.dismissError();
          const message=action==="configure" ? `我想按每天 ${value.constraints.daily_minutes} 分钟、本轮 ${value.constraints.days} 天、每次专注 ${value.constraints.focus_minutes} 分钟的节奏继续。请根据已保存的目标冲刺安排，了解我的起点，调整受影响的学习路线，带我完成一个小作品。时间不够时分期安排，保留必要先修。` :
            action==="diagnose" ? "开始目标冲刺，先用几个自然的问题了解我的实际基础，再带我继续。" : "按当前目标冲刺路线，带我学习下一步，结合我的基础进行讲解。";
          setStudioIntent({owner:account.session?.user?.user_id ?? "",goal:account.goalId,node,message});
        }}/>}
      {insightMode && cloud && <LearningInsights mode={insightMode} title={goal.title} blind={insights.blind} bridges={insights.bridges}
        busy={insights.busy} error={insights.error} agentBusy={assistant.busy || account.busy} selectedId={blindNode}
        onSelect={setBlindNode} onClose={()=>setInsightMode(null)} onRefresh={insights.refresh} onSource={insights.setSource} onMore={()=>void insights.more()}
        onMap={()=>{setBlindMap(true);setInsightMode(null);setStudioMap(false);setFootprintsOpen(false);setReplayOpen(false);}}
        onPractice={id=>{setSelectedId(id);setPracticeActivity("exercise");assistant.dismissError();setInsightMode(null);setBlindMap(false);setModal("agent-check");}}
        onHistory={id=>{setInsightMode(null);setBlindMap(false);setFootprintsOpen(true);setFootprintNode(id);}}
        onNavigate={(id,node)=>{setInsightMode(null);setBlindMap(false);if(id===account.goalId){setSelectedId(node);setRightOpen(true);}else{
          setBridgeNavigation({owner:account.session?.user?.user_id ?? "",goal:id,node});void account.loadGoal(id).catch(()=>setBridgeNavigation(null));}}}
        onExplore={bridge=>{if(!insights.bridges || !bridge.target.node_id)return;
          const binding={source_goal_id:bridge.source.goal_id,bridge_id:bridge.bridge_id,snapshot_id:insights.bridges.snapshot_id};
          setSelectedId(bridge.target.node_id);setInsightMode(null);setBlindMap(false);setChatOpen(true);assistant.dismissError();
          setStudioIntent({owner:account.session?.user?.user_id ?? "",goal:account.goalId,node:bridge.target.node_id,bridge:binding,
            message:`帮我比较「${bridge.source.goal_title}」中的「${bridge.source.title}」和当前目标的「${bridge.target.title}」，说明可以怎样衔接，还需要补什么。`});
        }}/>}
      {modal === "agent-check" && cloud && <AgentPracticeDialog
        key={`${account.session?.user?.user_id}:${account.goalId}:${selected.id}:${assistant.conversation?.conversation_id ?? ""}:${practiceActivity}`}
        activity={practiceActivity}
        owner={account.session?.user?.user_id ?? ""}
        goalId={account.goalId} nodeId={selected.id} title={selected.title}
        conversation={assistant.conversation}
        ready={assistant.mode === "live" && Boolean(account.session?.user) && Boolean(account.goalId)}
        busy={assistant.busy} error={assistant.error} execution={assistant.execution}
        onSend={async (text, turn) => { assistant.dismissError();
          if(turn.stage==="feedback" && turn.activity==="project" && turn.question_id && assistant.conversation)
            projectPending.current={owner:account.session?.user?.user_id ?? "",goal:account.goalId,node:selected.id,
              thread:assistant.conversation.conversation_id,question:turn.question_id,
              known:new Set(assistant.conversation.messages.flatMap(m=>m.actions).map(a=>(a.data.practice as {record_id?:string}|undefined)?.record_id ?? ""))};
          await assistant.send(text, undefined, turn); }}
        onRefresh={assistant.refreshConversation}
        initialDraft={practiceDraft && practiceDraft.owner === account.session?.user?.user_id && practiceDraft.goalId === account.goalId && practiceDraft.nodeId === selected.id && practiceDraft.conversationId === assistant.conversation?.conversation_id ? practiceDraft : undefined}
        onClose={draft => { setPracticeDraft(draft ? {...draft,owner:account.session?.user?.user_id ?? "",goalId:account.goalId,nodeId:selected.id,conversationId:assistant.conversation?.conversation_id ?? ""} : null); setModal(null); }}
      />}
      {modal === "rule-check" && cloud && (
        <RulePracticeDialog
          title={selected.title}
          goalId={
            account.tree?.graph?.nodes.some((n) => n.node_id === selected.id)
              ? account.tree.goal.goal_id
              : null
          }
          nodeId={
            account.tree?.graph?.nodes.some((n) => n.node_id === selected.id)
              ? selected.id
              : null
          }
          scope={
            account.tree?.graph?.nodes.find((n) => n.node_id === selected.id)
              ?.scope ?? null
          }
          onChanged={() => void refreshAccountLearning()}
          onClose={() => setModal(null)}
        />
      )}
      {modal === "check" && (
        <Modal
          title={`简单自查 · ${selected.title}`}
          onClose={() => setModal(null)}
        >
          <span className="tag amber">模拟题目 · 非完整能力评估</span>
          <p className="check-question">{question.question}</p>
          <div className="answer-options">
            {question.options.map((o, i) => (
              <button
                key={o}
                disabled={checked}
                className={`${answer === i ? "chosen" : ""} ${checked && i === question.correct ? "correct" : ""}`}
                onClick={() => setAnswer(i)}
              >
                <span>{String.fromCharCode(65 + i)}</span>
                {o}
                {checked && i === question.correct && <Check size={17} />}
              </button>
            ))}
          </div>
          {checked && (
            <div
              className={`check-result ${answer === question.correct ? "good" : ""}`}
            >
              <strong>
                {answer === question.correct
                  ? "这道题答对了"
                  : "这个概念值得再回顾"}
              </strong>
              <p>{question.explanation}</p>
            </div>
          )}
          <div className="modal-actions">
            <button
              className="secondary"
              onClick={() => {
                if (!checked)
                  recordHistory(`拒绝「${selected.title}」的自查邀请`);
                setModal(null);
              }}
            >
              {checked ? "继续学习" : "暂不自查"}
            </button>
            {!checked && (
              <button
                className="primary"
                disabled={answer === null}
                onClick={submitAnswer}
              >
                提交答案
              </button>
            )}
          </div>
        </Modal>
      )}
      {modal === "manual" && (
        <Modal
          title={`补充「${selected.title}」的知识点`}
          onClose={() => setModal(null)}
        >
          <p className="modal-intro">
            {cloud
              ? "填写一个知识点，先生成候选，再决定是否加入地图。"
              : "每行一个知识点，最多添加 6 个。先预览，再由你决定是否加入地图。"}
          </p>
          <label className="field-label">
            你希望添加什么？
            <textarea
              rows={5}
              value={manual}
              placeholder={"例如：\n常见错误与调试\n一个实际应用案例"}
              onChange={(e) => setManual(e.target.value)}
            />
          </label>
          {cloud && account.error && <p className="practice-notice" role="alert">{account.error}</p>}
          <div className="modal-actions">
            <button
              className="primary"
              disabled={busy || !manual.trim()}
              onClick={addManual}
            >
              预览补充
            </button>
          </div>
        </Modal>
      )}
      {modal === "export" && (
        <Modal title="带走你的学习路线" onClose={() => setModal(null)}>
          <p className="modal-intro">
            {cloud
              ? "下载当前账号目标。"
              : "导出当前目标的图和相关学习事件。仅包含此浏览器的演示数据。"}
          </p>
          {cloud && (
            <>
              <label className="toggle-label">
                <input
                  type="checkbox"
                  checked={includeExportEvents}
                  onChange={(e) => setIncludeExportEvents(e.target.checked)}
                />
                包含学习记录（含个人说明）
              </label>
              <p className="modal-intro">
                仅当前已加载目标和已保存视图；不支持恢复导入。
              </p>
              <label className="toggle-label">
                <input
                  type="checkbox"
                  checked={includeExportEvents && includeExportPractices}
                  disabled={
                    !includeExportEvents ||
                    practices.busy ||
                    Boolean(practices.error)
                  }
                  onChange={(e) => setIncludeExportPractices(e.target.checked)}
                />
                包含最近 20 条规则练习（含作答）
              </label>
              {practices.error && <p role="status">{practices.error}</p>}
              {viewDirty && (
                <p className="map-performance-note">
                  当前视图未保存，导出使用已保存视图。
                </p>
              )}
              {(account.busy || account.error) && (
                <p role="status">账号数据尚未就绪，请先刷新。</p>
              )}
            </>
          )}
          <div className="export-options">
            <button
              disabled={
                cloud &&
                (account.busy ||
                  Boolean(account.error) ||
                  (includeExportEvents &&
                    includeExportPractices &&
                    (practices.busy || Boolean(practices.error))) ||
                  !account.tree ||
                  !account.session?.user)
              }
              onClick={() => {
                try {
                  exportCurrent("json");
                  notify("已发起 JSON 下载。");
                } catch (e) {
                  notify(
                    e instanceof Error
                      ? e.message
                      : "下载失败，请检查浏览器设置。",
                  );
                }
              }}
            >
              <GitBranch size={24} />
              <strong>技能图 JSON</strong>
              <span>
                {cloud && !includeExportEvents
                  ? "图结构与版本（不含学习记录）"
                  : "图结构、版本与学习证据"}
              </span>
              <Download size={17} />
            </button>
            <button
              disabled={
                cloud &&
                (account.busy ||
                  Boolean(account.error) ||
                  (includeExportEvents &&
                    includeExportPractices &&
                    (practices.busy || Boolean(practices.error))) ||
                  !account.tree ||
                  !account.session?.user)
              }
              onClick={() => {
                try {
                  exportCurrent("markdown");
                  notify("已发起 Markdown 下载。");
                } catch (e) {
                  notify(
                    e instanceof Error
                      ? e.message
                      : "下载失败，请检查浏览器设置。",
                  );
                }
              }}
            >
              <BookOpen size={24} />
              <strong>学习路线 Markdown</strong>
              <span>目标、边界与节点说明</span>
              <Download size={17} />
            </button>
          </div>
        </Modal>
      )}
      {modal === "merge" && (
        <Modal title="合并同领域的目标树" onClose={() => setModal(null)}>
          {cloud && account.error && <p role="alert">{publicRequestMessage(account.error)}</p>}
          <p className="modal-intro">
            选择要加入当前地图的领域。原地图和学习记录保留。
          </p>
          {workspace.goals
            .filter((g) => g.id !== goal.id && g.domain === goal.domain)
            .map((g) => (
              <button
                className="merge-choice"
                key={g.id}
                disabled={busy || assistant.busy}
                onClick={() => void merge(g)}
              >
                <GitBranch size={18} />
                <span>
                  {g.title}
                  <small>{g.skills.length} 个节点</small>
                </span>
                <ArrowRight size={16} />
              </button>
            ))}
          {!workspace.goals.some(
            (g) => g.id !== goal.id && g.domain === goal.domain,
          ) && (
            <div className="empty-state">
              <Combine size={30} />
              <h3>还没有同领域的另一张树</h3>
              <p>同领域的地图会出现在这里。</p>
            </div>
          )}
        </Modal>
      )}
      {deletingGoal && <Modal title={`删除「${deletingGoal.title}」`} onClose={() => setDeletingGoal(null)}>
        <p className="modal-intro">领域将从地图移除，对话转入归档，学习记录保留。</p>
        {cloud && !deletionMemories && <p role="status">{deletionError || "正在查看相关记忆…"}</p>}
        {!!deletionMemories?.count && <fieldset className="domain-memory-choice"><legend>这 {deletionMemories.count} 条相关记忆如何处理？</legend>
          <label><input type="radio" name="domain-memory" checked={memoryHandling==="keep_shared"} onChange={() => setMemoryHandling("keep_shared")}/>保留为共享记忆，其他领域仍可使用</label>
          <label><input type="radio" name="domain-memory" checked={memoryHandling==="delete"} onChange={() => setMemoryHandling("delete")}/>同时删除相关记忆</label>
        </fieldset>}
        <div className="modal-actions"><button className="secondary" onClick={() => setDeletingGoal(null)}>取消</button>
          <button className="primary" disabled={account.busy || (cloud&&!deletionMemories)} onClick={async () => {
            const id=deletingGoal.id;
            if (cloud) { if (!await account.deleteGoal(id,deletionMemories!,memoryHandling)) {
              try {setDeletionMemories(await account.goalMemoryImpact(id));setDeletionError("记忆或领域已更新，请重新确认处理方式。");} catch {setDeletionMemories(null);setDeletionError("请关闭后重试。");}
              return;
            } }
            else setWorkspace(w => ({...w,goals:w.goals.filter(g=>g.id!==id)}));
            setDeletingGoal(null);setChatOpen(false);setTab("map");
          }}>删除领域</button></div>
        {deletionMemories && deletionError && <p role="alert">{deletionError}</p>}
      </Modal>}
      {modal === "settings" && (
        <Modal title="显示设置" onClose={() => setModal(null)}>
          <ThemeSwitcher />
          <label className="field-label">地图效果<select aria-label="地图效果" value={rendering.mode}
            onChange={e => rendering.setPreference(e.target.value as "auto" | "economy" | "full")}>
            <option value="auto">自动</option><option value="economy">节能</option><option value="full">完整动效</option>
          </select></label>
          <label className="toggle-label"><input type="checkbox" checked={reduced} onChange={e => setReduced(e.target.checked)}/>减少动效</label>
          <a className="asset-credits" href="/credits.html" target="_blank" rel="noreferrer">素材与组件署名 ↗</a>
        </Modal>
      )}
      {proposal && (
        <Modal title="先看看，再决定" onClose={() => setProposal(null)} wide>
          <div className="proposal-title">
            <span className="feature-icon">
              <GitBranch size={23} />
            </span>
            <div>
              <h3>{proposal.title}</h3>
              <p>
                基于 v{proposal.baseVersion} · 当前 v{goal.version}
              </p>
            </div>
            <span className="tag amber">待你确认</span>
          </div>
          <p className="modal-intro">{proposal.reason}</p>
          {proposal.skills.length > 0 && (
            <div className="patch-list">
              {proposal.skills.map((s) => (
                <div key={s.id}>
                  <span className="patch-plus">+</span>
                  <span>
                    <strong>{s.title}</strong>
                    <small>
                      {s.kind === "detail"
                        ? "组成知识点 · 初始为未探索"
                        : s.subtitle}
                    </small>
                  </span>
                </div>
              ))}
            </div>
          )}
          <div className="info-box">
            <Fingerprint size={18} />
            <p>
              不会把父节点的掌握状态复制给新节点。已有的{" "}
              {workspace.events.length} 条学习事件保留，拒绝不会改变正式图。
            </p>
          </div>
          {proposal.baseVersion !== goal.version && (
            <div className="warning-box">
              <AlertTriangle size={17} />
              版本已过期，不能接受。请关闭预览后重新请求细分。
            </div>
          )}
          <div className="modal-actions">
            <button className="secondary" onClick={reject}>
              拒绝这次变更
            </button>
            <button
              className="primary"
              disabled={proposal.baseVersion !== goal.version}
              onClick={handleAccept}
            >
              <Check size={16} />
              {proposal.type === "rollback" ? "确认回退结构" : "接受并更新地图"}
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
