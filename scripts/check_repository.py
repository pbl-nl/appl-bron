"""Check staged content without ever printing a matching secret value."""
import re
import subprocess
from pathlib import PurePosixPath

BLOCKED_PARTS = {'secrets','var','.venv','node_modules','__pycache__','backups','logs','tmp','webui','.git','archive','local-tools','.codex-remote-attachments'}
BLOCKED_SUFFIXES = {'.dpapi','.pem','.key','.sqlite','.db','.dump','.log','.pid','.zip','.pyc'}
PATTERNS = {
    'private key': re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'provider credential': re.compile(rb'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}'),
    'GitHub credential': re.compile(rb'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})'),
    'AWS access key': re.compile(rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    'personal workstation path': re.compile(rb'(?:[A-Z]:[/\\]+Users[/\\]+(?!Public\b|Default\b)[^/\\\s]+|/[U]sers/[^/\s]+)'),
}
# These exact fake strings test the application's input blocker. No blanket
# exemption for tests: a different token in the same file still fails the check.
SYNTHETIC = {
    'checks/fixtures/input-security-cases.json': {
        b'sk-0123456789abcdefghijklmnop',
        b'sk-proj-synthetic_0123456789_abcdefghijk',
        b'sk-ant-api03-synthetic_0123456789_abcdefghijk',
        b'AKIA0123456789ABCDEF',
    },
    'checks/test_input_security.py': {b'sk-proj-synthetic_0123456789_abcdefghijk'},
}
SYNTHETIC['scripts/check_repository.py'] = set().union(*SYNTHETIC.values())

def main():
    entries=subprocess.check_output(['git','ls-files','--stage','-z']).split(b'\0')
    failures=[];count=0;total=0
    for entry in entries:
        if not entry:continue
        meta,raw_name=entry.split(b'\t',1);mode,sha,stage=meta.split()
        name=raw_name.decode('utf-8');path=PurePosixPath(name);count+=1
        if mode not in {b'100644',b'100755'}:failures.append((name,'unexpected symlink/submodule'))
        if any(p in BLOCKED_PARTS or p.startswith('.venv') for p in path.parts) or path.suffix in BLOCKED_SUFFIXES or (path.name.startswith('.env') and path.name!='.env.example') or path.name.endswith('.env') or name.startswith('checks/refactor-v3.5/'):
            failures.append((name,'private/runtime path'))
        content=subprocess.check_output(['git','cat-file','blob',sha.decode()]);total+=len(content)
        if len(content)>5_000_000:failures.append((name,'file exceeds reviewed release size'))
        for label,pattern in PATTERNS.items():
            if any(m.group() not in SYNTHETIC.get(name,set()) for m in pattern.finditer(content)):
                failures.append((name,label))
    for name,reason in failures:print(f'{name}: {reason}')
    print(f'Checked {count} staged files, {total:,} bytes; {len(failures)} findings.')
    return bool(failures)

if __name__=='__main__':raise SystemExit(main())
