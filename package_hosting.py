"""Build a source-and-web release without workstation data or credentials."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

from backend.version import VERSION

ROOT = Path(__file__).resolve().parent
ROOT_FILES = {
    'Dockerfile', '.dockerignore', 'compose.yaml', '.env.example', '.gitignore',
    '.gitattributes', 'access.example.json', 'requirements.txt', 'source-viewer.html',
    'pilot-defaults.json', 'entity_resolution_aliases.json',
}
SOURCE_TREES = {'backend', 'vendor', 'ui', 'checks', 'scripts', 'docs'}
DENY_PARTS = {
    'node_modules', '__pycache__', '.git', 'runtime', 'var', 'secrets', 'dist',
    'backups', 'logs', 'tmp', 'refactor-v3.5',
}
DENY_SUFFIXES = {'.pyc', '.log', '.pid', '.dpapi', '.pem', '.key', '.sqlite', '.db', '.dump', '.zip'}


def private_path(relative):
    return (
        any(part in DENY_PARTS or part.startswith('.venv') for part in relative.parts)
        or relative.suffix in DENY_SUFFIXES
        or (relative.name.startswith('.env') and relative.name != '.env.example')
        or relative.name.endswith('.env')
        or '.sqlite' in relative.name
    )


def walk_files(folder):
    """Prune dependency junctions before walking a downloaded source tree."""
    for base, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = [name for name in dirs if name not in DENY_PARTS
                   and not name.startswith('.venv')
                   and not (Path(base) / name).is_symlink()
                   and not (Path(base) / name).is_junction()]
        for name in names:
            path = Path(base) / name
            if path.is_file() and not path.is_symlink():
                yield path


def source_files(root=ROOT):
    if (root / '.git').exists():
        names = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')
        files = [root / name for name in names if name]
    else:
        # A GitHub source ZIP has no .git. Include the same source/documentation
        # areas and desktop launchers, never sibling runtime or archive folders.
        files = [path for path in root.iterdir() if path.is_file()
                 and (path.name in ROOT_FILES or path.suffix in {'.py', '.md', '.ps1', '.cmd', '.vbs'})]
        for name in SOURCE_TREES:
            files.extend(path for path in walk_files(root / name)
                         if not private_path(path.relative_to(root)))
    files.extend(walk_files(root / 'webui'))
    return files


def package(files, root=ROOT):
    if not (root / 'webui/index.html').is_file():
        raise FileNotFoundError('Build ui/ before packaging the release.')
    hashes = {}
    for path in sorted(set(files)):
        relative = path.relative_to(root)
        if private_path(relative) or path.is_symlink() or any(
                parent.is_junction() or parent.is_symlink()
                for parent in path.parents if parent != root and root in parent.parents):
            raise ValueError(f'Private or linked release path: {relative.as_posix()}')
        hashes[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    target = root / 'dist'
    target.mkdir(exist_ok=True)
    destination = target / f'bron-{VERSION}.zip'
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for relative in hashes:
            archive.write(root / relative, relative)
        archive.writestr('manifest.sha256.json', json.dumps(hashes, indent=2))
    with zipfile.ZipFile(destination) as archive:
        for relative, digest in hashes.items():
            assert hashlib.sha256(archive.read(relative)).hexdigest() == digest
    return {
        'archive': str(destination), 'files': len(hashes),
        'bytes': destination.stat().st_size,
        'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
    }


def main():
    print(json.dumps(package(source_files()), indent=2))


if __name__ == '__main__':
    main()