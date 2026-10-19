"""Build a credential-free, indexed source + compiled frontend review package."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PREFIXES = ('apps/api/', 'apps/web/', 'algorithms/', 'packages/contracts/',
            'content/', 'data/fixtures/', 'deploy/', 'scripts/', 'tests/')
ROOT_FILES = {'Dockerfile', 'railway.toml', '.dockerignore', '.gitignore', '.gitattributes'}
TECHNICAL_DOCS = {'docs/算法设计/规则练习支持矩阵.md', 'docs/算法设计/规则题目来源与范围核验.md'}
EXCLUDED = {'node_modules', '__pycache__', '.git', '.venv', 'venv', 'dist',
            'runtime', 'artifacts', 'web_B', 'web_C', '.wrangler'}
SECRET_SUFFIXES = {'.pem', '.key', '.p12', '.pfx', '.db', '.sqlite', '.sqlite3',
                   '.pyc', '.pt', '.safetensors', '.mp4', '.wav', '.mp3'}


def allowed(name):
    path = PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts or '\\' in name or ':' in name:
        return False
    if any(part in EXCLUDED for part in path.parts):
        return False
    if path.suffix.lower() in SECRET_SUFFIXES or '.private.' in path.name:
        return False
    if path.name.startswith('.env') and not path.name.endswith('.example'):
        return False
    return name in ROOT_FILES or name in TECHNICAL_DOCS or name.startswith(PREFIXES)


def check_content(name, data):
    if len(data) > 8_000_000:
        raise ValueError('Unexpected large source file: ' + name)
    if b'\0' in data:
        return
    text = data.decode('utf-8', errors='replace')
    patterns = [r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----\s+[A-Za-z0-9+/=]{40,}',
                r'\bgh[pousr]_[A-Za-z0-9]{30,}\b', r'\bsk-[A-Za-z0-9]{28,}\b']
    if any(re.search(pattern, text) for pattern in patterns):
        raise ValueError('Possible credential in public source (content not printed): ' + name)


def indexed_sources(root=ROOT):
    names = subprocess.check_output(['git', 'ls-files', '--cached', '-z'], cwd=root).decode('utf-8').split('\0')
    result = []
    for name in sorted(filter(allowed, filter(None, names))):
        source = root/name
        if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
            raise ValueError('Unsafe source path: ' + name)
        if source.is_file():
            data = source.read_bytes()
            check_content(name, data)
            result.append((name, data))
    return result


def build(target, root=ROOT):
    dist = root/'apps/web/dist'
    if not (dist/'index.html').is_file():
        raise ValueError('Build apps/web before packaging')
    files = dict(indexed_sources(root))
    for path in sorted(dist.rglob('*')):
        if path.is_file():
            if path.is_symlink() or not path.resolve().is_relative_to(dist.resolve()):
                raise ValueError('Unsafe compiled asset')
            files['apps/web/dist/'+path.relative_to(dist).as_posix()] = path.read_bytes()
    readme = root/'docs/部署运维/参赛代码包使用说明.md'
    files['README.md'] = readme.read_bytes()
    files['THIRD_PARTY_NOTICES.md'] = (
        '# Third-party software\n\nThis source package includes a compiled React application. '
        'Original installed npm license notices are retained under THIRD_PARTY_LICENSES. '
        'Dependency versions are recorded in apps/web/package-lock.json and apps/api/requirements.txt. '
        'Python/Node runtimes, installed dependencies, model weights and credentials are not bundled.\n'
    ).encode()
    # License text is public metadata; never copy node_modules itself.
    lock = json.loads((root/'apps/web/package-lock.json').read_text(encoding='utf-8'))
    for relative in sorted(lock.get('packages', {})):
        if not relative.startswith('node_modules/'):
            continue
        folder = root/'apps/web'/relative
        for file in folder.glob('*'):
            if file.is_file() and re.fullmatch(r'(?:licen[cs]e|notice)(?:[.-].*)?', file.name, re.I):
                if file.is_symlink() or not file.resolve().is_relative_to((root/'apps/web/node_modules').resolve()):
                    raise ValueError('Unsafe license path')
                name = relative.removeprefix('node_modules/').replace('/', '__')
                files['THIRD_PARTY_LICENSES/'+name+'/'+file.name] = file.read_bytes()
    manifest = {'format': 'zhituvia-contest-v1', 'created_at': datetime.now(timezone.utc).isoformat(),
                'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
                'source_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=root)),
                'scope': 'Indexed runtime source, tests, build/launch scripts and compiled web; internal collaboration documents excluded',
                'files': [{'path': name, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)} for name, data in sorted(files.items())]}
    target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
        archive.writestr('release-manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'artifacts/exports'/('zhituvia-contest-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.zip'))
    args = parser.parse_args()
    result = build(args.output)
    print(json.dumps({'output': str(args.output), 'files': len(result['files']), 'bytes': args.output.stat().st_size}, ensure_ascii=False))


if __name__ == '__main__':
    main()
