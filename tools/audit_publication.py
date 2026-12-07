"""Audit tracked paths plus every reachable historical blob before publication.

This is a deterministic guard, not a substitute for human review of changed files.
Never prints matching secret values.
"""
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(['git', *args])


def audit():
    failures = []
    paths = set(git('ls-files', '-z').decode().split('\0')) - {''}
    history = git('rev-list', '--objects', '--all').decode().splitlines()
    blobs = {}
    for line in history:
        oid, _, path = line.partition(' ')
        if path:
            paths.add(path)
        if git('cat-file', '-t', oid).strip() == b'blob':
            blobs[oid] = path
    for line in git('ls-files', '-s').decode().splitlines():
        _, oid, _, path = line.split(maxsplit=3)
        blobs[oid] = path
    banned = re.compile(r'(^|/)(\.env(?:\..*)?|settings\.json|config\.json|logs|runtime|local|save games)(/|$)|\.(hoi4|log|sqlite(?:-.*)?|db|dpapi|pem|key|exe|dll|zip)$', re.I)
    patterns = [
        re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{20,})'),
        re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
        re.compile(rb'(?i)(?:authorization[\s\x22\x27:=]+bearer\s+)[A-Za-z0-9_.-]{20,}'),
        re.compile(rb'(?i)(?:api_key|apikey|password|secret)\s*[\x22\x27]?\s*[:=]\s*[\x22\x27][A-Za-z0-9_+/=-]{24,}[\x22\x27]'),
    ]
    for path in paths:
        if banned.search(path):
            failures.append('Forbidden tracked/historical path: ' + path)
    for oid, path in blobs.items():
        content = git('cat-file', 'blob', oid)
        if b'\0' in content:
            failures.append('Binary blob requires explicit review: ' + path)
        if any(p.search(content) for p in patterns):
            failures.append('Possible secret in blob ' + oid[:10] + ' (' + path + ')')
    print(f'Audited {len(paths)} paths and {len(blobs)} unique staged/historical blobs.')
    if failures:
        print('\n'.join(failures))
        return 1
    print('PASS: no forbidden paths or secret-pattern matches; review distribution rights separately.')
    return 0


if __name__ == '__main__':
    sys.exit(audit())
