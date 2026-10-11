import type { Scope } from "../../../../../packages/contracts/api/contracts";
export type Relation = "prerequisite" | "composition" | "application";
export type Skill = {
  id: string;
  title: string;
  subtitle: string;
  description: string;
  kind: "foundation" | "topic" | "goal" | "application" | "detail";
  parent?: string;
  scope: string;
  evidenceKey?: string;
  scopeDetails?: Scope;
  position: { x: number; y: number };
  minutes: string;
};
export type Link = {
  id: string;
  source: string;
  target: string;
  relation: Relation;
  requirement?: "required" | "optional";
  prerequisite_group?: { group_id: string; rule: "all" | "any" } | null;
};
export type Resource = {
  title: string;
  url: string;
  platform: string;
  type: string;
  difficulty: string;
  quality: string;
};
export type Snapshot = {
  version: number;
  skills: Skill[];
  links: Link[];
  reason: string;
};
export type Goal = {
  id: string;
  title: string;
  domain: string;
  purpose: string;
  level: string;
  boundary: string;
  version: number;
  skills: Skill[];
  links: Link[];
  snapshots: Snapshot[];
  viewport?: { x: number; y: number; zoom: number };
  viewStyle?: "water-v1";
};
export type LearnerEvent = {
  id: string;
  goalId: string;
  nodeId: string;
  title: string;
  scope: string;
  evidenceKey?: string;
  scopeDetails?: Scope;
  coverage?: string;
  type: "self-report" | "check";
  result?: boolean;
  note: string;
  at: string;
  supersedesEventId?: string | null;
  gradingMode?: "mock" | "deterministic" | "model_reviewed" | "human_reviewed";
};
export type History = { id: string; goalId: string; text: string; at: string };
export type Workspace = {
  schemaVersion: 1;
  goals: Goal[];
  activeGoalId: string;
  events: LearnerEvent[];
  history: History[];
};
export type Proposal = {
  id: string;
  goalId: string;
  baseVersion: number;
  type: "expand" | "merge" | "rollback";
  title: string;
  skills: Skill[];
  links: Link[];
  reason: string;
  targetVersion?: number;
};
export const relationLabels: Record<Relation, string> = {
  prerequisite: "先修路径",
  composition: "知识组成",
  application: "发展与应用",
};
export const uid = () => crypto.randomUUID();

function skill(
  id: string,
  title: string,
  subtitle: string,
  kind: Skill["kind"],
  x: number,
  y: number,
  description: string,
  parent?: string,
): Skill {
  return {
    id,
    title,
    subtitle,
    kind,
    position: { x, y },
    description,
    parent,
    scope: title,
    minutes: kind === "application" ? "实践方向" : "按你的节奏",
  };
}
function link(source: string, target: string, relation: Relation): Link {
  return { id: `${source}-${target}`, source, target, relation };
}

export function createGoal(
  title = "理解并应用大模型",
  purpose = "做出自己的 AI 应用",
  level = "会一点 Python，数学需要补基础",
  boundary = "先掌握应用与原理，暂不训练基础模型",
  domain = "人工智能",
): Goal {
  const id = uid();
  const llm = /大模型|人工智能|AI|机器学习/i.test(title);
  const web = /前端|网页|web|react/i.test(title);
  const topics = llm
    ? [
        "Python 基础",
        "线性代数",
        "机器学习",
        "深度学习",
        "Transformer",
        title,
        "AI 智能体",
        "模型微调",
        "多模态应用",
      ]
    : web
      ? [
          "HTML 与 CSS",
          "JavaScript",
          "TypeScript",
          "React 组件",
          "状态与数据",
          title,
          "交互可视化",
          "全栈应用",
          "性能与可访问性",
        ]
      : [
          "现有经验梳理",
          "核心概念",
          "基础练习",
          "关键方法",
          "综合实践",
          title,
          "项目应用",
          "进阶研究",
          "跨领域结合",
        ];
  const defs = llm
    ? [
        "变量、函数、集合与数组运算，支撑后续数据处理。",
        "向量、矩阵与线性变换；先理解几何意义。",
        "损失、训练与泛化，建立模型学习的直觉。",
        "神经网络、梯度与反向传播，理解表示学习。",
        "从注意力到序列建模，理解现代语言模型的核心结构。",
        "连接原理与应用：理解模型能力、限制与使用边界。",
        "用工具调用与流程协调完成具体任务。",
        "在可用数据和算力条件下适配模型。",
        "将文本、图像等模态组合成具体应用。",
      ]
    : topics.map(
        (t) =>
          `围绕“${t}”确认范围、完成练习，再进入下一步。此内容为演示骨架，需由真实算法与用户共同打磨。`,
      );
  const kinds: Skill["kind"][] = [
    "foundation",
    "foundation",
    "topic",
    "topic",
    "topic",
    "goal",
    "application",
    "application",
    "application",
  ];
  const positions = [
    [0, 160],
    [0, 410],
    [300, 160],
    [300, 410],
    [600, 280],
    [920, 280],
    [1230, 40],
    [1290, 280],
    [1230, 520],
  ];
  const skills = topics.map((t, i) =>
    skill(
      `${id}:s${i}`,
      t,
      [
        "起点 · 基础",
        "起点 · 基础",
        "学习主题",
        "学习主题",
        "当前推荐",
        "学习目标",
        "可选 · 应用",
        "可选 · 深入",
        "可选 · 拓展",
      ][i],
      kinds[i],
      positions[i][0],
      positions[i][1],
      defs[i],
    ),
  );
  const children = llm
    ? ["注意力机制", "位置编码", "编码器与解码器"]
    : web
      ? ["异步请求", "缓存与同步", "组件数据流"]
      : ["方法拆解", "局部练习", "概念边界"];
  children.forEach((t, i) =>
    skills.push(
      skill(
        `${id}:d${i}`,
        t,
        "组成知识点",
        "detail",
        560 + i * 190,
        680,
        `只覆盖“${t}”这一局部范围。父主题的学习记录不会自动继承到此节点。`,
        skills[4].id,
      ),
    ),
  );
  const s = (i: number) => skills[i].id;
  const links = [
    link(s(0), s(2), "prerequisite"),
    link(s(1), s(3), "prerequisite"),
    link(s(2), s(4), "prerequisite"),
    link(s(3), s(4), "prerequisite"),
    link(s(4), s(5), "prerequisite"),
    ...[6, 7, 8].map((i) => link(s(5), s(i), "application")),
    ...[9, 10, 11].map((i) => link(s(4), s(i), "composition")),
  ];
  return {
    id,
    title,
    purpose,
    level,
    boundary,
    domain,
    version: 1,
    skills,
    links,
    snapshots: [{ version: 1, skills, links, reason: "初始演示图" }],
  };
}

export function seedWorkspace(): Workspace {
  const a = createGoal();
  const b = createGoal(
    "构建交互式网页",
    "开发自己的网页作品",
    "熟悉基础 HTML",
    "先做前端，后接业务 API",
    "Web 开发",
  );
  return {
    schemaVersion: 1,
    goals: [a, b],
    activeGoalId: a.id,
    events: [
      {
        id: uid(),
        goalId: a.id,
        nodeId: a.skills[0].id,
        title: a.skills[0].title,
        scope: a.skills[0].scope,
        type: "self-report",
        note: "演示记录：已学过变量、函数与集合",
        at: new Date().toISOString(),
      },
    ],
    history: [],
  };
}

export function makeExpansion(
  goal: Goal,
  node: Skill,
  names?: string[],
): Proposal {
  const titles =
    names ??
    (/Transformer/.test(node.title)
      ? ["多头注意力", "残差连接与归一化", "训练与推理的区别"]
      : [
          `${node.title}的核心概念`,
          `${node.title}的动手练习`,
          `${node.title}的常见误区`,
        ]);
  const existing = goal.skills.filter((s) => s.parent === node.id);
  const nextRow = Math.max(
    node.position.y + 260,
    ...existing.map((s) => s.position.y + 210),
  );
  const skills = titles.map((t, i) =>
    skill(
      `${goal.id}:new:${uid()}`,
      t,
      "新增 · 组成知识点",
      "detail",
      node.position.x + ((i % 3) - 1) * 230,
      nextRow + Math.floor(i / 3) * 210,
      `这是模拟的细分候选，只覆盖“${t}”。接受前不会改变正式图。`,
      node.id,
    ),
  );
  return {
    id: uid(),
    goalId: goal.id,
    baseVersion: goal.version,
    type: "expand",
    title: `细分「${node.title}」`,
    skills,
    links: skills.map((s) => link(node.id, s.id, "composition")),
    reason: names
      ? "来自你的手动编辑，尚无外部来源核验。"
      : "模拟 AI 建议：按概念、练习与误区补充局部学习过程。尚未接入真实模型及来源核验。",
  };
}

export function acceptProposal(
  workspace: Workspace,
  proposal: Proposal,
): Workspace {
  const goal = workspace.goals.find((g) => g.id === proposal.goalId);
  if (!goal || goal.version !== proposal.baseVersion)
    throw new Error("图版本已变化，请重新生成预览。");
  let skills: Skill[], links: Link[];
  if (proposal.type === "rollback") {
    const snapshot = goal.snapshots.find(
      (s) => s.version === proposal.targetVersion,
    );
    if (!snapshot) throw new Error("找不到历史图。");
    skills = snapshot.skills;
    links = snapshot.links;
  } else {
    skills = [...goal.skills, ...proposal.skills];
    links = [...goal.links, ...proposal.links];
  }
  const ids = new Set(skills.map((s) => s.id));
  if (
    ids.size !== skills.length ||
    links.some((l) => !ids.has(l.source) || !ids.has(l.target))
  )
    throw new Error("候选结构无效，未保存。");
  const next = {
    ...goal,
    skills,
    links,
    version: goal.version + 1,
    snapshots: [
      ...goal.snapshots,
      { version: goal.version + 1, skills, links, reason: proposal.title },
    ],
  };
  return {
    ...workspace,
    goals: workspace.goals.map((g) => (g.id === goal.id ? next : g)),
    history: [
      {
        id: uid(),
        goalId: goal.id,
        text: `${proposal.title} · 已接受，图版本 v${next.version}`,
        at: new Date().toISOString(),
      },
      ...workspace.history,
    ],
  };
}

export function resourcesFor(node: Skill): Resource[] {
  const isCode = /Python/.test(node.title),
    isWeb = /HTML|CSS|JavaScript|TypeScript|React|网页/.test(node.title);
  const isAI =
    /大模型|注意力|Transformer|学习|智能体|微调|多模态|编码|归一化/.test(
      node.title,
    ) && !node.title.includes("摄影");
  const official = isCode
    ? {
        title: "Python 官方教程",
        url: "https://docs.python.org/zh-cn/3/tutorial/",
        platform: "Python Docs",
      }
    : isWeb
      ? {
          title: "MDN Web 开发学习区",
          url: "https://developer.mozilla.org/zh-CN/docs/Learn_web_development",
          platform: "MDN",
        }
      : {
          title: "Hugging Face LLM Course",
          url: "https://huggingface.co/learn/llm-course/chapter1/1",
          platform: "Hugging Face",
        };
  return [
    ...(isCode || isWeb || isAI
      ? [
          {
            ...official,
            type: "文档",
            difficulty: isCode ? "基础" : isWeb ? "基础至进阶" : "进阶",
            quality: "官方维护；作为候选资源，尚未实时核验适配度",
          },
        ]
      : []),
    {
      title: `在 B 站查找「${node.title}」`,
      url: `https://search.bilibili.com/all?keyword=${encodeURIComponent(node.title)}`,
      platform: "Bilibili",
      type: "视频检索",
      difficulty: "待确认",
      quality: "搜索入口；未筛选具体课程，不表示质量推荐",
    },
    {
      title: `在 GitHub 探索「${node.title}」`,
      url: `https://github.com/search?q=${encodeURIComponent(node.title)}&type=repositories`,
      platform: "GitHub",
      type: "代码检索",
      difficulty: "待确认",
      quality: "搜索入口；项目质量与许可证需逐项核验",
    },
  ];
}

export function checkFor(node: Skill) {
  if (/Transformer|注意力/.test(node.title))
    return {
      coverage: "注意力机制的基本作用",
      question: "注意力机制主要帮助模型做什么？",
      options: [
        "根据当前输入，动态关注相关位置",
        "把所有词固定为相同权重",
        "直接证明模型答案正确",
      ],
      correct: 0,
      explanation:
        "注意力会根据输入计算位置之间的关联。答对这道题仅支持该概念的局部理解，不能代表整个 Transformer 已掌握。",
    };
  if (/Python/.test(node.title))
    return {
      coverage: "Python 字典的基本用途",
      question: "在 Python 中，哪种结构适合保存键与值的对应关系？",
      options: ["列表 list", "字典 dict", "只有字符串 str"],
      correct: 1,
      explanation:
        "字典用键索引值；本题只覆盖字典这一局部概念，不评价全部 Python 能力。",
    };
  return {
    coverage: "通用学习证据意识（不评价领域能力）",
    question: "面对一个刚学到的概念，哪种行为更能提供可检查的学习证据？",
    options: [
      "只记住它的名称",
      "完成一个小例子并解释为何这样做",
      "把全部子知识点都标记完成",
    ],
    correct: 1,
    explanation:
      "完成例子并解释方法能提供更多局部证据。这是通用演示题，不是该领域的真实掌握度评估。",
  };
}
