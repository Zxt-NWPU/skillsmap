"""Prepare signed actual-material review sheets; never decide for a human."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from collections.abc import Mapping

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'apps/api/src'),str(ROOT/'algorithms/src'),str(ROOT)]
from skillsmap.core.config import Settings
from skillsmap_algorithms.graph_evolution.review import export_review_package


def resolve_generation_identity(row, report):
    """Use the identity recorded with the candidate; never infer an old provider."""
    for identity in (row.get('generation_identity'), report.get('runtime_identity')):
        if not isinstance(identity, Mapping):
            continue
        provider_id = identity.get('provider_id')
        model = identity.get('model')
        if isinstance(provider_id, str) and provider_id.strip() and isinstance(model, str) and model.strip():
            resolved = {'provider_id': provider_id, 'model': model}
            if isinstance(identity.get('method_version'), str):
                resolved['method_version'] = identity['method_version']
            return resolved

    # Historical reports can still be used when they explicitly recorded both
    # fields. A missing provider must never be filled with the former GLM path.
    provider_id = report.get('provider')
    model = report.get('model')
    if isinstance(provider_id, str) and provider_id.strip() and isinstance(model, str) and model.strip():
        return {'provider_id': provider_id, 'model': model}
    raise ValueError('candidate report has no recorded generation provider and model')


def main():
    if len(sys.argv)!=2:raise SystemExit('Provide an extended-acceptance report.json under artifacts/reports')
    path=Path(sys.argv[1]).resolve()
    if not path.is_relative_to(ROOT/'artifacts/reports'):raise SystemExit('Report path outside workspace reports')
    report=json.loads(path.read_text(encoding='utf-8'))
    materials=json.loads((path.parent/'materials.json').read_text(encoding='utf-8'))
    settings=Settings.environment()
    if len(settings.human_review_key.encode())<32:raise SystemExit('Configure an independent private signing key')
    out=ROOT/'artifacts/reports'/('domain-human-review-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));out.mkdir()
    manifest={'origin_report':str(path.relative_to(ROOT)),'reviewer_assigned':bool(settings.human_review_users),
        'status':'awaiting_actual_human_decisions','cases':[]}
    lines=['# 真实资料领域审核任务','',
        '请实际阅读每个package.json中的原始资料正文，按decision_template逐条给出supported/contradicted/insufficient及精确原文区间。',
        '这些文件只准备任务；没有自动填入通过结论。数据源可访问、JSON合法、模型自述都不能代替语义审核。',
        '同时标注先修是否必要、方向是否正确、all/any/optional是否符合目标，组成和发展关系是否被误作先修。','']
    for row in report.get('domain_cases',[]):
        if not row.get('candidate'):continue
        ids={source['source_id'] for source in row['candidate']['sources']}
        selected=[m for m in materials if m['source_ref']['source_id'] in ids]
        try:
            identity = resolve_generation_identity(row, report)
        except ValueError as error:
            raise SystemExit(f"Cannot prepare review package for {row.get('case_id', '<unknown>')}: {error}") from error
        package=export_review_package(row['candidate'],goal=row['goal'],base_graph=None,materials=selected,
            generation_identity=identity,attestation_key=settings.human_review_key.encode())
        id=row['case_id'];folder=out/id;folder.mkdir()
        (folder/'package.json').write_text(json.dumps(package,ensure_ascii=False,indent=2),encoding='utf-8')
        template={'decisions':package.get('decision_template',[]),'reviewer_notes':{'missing_prerequisites':[],
            'unnecessary_prerequisites':[],'excluded_scope_nodes':[],'direction_errors':[],'relation_type_errors':[]}}
        (folder/'decisions-to-complete.json').write_text(json.dumps(template,ensure_ascii=False,indent=2),encoding='utf-8')
        manifest['cases'].append({'case_id':id,'package_status':package['status'],'claims':len(package['claims']),
            'human_review_status':'not_submitted'})
        lines.extend(['## '+id,'',f"待审包状态：{package['status']}；主张数：{len(package['claims'])}。",'',
            '[原文与逐条主张]('+id+'/package.json) · [需填写决定]('+id+'/decisions-to-complete.json)',''])
        for m in selected:lines.append('- ['+m['source_ref']['title']+']('+m['source_ref']['url']+')')
        lines.append('')
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    print('Prepared actual-material packages; no human decisions submitted')
    print(out.relative_to(ROOT))


if __name__=='__main__':main()
