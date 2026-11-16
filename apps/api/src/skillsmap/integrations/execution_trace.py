"""Small public execution facts, optional third-party API reasoning, never harness private state."""


def public_codes(codes):
    """Keep private validator details out of the versioned public code enum."""
    from skillsmap.core.contracts import shared
    allowed=shared.SCHEMA['$defs']['ExecutionStep']['properties']['codes']['items']['enum']
    result=[]
    for code in codes:
        value=code if code in allowed else 'learning_scope' if str(code).startswith('practice_') else 'schema'
        if value not in result:result.append(value)
    return result[:8]


def public_execution(value, *, include_reasoning=True):
    """Read-time compatibility for stored internal codes, without rewriting history."""
    hidden = set() if include_reasoning else {'reasoning_text', 'reasoning_truncated', 'summary'}
    return {**value,'steps':[{**{k:v for k,v in step.items() if k not in hidden},
                            'codes':public_codes(step['codes'])} for step in value['steps']]}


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
        step = {**previous,**dict(stage=stage, attempt=attempt, status=status, codes=public_codes(codes))}
        if summary is not None:step['summary']=summary[:500]
        self.steps = [s for s in self.steps if (s["stage"], s["attempt"]) != (stage, attempt)] + [step]
        self.steps = self.steps[-24:]
        if self.on_step:
            self.on_step(self.public())

    def reasoning(self,text):
        if not isinstance(text,str) or not text.strip() or not self.steps:return
        if len(text.encode('utf-8'))>2_000_000:
            from skillsmap.core.errors import ApiFailure
            raise ApiFailure('JOB_FAILED','这轮内容过大，暂时无法保存。已有内容已保留。',502,
                             stage='text',reason='invalid_output')
        if self.steps[-1].get('reasoning_text')==text:return
        self.steps[-1]={**self.steps[-1],'reasoning_text':text,'reasoning_truncated':False}
        if self.on_step:self.on_step(self.public())

    def public(self, model_calls=0):
        return public_execution(dict(max_model_calls=self.limit, model_calls=model_calls,
                    steps=[{**s, "codes": list(s["codes"])} for s in self.steps]))
