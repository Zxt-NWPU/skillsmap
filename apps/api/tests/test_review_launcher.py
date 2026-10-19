import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from sqlalchemy import create_engine,text

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('portable_review',ROOT/'deploy/local/start-review.py')
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)


class ReviewLauncherTests(unittest.TestCase):
    def test_offline_never_loads_private_configuration(self):
        with TemporaryDirectory() as folder, patch('skillsmap.core.config.Settings.environment',side_effect=AssertionError('Private settings loaded')):
            settings,path=launcher.review_settings(Path(folder),8123)
            self.assertFalse(settings.ai_enabled)
            self.assertFalse(settings.run_worker)
            self.assertFalse(settings.graph_search_enabled)
            self.assertEqual(path.name,'review-demo.db')
            self.assertEqual(settings.origins[0],'http://127.0.0.1:8123')

    def test_new_database_initialized_and_reopened_without_upgrade(self):
        with TemporaryDirectory() as folder:
            settings,path=launcher.review_settings(Path(folder),8123)
            launcher.initialize_new_database(settings,path,ROOT)
            with patch.object(launcher,'__name__','portable_review'), patch('alembic.command.upgrade',side_effect=AssertionError('Existing DB upgrade')):
                launcher.initialize_new_database(settings,path,ROOT)
            engine=create_engine(settings.database_url)
            with engine.connect() as c:self.assertEqual(c.execute(text('select version_num from alembic_version')).scalar_one(),'0010')
            engine.dispose()

    def test_old_database_refused_without_mutation(self):
        with TemporaryDirectory() as folder:
            settings,path=launcher.review_settings(Path(folder),8123)
            engine=create_engine(settings.database_url)
            with engine.begin() as c:
                c.execute(text('create table alembic_version(version_num varchar(32) primary key)'))
                c.execute(text("insert into alembic_version values('0009')"))
            with self.assertRaisesRegex(RuntimeError,'explicit backed-up migration'):
                launcher.initialize_new_database(settings,path,ROOT)
            with engine.connect() as c:self.assertEqual(c.execute(text('select version_num from alembic_version')).scalar_one(),'0009')
            engine.dispose()


if __name__=='__main__':unittest.main()
