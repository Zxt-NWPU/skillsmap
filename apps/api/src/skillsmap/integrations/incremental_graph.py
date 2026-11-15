"""Cloud graph generation emits compact commands; the server builds the graph."""
from copy import deepcopy
import json
from skillsmap.core.config import ROOT
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.services.graph_commands import GraphCommands


def generate_commands(wrapper, request, initial=False):
    from skillsmap_algorithms.graph_generation.provider import ModelOutputError
    from skillsmap.integrations.ai_provider import AIRequestCancelled
    schema=json.loads((ROOT/'packages/contracts/schemas/skillsmap.schema.json').read_text(encoding='utf-8'))['$defs']
    def inline(value):
        if isinstance(value,dict):
            if '$ref' in value:return inline(schema[value['$ref'].split('/')[-1]])
            return {k:inline(v) for k,v in value.items()}
        if isinstance(value,list):return [inline(v) for v in value]
        return value
    base=request.get('current_graph');goal=request['goal']
    catalog=wrapper.source_catalog(request)
    selected=request.get('node_id') or (request.get('change') or {}).get('node_id')
    reader=GraphCommands(goal,base)
    context={k:deepcopy(v) for k,v in request.items() if k not in ('current_graph','materials')}
    context.update(current_graph=reader.read(selected or ''),source_catalog=catalog,
        output_schema={'type':'object','properties':{'commands':inline(schema['GraphCommands']),
            'reason':{'type':'string','minLength':1,'maxLength':2000}},'required':['commands','reason'],'additionalProperties':False},
        size_guidance='只描述本轮变化。返回commands与reason，不输出nodes、edges或完整地图。后端生成节点和关系ID、补充结构并删除关联关系。新增节点key可作为同批次关系的端点。目标节点由后端保留；根节点ID在current_graph中。首版按目标创建合适分支，后续只扩展相关分支。每批最多100个操作。已有节点仅修改title/description/资料，范围变化用新节点替换并保留旧学习记录。资料仅引用source_catalog中的source_ids。')
    prior=None;review=False;final_review_reserved=False
    # A first valid draft on the final generation attempt still needs its
    # mandatory review. Reserve at most one extra call solely for that case.
    if type(getattr(wrapper.provider,'max_attempts',None)) is int:
        wrapper.provider.max_attempts=max(wrapper.provider.max_attempts,wrapper.max_attempts+1)
    wrapper.trace.limit=max(wrapper.trace.limit,wrapper.max_attempts+1)
    for attempt in range(1,wrapper.max_attempts+2):
        if attempt>wrapper.max_attempts and not final_review_reserved:break
        if wrapper.cancelled and wrapper.cancelled.is_set():raise AIRequestCancelled()
        stage='review' if review else 'generation';wrapper.trace.record(stage,attempt,'running')
        try:
            value=wrapper.provider.generate(context) if initial else wrapper.provider.propose(context)
            validate(value,'GraphCommandModelOutput')
            # Each review compiles against the same base; commands never double-apply.
            buffer=GraphCommands(goal,reader.graph if initial else base);buffer.apply(value['commands'],catalog.values())
            result=dict(nodes=buffer.graph['nodes'],edges=buffer.graph['edges'],sources=buffer.graph['sources'],
                reason=value['reason'],warnings=[],claim_checks=[],is_test_fixture=False)
            if initial:
                problems=wrapper.generation_problems(result,request)
            else:
                result=dict(operations=buffer.delta(),sources=buffer.graph['sources'],source_versions=deepcopy(request.get('source_versions',[])),
                    node_mappings=[],reason=value['reason'],warnings=[],claim_checks=[],is_test_fixture=False)
                problems=wrapper.revision_shape_problems(result,request)
            if problems:raise ValueError('; '.join(problems))
        except ApiFailure as error:
            if error.code not in ('VALIDATION_FAILED','INVALID_GRAPH') and not getattr(error,'repairable_output',False):
                wrapper.trace.record(stage,attempt,'failed',['provider']);raise
            cause=error.__cause__
            # jsonschema messages can embed the entire rejected graph/array.
            # Return the violated field and constraint, preserving compact repair.
            if hasattr(cause,'validator'):
                problems=[f"字段 {'.'.join(map(str,cause.absolute_path)) or '(root)'} 不符合 {cause.validator}：{cause.validator_value}"]
            else:problems=[error.message]
            value=None
        except (ValueError,TypeError,KeyError) as error:
            problems=[str(error)];value=None
        if value is None:
            wrapper.trace.record(stage,attempt,'failed',['schema'])
            context.update(previous_draft=prior,correction_required=problems,repair_instruction='只修正本轮命令，不能重写整张地图。')
            continue
        wrapper.trace.record(stage,attempt,'passed')
        if review:
            wrapper.successful_drafts+=1
            return result
        review=True;prior=deepcopy(value)
        final_review_reserved=attempt==wrapper.max_attempts
        context.update(self_review=True,previous_draft=prior)
    raise ModelOutputError('Incremental graph commands invalid after bounded repair')
