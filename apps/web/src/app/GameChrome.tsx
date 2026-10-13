import {
  ArrowUpRight,
  BookOpen,
  Compass,
  MessageCirclePlus,
  Trash2,
  Fingerprint,
  GitBranch,
  History,
  Map,
  Plus,
  Settings2,
  Sparkles,
} from "lucide-react";
import type { Goal, Skill } from "../features/skill-map/skill-graph";
import { BRAND } from "../shared/lib/brand";
type Tab = "map" | "route" | "memory" | "history";
type Props = {
  goal: Goal;
  goals: Goal[];
  tab: Tab;
  busy: boolean;
  next?: Skill;
  reviews?: {id:string;title:string}[];
  onReview?: (id:string) => void;
  onTab: (tab: Tab) => void;
  onGoal: (id: string) => void;
  onNew: () => void;
  onAccount: () => void;
  onSettings: () => void;
  onDeleteGoal: (id: string) => void;
  onChat: () => void;
  onNext: () => void;
};
export default function GameChrome(p: Props) {
  return (
    <>
      <header className="game-header">
        <a
          className="game-brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            p.onTab("map");
          }}
        >
          <span>
            <GitBranch size={25} />
          </span>
          <div>
            {BRAND.wordmark}<small>{BRAND.name} · {BRAND.tagline}</small>
          </div>
        </a>
        <nav className="game-workbench" aria-label="工作台导航">
          {(
            [
              { id: "map", icon: Map, label: "技能地图" },
              { id: "memory", icon: Fingerprint, label: "个人记忆" },
              { id: "history", icon: History, label: "对话管理" },
            ] as const
          ).map((n) => (
            <button
              key={n.id}
              className={p.tab === n.id ? "active" : ""}
              aria-label={n.label}
              title={n.label}
              aria-current={p.tab === n.id ? "page" : undefined}
              onClick={() => p.onTab(n.id)}
            >
              <n.icon size={15} />
              <span>{n.label}</span>
            </button>
          ))}
        </nav>
        <div className="game-header-actions">
          <button
            className="game-agent-toggle"
            aria-label="与 AI 一起规划"
            title="打开对话"
            onClick={p.onChat}
          >
            <MessageCirclePlus size={21} />
          </button>
          <button aria-label="账号空间" onClick={p.onAccount}>
            <Fingerprint size={19} />
          </button>
          <button aria-label="显示设置" onClick={p.onSettings}>
            <Settings2 size={19} />
          </button>
        </div>
      </header>
      <section className="game-intro">
        <div className="atlas-eyebrow">PERSONAL SKILL ATLAS</div>
        <h1>
          每一步，
          <br />
          都通向更远。
        </h1>
        <p>循着自己的起点，探索下一种可能。</p>
        <div className="atlas-goal">
          <Compass size={20} />
          <div>
            <small>当前学习目标</small>
            <h2>{p.goal.title}</h2>
          </div>
        </div>
        <div className="atlas-domains">
          <div className="atlas-section-label">
            <span>探索领域</span>
            <span>{String(p.goals.length).padStart(2, "0")}</span>
          </div>
          {p.goals.map((g) => (
            <div className="atlas-domain-row" key={g.id}>
            <button
              key={g.id}
              disabled={p.busy}
              className={g.id === p.goal.id ? "active" : ""}
              aria-label={`${g.title} ${g.domain} · ${g.skills.length} 个节点`}
              onClick={() => p.onGoal(g.id)}
            >
              <span className="atlas-domain-icon">
                <GitBranch size={19} />
              </span>
              <div>
                <strong>{g.domain}</strong>
                <small>{g.title}</small>
              </div>
              <ArrowUpRight size={14} />
            </button>
            <button className="domain-delete" aria-label={`删除领域 ${g.title}`} disabled={p.busy}
              onClick={() => p.onDeleteGoal(g.id)}><Trash2 size={14}/></button>
            </div>
          ))}
          <button
            className="atlas-add"
            disabled={p.busy}
            aria-label="创建学习目标"
            onClick={p.onNew}
          >
            <Plus size={15} />
            探索其他领域
          </button>
        </div>
        <button
          className="atlas-journey"
          aria-label="查看下一站"
          onClick={p.onNext}
          disabled={!p.next}
        >
          <Sparkles size={17} />
            <small>下一站 · 现在学习</small>
          <strong>{p.next?.title ?? "继续探索你的目标"}</strong>
          <ArrowUpRight size={16} />
          <span className="atlas-journey-line" />
        </button>
        {Boolean(p.reviews?.length) && <section className="atlas-reviews" aria-label="待巩固知识点">
          <div className="atlas-section-label"><span>待巩固</span></div>
          {p.reviews?.map(item=><button key={item.id} disabled={p.busy} aria-label={`巩固 ${item.title}`}
            onClick={()=>p.onReview?.(item.id)}><span>{item.title}</span><ArrowUpRight size={14}/></button>)}
        </section>}
        <button
          className="atlas-plan"
          aria-label="与 AI 一起规划"
          onClick={p.onChat}
        >
          <BookOpen size={16} />与 AI 一起规划
          <ArrowUpRight size={14} />
        </button>
      </section>
    </>
  );
}
