"""Build a code-only hosting handoff; never include local runtime or secrets."""
import hashlib
import json
from pathlib import Path
import zipfile
import subprocess

ROOT=Path(__file__).resolve().parent
FILES={'Dockerfile','.dockerignore','compose.yaml','.env.example','access.example.json',
       'requirements.txt','README.md','RESEARCH_HISTORY.md','DEPLOYMENT.md','ADMINISTRATION.md',
       'source-viewer.html','pilot-defaults.json','entity_resolution_aliases.json'}
TREES={'backend','vendor','webui','ui','checks'}
DENY={'node_modules','__pycache__','.git','runtime','.venv','var','secrets','dist'}

def main():
    if (ROOT/'.git').exists():
        # Git is the release allowlist. Runtime records beside this checkout
        # must never enter the handoff merely because they share a directory.
        tracked=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
        files=[ROOT/name for name in tracked if name]
        files.extend(p for p in (ROOT/'webui').rglob('*') if p.is_file())
        return package(files)
    files=[]
    for path in ROOT.iterdir():
        if path.is_file() and (path.name in FILES or path.suffix=='.py'): files.append(path)
    for folder in TREES:
        # Prune before descending: node_modules is a junction in development.
        import os
        for base,dirs,names in os.walk(ROOT/folder,followlinks=False):
            dirs[:]=[d for d in dirs if d not in DENY and not (Path(base)/d).is_symlink() and not (hasattr(Path(base)/d, 'is_junction') and (Path(base)/d).is_junction())]
            if Path(base) == ROOT/'checks/refactor-v3.5':
                # Local validation traces/screenshots are not hosting inputs.
                dirs[:]=[]
                names=[n for n in names if n in {'REPORT.md','removed-files.json',
                    'removed-storage.json','removed-dependencies.json','research-sources.json',
                    'ui-reachability.json','dependency-lock-check.json','change-inventory.json'}]
            for name in names:
                if name.endswith(('.pyc','.log')) or name.startswith('.env'): continue
                path=Path(base)/name
                if path.is_file() and not path.is_symlink(): files.append(path)
    for required in FILES:
        if not (ROOT/required).is_file(): raise FileNotFoundError(required)
    package(files)

def package(files):
    if not (ROOT/'webui/index.html').is_file(): raise FileNotFoundError('Build ui/ before packaging the release.')
    target=ROOT/'dist';target.mkdir(exist_ok=True)
    destination=target/'bron-collections-3.5.0.zip'
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for relative in hashes: archive.write(ROOT/relative,relative)
        archive.writestr('manifest.sha256.json',json.dumps(hashes,indent=2))
    with zipfile.ZipFile(destination) as archive:
        for relative,digest in hashes.items():
            assert hashlib.sha256(archive.read(relative)).hexdigest()==digest
    print(json.dumps({'archive':str(destination),'files':len(hashes),'bytes':destination.stat().st_size,
                      'sha256':hashlib.sha256(destination.read_bytes()).hexdigest()},indent=2))

if __name__=='__main__': main()
