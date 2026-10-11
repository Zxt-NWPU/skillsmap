"""Grant named existing local accounts, keeping provider credentials private."""
from pathlib import Path
import secrets
import subprocess
import sys
from sqlalchemy import create_engine, select

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'apps/api/src'))
from skillsmap.core.config import Settings
from skillsmap.models.entities import User


def main():
    names=tuple(dict.fromkeys(name.casefold() for name in sys.argv[1:]))
    if not names:raise SystemExit('Provide the exact existing account names you want to authorize')
    engine=create_engine(Settings.environment().database_url)
    with engine.connect() as c:
        existing=set(c.execute(select(User.username).where(User.username.in_(names))).scalars())
    engine.dispose()
    if set(names)!=existing:raise SystemExit('Some accounts do not exist. Register real reviewer accounts first; no fabricated reviewers created')
    p=ROOT/'deploy/local/.env'
    if subprocess.run(['git','check-ignore',str(p)],capture_output=True).returncode:raise SystemExit('Private environment must be ignored by Git')
    lines=p.read_text(encoding='utf-8-sig').splitlines()
    updates={'SKILLSMAP_HUMAN_REVIEW_USERS':','.join(names)}
    if len(Settings.environment().human_review_key.encode())<32:updates['SKILLSMAP_HUMAN_REVIEW_KEY']=secrets.token_urlsafe(48)
    for key,value in updates.items():
        found=False
        for i,line in enumerate(lines):
            if line.strip().startswith(key+'='):lines[i]=key+'='+value;found=True
        if not found:lines.append(key+'='+value)
    p.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Named reviewer accounts configured. Restart the local API; provider credentials unchanged')


if __name__=='__main__':main()
