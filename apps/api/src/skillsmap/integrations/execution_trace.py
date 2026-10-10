"""Small public execution facts, optional third-party API reasoning, never harness private state."""


def check_codes(problems):
    result = []
    for problem in problems:
        text = str(problem).casefold()
        code = (
            "goal_title" if "goal 节点" in text or "目标标题" in text else
            "coverage" if "未覆盖" in text else
            "excluded_topic" if "排除内容" in text else
            "cycle" if any(x in text for x in ("cycle", "循环", "环路")) else
            "application" if "application" in text and "optional" in text else
            "reference" if any(x in text for x in ("source_id", "target_id", "引用", "不存在")) else
            "scope" if "scope" in text or "范围" in text else
            "source" if "source" in text or "来源" in text else "schema"
        )
        if code not in result:
            result.append(code)
    return result[:8]


class ExecutionTrace:
    def __init__(self, limit):
        self.limit = limit
        self.steps = []
        self.on_step = None

    def record(self, stage, attempt, status, codes=(), *, summary=None):
        # One current record per stage/attempt; polling cannot grow it unbounded.
        previous=next((s for s in self.steps if (s['stage'],s['attempt'])==(stage,attempt)),{})
        step = {**previous,**dict(stage=stage, attempt=attempt, status=status, codes=list(codes)[:8])}
        if summary is not None:step['summary']=summary[:500]
        self.steps = [s for s in self.steps if (s["stage"], s["attempt"]) != (stage, attempt)] + [step]
        self.steps = self.steps[-24:]
        if self.on_step:
            self.on_step(self.public())

    def reasoning(self,text):
        if not isinstance(text,str) or not text.strip() or not self.steps:return
        self.steps[-1]={**self.steps[-1],'reasoning_text':text[:65536],'reasoning_truncated':len(text)>65536}
        if self.on_step:self.on_step(self.public())

    def public(self, model_calls=0):
        return dict(max_model_calls=self.limit, model_calls=model_calls,
                    steps=[{**s, "codes": list(s["codes"])} for s in self.steps])
