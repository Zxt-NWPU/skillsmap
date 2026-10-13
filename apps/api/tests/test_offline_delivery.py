"""CI partitions preserve coverage, fail visibly, and core needs no Node runtime."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('offline_delivery',ROOT/'scripts/release/check_delivery.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)


class OfflineDeliveryTests(unittest.TestCase):
    def invoke(self,suite,browser=False,code=0,timeout=False,node=True):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'apps/web').mkdir(parents=True)
            summary=root/'summary.md'
            def run(*args,**kwargs):
                if timeout:raise subprocess.TimeoutExpired(args[0],1)
                return SimpleNamespace(returncode=code,stdout='Synthetic test output\n')
            with patch.object(runner,'ROOT',root),patch.object(sys,'argv',['check_delivery','--suite',suite]+(['--browser'] if browser else [])), \
                 patch.object(runner.shutil,'which',return_value='synthetic-runtime' if node else None), \
                 patch.object(runner.subprocess,'run',side_effect=run),patch.dict(runner.os.environ,{'GITHUB_STEP_SUMMARY':str(summary)}):
                result=runner.main()
            report=json.loads(next(root.glob('artifacts/reports/delivery-*/report.json')).read_text(encoding='utf-8'))
            return result,report,summary.read_text(encoding='utf-8')

    def test_partition_union_is_identical_to_all_and_core_needs_no_node(self):
        _,all,_=self.invoke('all',True);_,core,_=self.invoke('core',node=False);_,web,_=self.invoke('web',True)
        self.assertEqual([r['name'] for r in all['checks']], [r['name'] for r in core['checks']+web['checks']])
        self.assertFalse(set(r['name'] for r in core['checks']) & set(r['name'] for r in web['checks']))

    def test_failure_and_timeout_remain_nonzero_in_report_and_summary(self):
        for code,timeout,expected in [(1,False,1),(0,True,124)]:
            result,report,summary=self.invoke('web',code=code,timeout=timeout)
            self.assertEqual(result,1);self.assertEqual(report['checks'][0]['exit_code'],expected)
            self.assertIn('FAIL ('+str(expected)+')',summary)

    def test_browser_in_core_is_rejected_not_silently_skipped(self):
        with patch.object(sys,'argv',['check_delivery','--suite','core','--browser']):
            with self.assertRaises(SystemExit) as raised:runner.main()
        self.assertEqual(raised.exception.code,2)
