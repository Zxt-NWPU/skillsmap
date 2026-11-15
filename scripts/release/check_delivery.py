"""Reproducible offline delivery checks; never enables cloud/live tests."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('all','core','web'), default='all', help='Partition identical checks for parallel CI jobs')
    parser.add_argument('--browser', action='store_true', help='Run intercepted browser fixtures against an existing Vite server')
    parser.add_argument('--postgres', action='store_true', help='Run synthetic flows on an explicit local dedicated _tests database')
    parser.add_argument('--experience', action='store_true', help='Run real HTTP + UI only against the isolated offline experience profile')
    args = parser.parse_args()
    node = shutil.which('node')
    npm = shutil.which('npm.cmd') if os.name == 'nt' else shutil.which('npm')
    if args.suite != 'core' and (not node or not npm):
        raise SystemExit('Node.js and npm must be on PATH')
    if args.suite == 'core' and (args.browser or args.experience):
        parser.error('Browser/experience checks require --suite web or all')
    if args.suite == 'web' and args.postgres:
        parser.error('PostgreSQL checks require --suite core or all')
    env = dict(os.environ)
    # Older browser fixtures use WEB_TEST_URL; keep both names on one isolated server.
    test_url = env.get('SKILLSMAP_TEST_URL') or env.get('SKILLSMAP_WEB_TEST_URL')
    if test_url:
        env.setdefault('SKILLSMAP_TEST_URL', test_url)
        env.setdefault('SKILLSMAP_WEB_TEST_URL', test_url)
    env['PYTHONPATH'] = os.pathsep.join(str(ROOT / p) for p in ('apps/api/src','apps/api/tests','algorithms/src','.'))
    if args.postgres:
        from sqlalchemy.engine import make_url
        try:
            database = make_url(env.get('SKILLSMAP_TEST_DATABASE_URL',''))
            safe = database.drivername.startswith('postgresql') and (database.database or '').endswith('_tests') and database.host in ('127.0.0.1','localhost','::1')
        except Exception:
            safe = False
        if not safe:
            raise SystemExit('Set SKILLSMAP_TEST_DATABASE_URL to a dedicated LOCAL PostgreSQL _tests database')
    checks = [
        ('api', [sys.executable,'scripts/dev/run_api_tests.py','--fast-passwords'], ROOT),
        ('auth-default', [sys.executable,'scripts/dev/run_api_tests.py','--pattern','test_experience_profile.py'], ROOT),
        ('algorithms', [sys.executable,'-m','unittest','discover','-s','algorithms/tests'], ROOT),
        ('active-diagnosis-benchmark', [sys.executable,'algorithms/evaluation/run_active_diagnosis_benchmark.py'], ROOT),
        ('contracts', [sys.executable,'-m','unittest','discover','-s','tests/contracts'], ROOT),
        ('generated-contracts', [sys.executable,'scripts/dev/generate_contract_types.py','--check'], ROOT),
        ('structure', [sys.executable,'scripts/dev/verify_structure.py'], ROOT),
        ('web-build', [npm,'run','build'], ROOT / 'apps/web'),
    ]
    checks = checks[:7] if args.suite == 'core' else checks[7:] if args.suite == 'web' else checks
    if args.suite != 'core':
        checks.append(('cloud-proxy', [npm, 'run', 'verify:cloud-proxy'], ROOT / 'apps/web'))
    if args.postgres:
        for name, pattern in [('postgres-api','*api.py'),('postgres-b','test_member_b_integration.py')]:
            checks.append((name,[sys.executable,'-m','unittest','discover','-s','tests/integration','-p',pattern],ROOT))
        checks.append(('postgres-evidence',[sys.executable,'-m','unittest','discover','-s','tests/integration','-p','test_evidence_workflow.py'],ROOT))
    if args.browser:
        for name, script, strip in [
            ('candidate-model','candidate-review-model.mjs',True),
            ('candidate-browser','candidate-review.mjs',False),
            ('ai-browser','ai-assistant.mjs',False),
            ('markdown-browser','ai-markdown.mjs',False),
            ('job-outcome-browser','job-outcomes.mjs',False),
            ('theme-surfaces-browser','theme-surfaces.mjs',False),
            ('lumen-showcase-browser','lumen-showcase.mjs',False),
            ('node-focus-browser','node-focus.mjs',False),
            ('game-showcase-browser','game-showcase.mjs',False),
            ('modal-layout-browser','modal-layout.mjs',False),
            ('handoff-browser','a-handoff.mjs',False),
            ('agent-browser','agent-workspace.mjs',False),
            ('agent-round-folding-browser','agent-round-folding.mjs',False),
            ('execution-display-model','execution-display-model.mjs',True),
            ('agent-request-id-model','agent-request-id-model.mjs',True),
            ('agent-delivery-recovery-browser','agent-delivery-recovery.mjs',False),
            ('answer-text-model','answer-text-model.mjs',True),
            ('assistant-wire-browser','assistant-wire.mjs',False),
            ('practice-draft-model','practice-draft-model.mjs',True),
            ('learning-queue-model','learning-queue-model.mjs',True),
            ('node-handles-model','node-handles-model.mjs',True),
            ('agent-autonomous-browser','agent-autonomous.mjs',False),
            ('agent-read-recovery-browser','agent-autonomous.mjs',False),
            ('agent-learning-browser','agent-learning.mjs',False),
            ('service-resources-merge-browser','service-resources-merge.mjs',False),
            ('service-resources-merge-low-power-browser','service-resources-merge.mjs',False),
            ('learning-footprints-browser','learning-footprints.mjs',False),
            ('learning-footprints-low-power-browser','learning-footprints.mjs',False),
            ('learning-discovery-browser','learning-discovery.mjs',False),
            ('learning-discovery-low-power-browser','learning-discovery.mjs',False),
            ('agent-low-power-browser','agent-workspace.mjs',False),
            ('agent-learning-low-power-browser','agent-learning.mjs',False),
            ('export-model','account-export-model.mjs',True),
            ('workspace-navigation-browser','workspace-navigation.mjs',False),
            ('learner-position-browser','learner-position.mjs',False),
            ('bounded-agent-browser','agent-workbench.mjs',False),
            ('evidence-browser','evidence-workspace.mjs',False),
        ]:
            checks.append((name,[node,*(['--experimental-strip-types'] if strip else []),'tests/'+script],ROOT/'apps/web'))
    if args.experience:
        checks.append(('blank-account-experience',[node,'tests/blank-account-experience.mjs'],ROOT/'apps/web'))
    out = ROOT/'artifacts/reports'/('delivery-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True)
    results=[]
    for name, command, cwd in checks:
        # Fixed command allowlist: no live-model tests, package install or deploy.
        try:
            check_env={**env,'SKILLSMAP_TEST_ARTIFACT_DIR':str(out/name)}
            # These two component/API harnesses import TS source deliberately.
            # Other browser checks can run against the immutable compiled preview.
            if name in ('handoff-browser','agent-round-folding-browser') and env.get('SKILLSMAP_DEV_TEST_URL'):
                check_env.update(SKILLSMAP_TEST_URL=env['SKILLSMAP_DEV_TEST_URL'],SKILLSMAP_WEB_TEST_URL=env['SKILLSMAP_DEV_TEST_URL'])
            if 'low-power' in name:check_env['SKILLSMAP_TEST_LOW_POWER']='true'
            if name=='agent-read-recovery-browser':
                check_env.update(SKILLSMAP_TEST_SYNC_FAILURES='5',SKILLSMAP_TEST_SYNC_OFFLINE='true')
            result = subprocess.run(command,cwd=cwd,env=check_env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                    text=True,encoding='utf-8',errors='replace',timeout=900 if name=='api' else 300)
            code, output = result.returncode, result.stdout
        except subprocess.TimeoutExpired:
            code, output = 124, 'Check timed out; partial output intentionally omitted.\n'
        (out/(name+'.log')).write_text(output,encoding='utf-8')
        results.append(dict(name=name,exit_code=code,command=command,log=name+'.log'))
        print(('PASS ' if code == 0 else 'FAIL ')+name,flush=True)
    (out/'report.json').write_text(json.dumps(dict(offline=True,suite=args.suite,isolated_experience=args.experience,checks=results),ensure_ascii=False,indent=2),encoding='utf-8')
    if env.get('GITHUB_STEP_SUMMARY'):
        with open(env['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as summary:
            summary.write('### Offline '+args.suite+'\n\n| Check | Result |\n| --- | --- |\n'+
                ''.join('| '+r['name']+' | '+('PASS' if r['exit_code']==0 else 'FAIL ('+str(r['exit_code'])+')')+' |\n' for r in results))
    print('Report: '+str(out.relative_to(ROOT)))
    return int(any(r['exit_code'] for r in results))


if __name__ == '__main__':
    raise SystemExit(main())
