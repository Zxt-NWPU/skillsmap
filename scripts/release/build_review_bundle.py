"""Build a local, allowlisted review ZIP from indexed source and compiled web."""
from datetime import datetime,timezone
from pathlib import Path
import hashlib,json,subprocess,zipfile

ROOT=Path(__file__).resolve().parents[2]
PREFIXES=('apps/api/','apps/web/','algorithms/','packages/contracts/','content/','data/fixtures/','deploy/local/')
EXCLUDED=('/node_modules/','/__pycache__/','/dist/','/runtime/','/artifacts/')


def public_paths(root=ROOT):
    indexed=subprocess.check_output(['git','ls-files','--cached','-z'],cwd=root).decode('utf-8').split('\0')
    result=[]
    for name in indexed:
        if not name or not name.startswith(PREFIXES) or any(part in '/'+name for part in EXCLUDED):continue
        path=Path(name)
        if path.name.startswith('.env') and path.name!='.env.example':continue
        if any(part.startswith('.') for part in path.parts[:-1]):continue
        source=root/path
        if source.is_symlink():raise ValueError('Unsafe source path')
        source=source.resolve()
        if not source.is_relative_to(root.resolve()):raise ValueError('Unsafe source path')
        if source.is_file():result.append((name,source))
    return result


def build():
    dist=ROOT/'apps/web/dist'
    if not (dist/'index.html').is_file():raise SystemExit('Run npm run build in apps/web first')
    files=public_paths()
    files += [('apps/web/dist/'+p.relative_to(dist).as_posix(),p) for p in sorted(dist.rglob('*')) if p.is_file()]
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=ROOT/'artifacts/exports';out.mkdir(parents=True,exist_ok=True)
    target=out/('zhituvia-review-'+stamp+'.zip')
    manifest=[]
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,path in files:
            if not path.resolve().is_relative_to(ROOT.resolve()) or path.is_symlink():raise ValueError('Unsafe asset path')
            data=path.read_bytes();archive.writestr(name,data)
            manifest.append(dict(path=name,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)))
        value=dict(source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            indexed_worktree=bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT)),built_at=stamp,files=manifest,
            exclusions=['private configuration','user databases/uploads','Git metadata','internal competition/collaboration documents'])
        archive.writestr('release-manifest.json',json.dumps(value,ensure_ascii=False,indent=2))
        archive.writestr('REVIEW-README.txt','Zhituvia local review package\nRequires Python 3.11 and Windows PowerShell.\n'
            'Offline installation check: powershell -NoProfile -File deploy/local/start-review.ps1 -InstallDependencies -Offline\n'
            'Open http://127.0.0.1:8000/ . Offline does not validate real AI quality.\n'
            'For AI: configure your own local credentials and a migrated database, then omit -Offline. Never share credentials.\n'
            'Existing databases are never migrated by this launcher. Stop with Ctrl+C.\n'
            'The manifest records source hashes; clean-machine and real-AI acceptance must be reported separately.\n')
    print(target.relative_to(ROOT).as_posix())
    return target


if __name__=='__main__':build()
