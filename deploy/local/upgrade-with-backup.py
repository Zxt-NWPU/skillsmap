"""Upgrade the local workspace SQLite only after a verified native backup."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'apps/api/src'))
from skillsmap.core.config import Settings


def snapshot(connection):
    result={}
    for name in inspect(connection).get_table_names():
        if name=='alembic_version':continue
        if not re.fullmatch(r'[a-z_]+',name):raise RuntimeError('Unexpected table identifier')
        rows=connection.execute(text('SELECT * FROM "'+name+'"')).fetchall()
        encoded=sorted(json.dumps(list(row),sort_keys=True,default=str,ensure_ascii=False) for row in rows)
        result[name]={'count':len(rows),'sha256':hashlib.sha256('\n'.join(encoded).encode()).hexdigest()}
        if name in {'agent_conversations','bounded_agent_conversations'}:
            result[name]['row_hashes']=[hashlib.sha256(value.encode()).hexdigest() for value in encoded]
    return result


def main():
    engine=create_engine(Settings.environment().database_url)
    if engine.dialect.name!='sqlite':raise SystemExit('Only workspace SQLite is supported; use dedicated PostgreSQL migration validation first')
    database=Path(engine.url.database).resolve()
    if not database.is_relative_to(ROOT/'runtime/storage') or not database.is_file():raise SystemExit('Refusing a database outside workspace storage')
    folder=ROOT/'runtime/storage/backups';folder.mkdir(exist_ok=True)
    (folder/'README.md').write_text('# Local database backups\n\nPrivate native SQLite snapshots. Never commit or delete automatically.\n',encoding='utf-8')
    now=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');backup=folder/(now+'-before-evidence-upgrade.sqlite')
    with sqlite3.connect(database) as source,sqlite3.connect(backup) as target:
        source.backup(target)
        if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Backup integrity failed')
    with engine.begin() as connection:
        before=snapshot(connection)
        old=connection.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
        config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['connection']=connection
        command.upgrade(config,'head')
        after=snapshot(connection)
        if any(after.get(name)!=value for name,value in before.items()
               if name not in {'agent_conversations','bounded_agent_conversations'}):
            raise RuntimeError('Prior data changed; backup retained, inspect before continuing')
        from collections import Counter
        old_agent=Counter(before.get('agent_conversations',{}).get('row_hashes',[])+before.get('bounded_agent_conversations',{}).get('row_hashes',[]))
        new_agent=Counter(after.get('agent_conversations',{}).get('row_hashes',[])+after.get('bounded_agent_conversations',{}).get('row_hashes',[]))
        if old_agent!=new_agent:raise RuntimeError('Agent history changed while moving namespaces')
        if connection.execute(text('PRAGMA integrity_check')).scalar_one()!='ok':raise RuntimeError('Database integrity failed')
        new=connection.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
    engine.dispose()
    report={'old_revision':old,'new_revision':new,'backup':str(backup.relative_to(ROOT)),
        'prior_data_preserved':True,'before':before,'after':after,'integrity_check':'ok'}
    out=ROOT/'artifacts/reports'/('local-migration-'+now);out.mkdir()
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Verified backup; upgraded '+old+' -> '+new+'; prior records preserved')
    print(out.relative_to(ROOT))


if __name__=='__main__':main()
