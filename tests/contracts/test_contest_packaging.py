import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('contest_bundle',ROOT/'scripts/release/build_contest_bundle.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class ContestPackagingTests(unittest.TestCase):
    def test_public_source_and_examples(self):
        for p in ('apps/api/src/skillsmap/main.py','apps/web/src/themes/lumen/theme.ts','deploy/local/.env.review.example','Dockerfile','docs/算法设计/规则练习支持矩阵.md','docs/算法设计/规则题目来源与范围核验.md'):
            self.assertTrue(module.allowed(p),p)

    def test_private_files_not_allowed(self):
        for p in ('deploy/local/.env','deploy/local/.env.backup','apps/api/user.private.json','apps/api/user.db','apps/web/node_modules/pkg/index.js','apps/web_B/App.tsx','runtime/storage/a.db','AGENTS.md','docs/开发协作/说明.md'):
            self.assertFalse(module.allowed(p),p)

    def test_paths_cannot_escape_or_use_windows_drives(self):
        for p in ('../apps/web/x','/apps/web/x','C:/apps/web/x','apps/web/../x','apps\\web\\x'):
            self.assertFalse(module.allowed(p),p)

    def test_credential_guard_does_not_print_value(self):
        value='sk-'+('aB37'*10)
        with self.assertRaises(ValueError) as result:module.check_content('apps/api/unsafe.py',value.encode())
        self.assertNotIn(value,str(result.exception))


if __name__=='__main__':unittest.main()
