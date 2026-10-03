import GameChrome from "./GameChrome";
import { organicLayout } from "../features/skill-map/organic-layout";
import useThemeView from "../shared/hooks/useThemeView";
import { useCallback, useEffect, useMemo, useState, useRef } from "react";
import ServerWorkspace from "../features/auth/ServerWorkspace";
import {
  ReactFlow,
  Background,
  BackgroundVariant,
  MiniMap,
  MarkerType,
  useReactFlow,
  type Edge,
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
} from "../features/skill-map/skill-graph";
import {
  exportFile,
  loadWorkspace,
  saveWorkspace,
} from "../shared/lib/workspace-storage";
import {
  explain,
  generateGoal,
  proposeExpansion,
  type MockScenario,
} from "../shared/api/mock-service";
import SkillNode, { type FlowSkillNode } from "../features/skill-map/SkillNode";
import Modal from "../shared/components/Modal";
import ThemeBackdrop from "../features/skill-map/ThemeBackdrop";
import { useTheme, ThemeSwitcher } from "./ThemeProvider";
import ThemeFrame from "../shared/components/ThemeFrame";
import GameIcon from "../shared/components/GameIcon";
import HoverTooltip from "../shared/components/HoverTooltip";
import LuminousEdge from "../features/skill-map/LuminousEdge";

const nodeTypes = { skill: SkillNode };
const edgeTypes = { luminous: LuminousEdge };
const waterColors = {
  prerequisite: "#6b9574",
  composition: "#ad9765",
  application: "#9b89af",
};
const initial = loadWorkspace();
type Tab = "map" | "route" | "memory" | "history";
type NewGoalInput = {
  title: string;
  purpose: string;
  level: string;
  boundary: string;
  domain: string;
};

export default function App() {
  const { theme } = useTheme();
  const colors =
    theme === "water"
      ? waterColors
      : theme === "game"
        ? {
            prerequisite: "#bd9d61",
            composition: "#7b947e",
            application: "#839c8d",
          }
        : {
            prerequisite: "#b4a1e0",
            composition: "#829eca",
            application: "#7fc1b8",
          };
  const [serverOpen, setServerOpen] = useState(false);
  const [workspace, setWorkspace] = useState<Workspace>(initial.workspace);
  const goal =
    workspace.goals.find((g) => g.id === workspace.activeGoalId) ??
    workspace.goals[0];
  const [selectedId, setSelectedId] = useState(goal.skills[4]?.id);
  const selected =
    goal.skills.find((s) => s.id === selectedId) ?? goal.skills[5];
  const [tab, setTab] = useState<Tab>("map");
  const [detailTab, setDetailTab] = useState<"learn" | "relations">("learn");
  const [modal, setModal] = useState<
    "new" | "edit" | "check" | "manual" | "export" | "merge" | "settings" | null
  >(null);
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
  const [asList, setAsList] = useState(false);
  const [query, setQuery] = useState("");
  const [rightOpen, setRightOpen] = useState(() => window.innerWidth > 760);
  const [navExpanded, setNavExpanded] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState<
    { role: "user" | "assistant"; text: string }[]
  >([]);
  const [style, setStyle] = useState("用直觉和类比");
  const [resourceType, setResourceType] = useState("全部");
  const [resourceInfo, setResourceInfo] = useState(false);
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
  const duration = reduced ? 0 : 450;
  const density = zoom < 0.55 ? "overview" : zoom < 1.05 ? "topics" : "detail";
  const detailVisible = showDetails || zoom >= 0.9;
  const allRelationsVisible = zoom >= 1.25;
  const activeGoal = useRef(goal.id);
  activeGoal.current = goal.id;
  const busy = Boolean(job);
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = (event: MediaQueryListEvent) => setReduced(event.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  useEffect(() => {
    setSaved(initial.readOnly ? false : saveWorkspace(workspace));
  }, [workspace]);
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
    setSelectedId(goal.skills[4]?.id);
    setArrivals({});
    setProposal(null);
    setMessages([]);
    setChatOpen(false);
    setShowDetails(false);
    setQuery("");
    if (previousGoalId.current !== goal.id) {
      previousGoalId.current = goal.id;
      setRightOpen(false);
    }
  }, [goal.id]);
  const eventsFor = useCallback(
    (node: Skill) =>
      workspace.events.filter(
        (e) => e.scope === node.scope && e.title === node.title,
      ),
    [workspace.events],
  );
  const stateFor = useCallback(
    (node: Skill): "new" | "reported" | "checked" => {
      const events = eventsFor(node);
      return events.some((e) => e.type === "check" && e.result)
        ? "checked"
        : events.some((e) => e.type === "self-report")
          ? "reported"
          : "new";
    },
    [eventsFor],
  );
  const reported = goal.skills.filter((s) => stateFor(s) !== "new").length;
  const visible = useMemo(
    () =>
      goal.skills.filter(
        (s) =>
          (s.kind !== "detail" || detailVisible) &&
          (!query || s.title.toLowerCase().includes(query.toLowerCase())),
      ),
    [goal.skills, detailVisible, query],
  );
  const visibleIds = useMemo(
    () => new Set(visible.map((s) => s.id)),
    [visible],
  );
  const select = useCallback((id: string) => {
    setSelectedId(id);
    setRightOpen(true);
    setDetailTab("learn");
    setResourceInfo(false);
  }, []);
  const { view: themeView, updateView: updateThemeView } = useThemeView(
    goal.id,
    theme,
  );
  const atlasPositions = useMemo(
    () => organicLayout(goal.skills, goal.links),
    [goal.skills, goal.links],
  );
  const fittingTheme = useRef(false);
  const previousTheme = useRef(theme);
  useEffect(() => {
    if (previousTheme.current === theme) return;
    previousTheme.current = theme;
    fittingTheme.current = true;
    const frame = requestAnimationFrame(() => {
      if (theme !== "water" && themeView.viewport)
        void flow.setViewport(themeView.viewport, { duration: 0 });
      else void flow.fitView({ padding: 0.18, maxZoom: 0.9, duration: 0 });
    });
    const timer = setTimeout(() => {
      fittingTheme.current = false;
    }, 250);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    };
  }, [theme, flow, themeView.viewport]);
  const positionFor = useCallback(
    (s: Skill) => {
      if (layout === "map")
        return theme === "water"
          ? s.position
          : (themeView.positions?.[s.id] ?? atlasPositions[s.id] ?? s.position);
      const root = goal.skills.filter((n) => n.kind !== "detail");
      const index = root.findIndex((n) => n.id === s.id);
      const treePositions = [
        { x: 150, y: 0 },
        { x: 550, y: 0 },
        { x: 150, y: 240 },
        { x: 550, y: 240 },
        { x: 350, y: 490 },
        { x: 350, y: 760 },
        { x: 50, y: 1040 },
        { x: 350, y: 1040 },
        { x: 650, y: 1040 },
      ];
      if (index >= 0)
        return treePositions[index] ?? { x: 950, y: 1300 + index * 170 };
      const parentIndex = root.findIndex((n) => n.id === s.parent);
      const parent = treePositions[parentIndex] ?? { x: 950, y: 100 };
      return {
        x: parent.x + 650,
        y:
          parent.y +
          goal.skills
            .filter((n) => n.parent === s.parent)
            .findIndex((n) => n.id === s.id) *
            180,
      };
    },
    [goal.skills, layout, theme, themeView.positions, atlasPositions],
  );
  useEffect(() => {
    if (theme !== "game" || layout !== "map" || tab !== "map" || asList) return;
    const focus = () => {
      if (window.innerWidth > 760) return;
      const position = positionFor(selected);
      void flow.setCenter(position.x + 90, position.y + 43, {
        zoom: 0.7,
        duration: 0,
      });
    };
    const timer = setTimeout(focus, 100);
    window.addEventListener("resize", focus);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("resize", focus);
    };
  }, [theme, layout, tab, asList, selected, positionFor, flow]);
  const nodes = useMemo<FlowSkillNode[]>(
    () =>
      visible.map((s) => ({
        id: s.id,
        type: "skill",
        position: positionFor(s),
        data: {
          skill: s,
          state: stateFor(s),
          active: s.id === selected.id,
          vertical: layout === "tree",
          density,
          arrival: arrivals[s.id],
          onSelect: select,
        },
        selected: s.id === selected.id,
        draggable: layout === "map",
        width: 180,
        height: 166,
      })),
    [
      visible,
      positionFor,
      stateFor,
      selected.id,
      layout,
      density,
      arrivals,
      select,
    ],
  );
  const edges = useMemo<Edge[]>(
    () =>
      goal.links
        .filter((l) => visibleIds.has(l.source) && visibleIds.has(l.target))
        .map((l) => ({
          id: l.id,
          source: l.source,
          target: l.target,
          type: "luminous",
          data: {
            active: l.source === selected.id || l.target === selected.id,
          },
          style: {
            stroke: colors[l.relation],
            strokeWidth: l.relation === "prerequisite" ? 2 : 1.5,
            strokeDasharray:
              l.relation === "composition"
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
              ? relationLabels[l.relation]
              : undefined,
          labelStyle: {
            fill: theme === "water" ? "#476b50" : "#d9c9a6",
            fontSize: 12,
          },
          labelBgStyle: {
            fill: theme === "water" ? "#f2faed" : "#1c2822",
            fillOpacity: 0.9,
          },
          labelBgPadding: [6, 4],
          labelBgBorderRadius: 4,
        })),
    [
      goal.links,
      visibleIds,
      selected.id,
      detailVisible,
      allRelationsVisible,
      theme,
    ],
  );
  const recordHistory = (text: string, goalId = goal.id) =>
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
    setWorkspace((w) => ({ ...w, activeGoalId: id }));
    setTab("map");
  };
  const requestExpansion = async () => {
    if (busy) return;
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
    if (!proposal) return;
    try {
      setWorkspace(acceptProposal(workspace, proposal));
      setProposal(null);
      setShowDetails(true);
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
    const event = {
      id: uid(),
      goalId: goal.id,
      nodeId: selected.id,
      title: selected.title,
      scope: selected.scope,
      type: "self-report" as const,
      note: "用户自述已学会；尚未独立验证",
      at: new Date().toISOString(),
    };
    setWorkspace((w) => ({ ...w, events: [...w.events, event] }));
    notify("已保存你的自述。新细分的知识点不会自动标为掌握。");
  };
  const question = checkFor(selected);
  const submitAnswer = () => {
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
    setAnswer(null);
    setChecked(false);
    setModal("check");
  };
  const create = async () => {
    if (!input.title.trim()) return;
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
  const send = async () => {
    if (!message.trim() || busy) return;
    const text = message.trim();
    setMessage("");
    setMessages((m) => [...m, { role: "user", text }]);
    setJob("正在组织模拟讲解…");
    try {
      const result = await explain(selected, text, style);
      setMessages((m) => [...m, { role: "assistant", text: result }]);
    } finally {
      setJob("");
    }
  };
  const addManual = () => {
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
  const merge = (other: Goal) => {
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
    setShowDetails(true);
    setQuery("");
    const p = positionFor(selected);
    void flow.setCenter(p.x + 90, p.y + 60, { zoom: 1.1, duration });
  };
  const fit = () => {
    void flow.fitView({ padding: 0.2, duration });
  };
  const updateViewport = (_: unknown, v: Viewport) => {
    setZoom(v.zoom);
    if (layout === "tree" || fittingTheme.current) return;
    if (theme !== "water") {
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

  if (serverOpen)
    return <ServerWorkspace onClose={() => setServerOpen(false)} />;
  return (
    <div
      className={`app water-theme ${theme}-theme ${navExpanded ? "nav-expanded" : ""} ${reduced ? "reduced-motion" : ""}`}
      data-view={tab}
      data-list={asList}
      data-details={rightOpen}
    >
      <HoverTooltip reduced={reduced} />
      {theme === "game" && (
        <GameChrome
          goal={goal}
          goals={workspace.goals}
          tab={tab}
          busy={busy}
          next={
            goal.skills.find((s) => s.kind === "detail") ??
            goal.skills.find((s) => stateFor(s) === "new")
          }
          onTab={setTab}
          onGoal={switchGoal}
          onNew={() => {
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
          onAccount={() => setServerOpen(true)}
          onSettings={() => setModal("settings")}
          onExport={() => setModal("export")}
          onChat={() => {
            setChatOpen((v) => !v);
            setRightOpen(true);
          }}
          onNext={() => {
            const next =
              goal.skills.find((s) => s.kind === "detail") ??
              goal.skills.find((s) => stateFor(s) === "new");
            if (next) {
              setShowDetails(true);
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
            SkillsMap<small>让学习有迹可循</small>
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
              { id: "route", icon: Route, label: "学习路线" },
              { id: "memory", icon: Fingerprint, label: "个人能力" },
              { id: "history", icon: HistoryIcon, label: "学习历史" },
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
            onClick={() => setServerOpen(true)}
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
            本地交互原型<small>AI 内容为模拟 · 保存在此浏览器</small>
          </div>
          <button
            className="profile"
            aria-label="学习者设置"
            data-tooltip={navExpanded ? undefined : "学习者设置"}
            onClick={() => setModal("settings")}
          >
            <span className="avatar">S</span>
            <span>
              <strong>学习者</strong>
              <small>本地演示身份</small>
            </span>
            <Settings2 size={17} />
          </button>
        </div>
      </aside>
      <main className="workspace">
        <div className="prototype-indicator">
          本地原型 · 模拟 AI
          {!saved && <span className="error">未保存，请导出备份</span>}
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
              {saved ? "已保存到此浏览器" : "存储失败，请导出备份"}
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
                setChatOpen((v) => !v);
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
                setLayout("map");
                setTab("map");
              }}
            >
              <Compass size={15} />
              探索地图
            </button>
            <button
              className={layout === "tree" ? "selected" : ""}
              onClick={() => {
                setLayout("tree");
                setTab("map");
              }}
            >
              <GitBranch size={15} />
              层级结构
            </button>
          </div>
          <div className="view-options">
            {theme !== "game" && <ThemeSwitcher />}
            <button
              className={showDetails ? "text-button on" : "text-button"}
              onClick={() => setShowDetails((v) => !v)}
            >
              <Layers3 size={15} />
              {showDetails ? "收起知识点" : "显示知识点"}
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
          <section className="map-region" aria-label="学习工作区">
            <ThemeBackdrop reduced={reduced || tab !== "map" || asList} />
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
                </div>
                <ReactFlow<FlowSkillNode, Edge>
                  key={`${goal.id}-${layout}`}
                  nodes={nodes}
                  edges={edges}
                  nodeTypes={nodeTypes}
                  edgeTypes={edgeTypes}
                  fitView={
                    layout === "tree" ||
                    (theme !== "water"
                      ? !themeView.viewport
                      : goal.viewStyle !== "water-v1" || !goal.viewport)
                  }
                  defaultViewport={
                    layout === "map"
                      ? theme !== "water"
                        ? themeView.viewport
                        : goal.viewStyle === "water-v1"
                          ? goal.viewport
                          : undefined
                      : undefined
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
                  onNodeClick={(_, n) => select(n.id)}
                  onNodeDragStop={(_, n) => {
                    if (theme !== "water") {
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
                  colorMode={theme === "water" ? "light" : "dark"}
                  onPaneClick={() => setQuery("")}
                >
                  <MiniMap
                    nodeColor={(n) =>
                      (n.data.skill as Skill).kind === "application"
                        ? "#9581c1"
                        : "#508c91"
                    }
                    maskColor={
                      theme === "water"
                        ? "rgba(224,244,232,.65)"
                        : "rgba(18,27,23,.8)"
                    }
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
                  {visible.length} 个节点
                </div>
                {visible.length === 0 && (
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
                      onClick={() => void flow.zoomOut({ duration })}
                    >
                      <ZoomOut size={16} />
                    </button>
                    <span>{Math.round(zoom * 100)}%</span>
                    <button
                      aria-label="放大地图"
                      onClick={() => void flow.zoomIn({ duration })}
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
            {((asList && tab === "map") || tab === "route") && (
              <div className="list-view">
                <div className="section-heading">
                  <span className="eyebrow">
                    {tab === "route"
                      ? "下一步，清晰一点"
                      : "无需拖动，也能探索"}
                  </span>
                  <h2>{tab === "route" ? "你的学习路线" : "知识节点列表"}</h2>
                  <p>
                    {tab === "route"
                      ? "模拟的先修顺序，后续由算法按能力与边界调整。"
                      : "各节点的自述、检查与未开始状态分别显示。"}
                  </p>
                </div>
                {goal.skills
                  .filter((s) => (tab === "route" ? s.kind !== "detail" : true))
                  .map((s, i) => (
                    <button
                      className={`route-item ${selected.id === s.id ? "active" : ""}`}
                      key={s.id}
                      onClick={() => select(s.id)}
                    >
                      <span className="route-index">
                        {String(i + 1).padStart(2, "0")}
                      </span>
                      <span>
                        <strong>{s.title}</strong>
                        <small>
                          {s.kind === "application"
                            ? "可选发展，不是额外必修"
                            : s.kind === "detail"
                              ? "组成知识点"
                              : s.subtitle}
                        </small>
                      </span>
                      <span className={`state-tag ${stateFor(s)}`}>
                        {stateFor(s) === "new"
                          ? "待探索"
                          : stateFor(s) === "reported"
                            ? "自述未验证"
                            : "局部检查通过"}
                      </span>
                      <ChevronRight size={16} />
                    </button>
                  ))}
              </div>
            )}
            {tab === "memory" && (
              <div className="list-view">
                <div className="section-heading">
                  <span className="eyebrow">一个你，多个学习目标</span>
                  <h2>个人能力与证据</h2>
                  <p>
                    在所有领域树之间共享；只有标题与范围精确匹配的演示节点复用状态。
                  </p>
                </div>
                {workspace.events.length === 0 ? (
                  <div className="empty-state">
                    <Fingerprint size={32} />
                    <h3>从一次学习记录开始</h3>
                    <p>记录自述或完成可选检查，形成你的能力证据。</p>
                  </div>
                ) : (
                  workspace.events
                    .slice()
                    .reverse()
                    .map((e) => (
                      <article className="evidence-card" key={e.id}>
                        <span
                          className={`evidence-icon ${e.type === "check" ? "purple" : ""}`}
                        >
                          <CircleDot size={19} />
                        </span>
                        <div>
                          <strong>{e.title}</strong>
                          <small>
                            {e.type === "self-report"
                              ? "自述 · 未独立验证"
                              : e.result
                                ? "模拟检查 · 本题通过"
                                : "模拟检查 · 需要回顾"}
                            <span>覆盖：{e.coverage ?? e.scope}</span>
                          </small>
                          <p>{e.note}</p>
                          <time>{new Date(e.at).toLocaleString("zh-CN")}</time>
                        </div>
                      </article>
                    ))
                )}
              </div>
            )}
            {tab === "history" && (
              <div className="list-view">
                <div className="section-heading">
                  <span className="eyebrow">每一次调整，都有来处</span>
                  <h2>学习与图调整历史</h2>
                  <p>图结构回退不会删除你真实发生过的学习记录。</p>
                  <button className="secondary" onClick={rollback}>
                    <RotateCcw size={15} />
                    预览回退上一版
                  </button>
                </div>
                {workspace.history.filter((h) => h.goalId === goal.id)
                  .length === 0 && (
                  <div className="empty-state">
                    <HistoryIcon size={32} />
                    <h3>这张地图刚刚开始</h3>
                    <p>接受或拒绝一次扩展后，调整历史会出现在这里。</p>
                  </div>
                )}
                {workspace.history
                  .filter((h) => h.goalId === goal.id)
                  .map((h) => (
                    <article className="history-row" key={h.id}>
                      <span className="timeline-dot" />
                      <div>
                        <strong>{h.text}</strong>
                        <time>{new Date(h.at).toLocaleString("zh-CN")}</time>
                      </div>
                    </article>
                  ))}
                {workspace.events
                  .filter((e) => e.goalId === goal.id)
                  .slice()
                  .reverse()
                  .map((e) => (
                    <article className="history-row" key={e.id}>
                      <span className="timeline-dot learning" />
                      <div>
                        <strong>
                          {e.title} ·{" "}
                          {e.type === "self-report"
                            ? "记录自述"
                            : "完成模拟检查"}
                        </strong>
                        <p>{e.note}</p>
                        <time>{new Date(e.at).toLocaleString("zh-CN")}</time>
                      </div>
                    </article>
                  ))}
              </div>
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
            {busy && (
              <div className="job-status" role="status">
                <LoaderCircle size={17} className="spin" />
                {job}
                <span>模拟任务</span>
              </div>
            )}
          </section>
          {rightOpen && (
            <aside className="detail-panel">
              {theme === "game" && <ThemeFrame />}
              <div className="detail-top">
                <span>
                  <span className="live-dot" />
                  节点详情
                </span>
                <button
                  className="icon-button"
                  aria-label="收起节点详情"
                  onClick={() => setRightOpen(false)}
                >
                  <PanelRightClose size={17} />
                </button>
              </div>
              {chatOpen ? (
                <>
                  <div className="chat-heading">
                    <span className="feature-icon">
                      <Sparkles size={22} />
                    </span>
                    <h2>一起想清楚</h2>
                    <p>提问、梳理路线，或换一种讲解方式。</p>
                    <span className="tag amber">模拟对话 · 未接入模型</span>
                  </div>
                  <label className="field-label">
                    你想怎样听讲？
                    <select
                      value={style}
                      onChange={(e) => setStyle(e.target.value)}
                    >
                      <option>用直觉和类比</option>
                      <option>先看代码示例</option>
                      <option>从公式推导</option>
                      <option>苏格拉底式提问</option>
                    </select>
                  </label>
                  <input
                    className="custom-style"
                    aria-label="自定义讲解方式"
                    placeholder="也可以写下自己的讲解偏好"
                    onChange={(e) => {
                      if (e.target.value) setStyle(e.target.value);
                    }}
                  />
                  <div className="chat-messages" aria-live="polite">
                    {messages.length === 0 ? (
                      <div className="chat-welcome">
                        <p>
                          当前讨论：<strong>{selected.title}</strong>
                        </p>
                        <button
                          onClick={() =>
                            setMessage("这个知识点应该怎么开始学？")
                          }
                        >
                          这个知识点应该怎么开始学？
                          <ArrowUpRight size={14} />
                        </button>
                        <button
                          onClick={() => setMessage("我已有的基础足够吗？")}
                        >
                          我已有的基础足够吗？
                          <ArrowUpRight size={14} />
                        </button>
                      </div>
                    ) : (
                      messages.map((m, i) => (
                        <div key={i} className={`chat-bubble ${m.role}`}>
                          <span>
                            {m.role === "assistant" ? "SkillsMap · 模拟" : "你"}
                          </span>
                          <p>{m.text}</p>
                        </div>
                      ))
                    )}
                  </div>
                  <form
                    className="chat-input"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void send();
                    }}
                  >
                    <textarea
                      aria-label="向 AI 提问"
                      placeholder="告诉我，你卡在哪里了…"
                      value={message}
                      onChange={(e) => setMessage(e.target.value)}
                    />
                    <button
                      className="primary"
                      aria-label="发送问题"
                      disabled={busy || !message.trim()}
                    >
                      <Send size={16} />
                    </button>
                  </form>
                  <button
                    className="text-button back-to-details"
                    onClick={() => setChatOpen(false)}
                  >
                    返回节点学习详情
                  </button>
                </>
              ) : (
                <>
                  <div className="node-summary">
                    {theme === "game" && (
                      <div className="detail-game-emblem">
                        <GameIcon skill={selected} />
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
                            l.source === selected.id ||
                            l.target === selected.id,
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
                            {stateFor(selected) === "new"
                              ? "待探索"
                              : stateFor(selected) === "reported"
                                ? "自述未验证"
                                : "局部检查通过"}
                          </span>
                        </div>
                        <p>记录学过的内容，让下一步更贴合你。</p>
                        <div className="learning-buttons">
                          <button className="secondary" onClick={recordReport}>
                            <Check size={15} />
                            我已学过
                          </button>
                          <button className="secondary" onClick={startCheck}>
                            <CircleHelp size={15} />
                            简单自查
                          </button>
                        </div>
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
                        {resourcesFor(selected)
                          .filter(
                            (r) =>
                              resourceType === "全部" ||
                              r.type === resourceType,
                          )
                          .map((r, i) => (
                            <a
                              key={r.url}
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
                                <small>
                                  {r.platform} · {r.difficulty}
                                </small>
                                <p>{r.quality}</p>
                              </div>
                              <ExternalLink size={13} />
                            </a>
                          ))}
                        <button
                          className="text-button resource-info-toggle"
                          onClick={() => setResourceInfo((v) => !v)}
                          aria-expanded={resourceInfo}
                        >
                          来源说明 <ChevronDown size={12} />
                        </button>
                        {resourceInfo && (
                          <div className="resource-notes">
                            {resourcesFor(selected).map((r) => (
                              <p key={r.url}>
                                <strong>{r.platform}</strong>
                                {r.quality}
                              </p>
                            ))}
                          </div>
                        )}
                      </section>
                      <section className="expand-section">
                        <span className="feature-icon">
                          <GitBranch size={20} />
                        </span>
                        <div>
                          <h3>把知识拆得更清楚</h3>
                          <p>你决定探索的深度，每次扩展都先预览。</p>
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
                          onClick={() => setModal("manual")}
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
                        预览同领域树合并
                      </button>
                    </div>
                  ) : (
                    <div className="detail-scroll">
                      <p className="muted">
                        三类关系共同描述学习路径，不把可选方向当成必修。
                      </p>
                      {(
                        ["prerequisite", "composition", "application"] as const
                      ).map((r) => (
                        <section key={r} className="relation-group">
                          <h3>
                            <i style={{ background: colors[r] }} />
                            {relationLabels[r]}
                          </h3>
                          {goal.links
                            .filter(
                              (l) =>
                                l.relation === r &&
                                (l.source === selected.id ||
                                  l.target === selected.id),
                            )
                            .map((l) => {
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
                                          ? "需要先理解"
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
                          {!goal.links.some(
                            (l) =>
                              l.relation === r &&
                              (l.source === selected.id ||
                                l.target === selected.id),
                          ) && <p>当前未定义，可提出补充建议。</p>}
                        </section>
                      ))}
                      <button
                        className="secondary full"
                        onClick={focusSelected}
                      >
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
              )}
            </aside>
          )}
        </div>
      </main>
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
      {(modal === "new" || modal === "edit") && (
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
                <div className="info-box">
                  <Sparkles size={16} />
                  <p>先生成演示路线，之后可以继续调整。</p>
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
                    : "生成演示地图"}
              </button>
            </div>
          </form>
        </Modal>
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
            每行一个知识点，最多添加 6 个。先预览，再由你决定是否加入地图。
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
          <div className="modal-actions">
            <button
              className="primary"
              disabled={!manual.trim()}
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
            导出当前目标的图和相关学习事件。仅包含此浏览器的演示数据。
          </p>
          <div className="export-options">
            <button
              onClick={() => {
                try {
                  exportFile(workspace, "json");
                  notify("已发起 JSON 下载。");
                } catch {
                  notify("下载失败，请检查浏览器设置。");
                }
              }}
            >
              <GitBranch size={24} />
              <strong>技能图 JSON</strong>
              <span>图结构、版本与学习证据</span>
              <Download size={17} />
            </button>
            <button
              onClick={() => {
                try {
                  exportFile(workspace, "markdown");
                  notify("已发起 Markdown 下载。");
                } catch {
                  notify("下载失败，请检查浏览器设置。");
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
          <p className="modal-intro">
            当前领域：{goal.domain}。不会删除原目标和学习记录。合并需先预览。
          </p>
          {workspace.goals
            .filter((g) => g.id !== goal.id && g.domain === goal.domain)
            .map((g) => (
              <button
                className="merge-choice"
                key={g.id}
                onClick={() => merge(g)}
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
              <p>新建一个相同领域的目标后，就可以预览合并。</p>
            </div>
          )}
        </Modal>
      )}
      {modal === "settings" && (
        <Modal title="原型说明与状态设置" onClose={() => setModal(null)}>
          <ThemeSwitcher />
          <a
            className="asset-credits"
            href="/credits.html"
            target="_blank"
            rel="noreferrer"
          >
            素材与组件署名 ↗
          </a>
          <div className="info-box">
            <AlertTriangle size={19} />
            <p>
              当前工作台在此浏览器保存，AI
              内容为模拟。账号空间已接入业务后端，可注册登录并保存到服务器。
            </p>
          </div>
          <label className="field-label">
            模拟服务场景
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value as MockScenario)}
            >
              <option value="normal">正常生成候选</option>
              <option value="timeout">服务超时（保留已有数据）</option>
              <option value="no-source">缺少来源（明确警告）</option>
              <option value="conflict">图版本冲突（阻止接受）</option>
            </select>
          </label>
          <label className="toggle-label">
            <input
              type="checkbox"
              checked={reduced}
              onChange={(e) => setReduced(e.target.checked)}
            />
            减少动效
          </label>
          <div className="boundary-box">
            <strong>当前学习边界</strong>
            <p>{goal.boundary || "尚未补充"}</p>
            <small>起点：{goal.level || "尚未自述"}</small>
            <button
              className="text-button"
              onClick={() => {
                setInput({
                  title: goal.title,
                  purpose: goal.purpose,
                  level: goal.level,
                  boundary: goal.boundary,
                  domain: goal.domain,
                });
                setNewStep(1);
                setModal("edit");
              }}
            >
              修改能力起点与边界
            </button>
          </div>
          <button
            className="secondary full"
            onClick={() => {
              setModal(null);
              setTab("history");
            }}
          >
            <HistoryIcon size={16} />
            查看图版本与学习记录
          </button>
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
