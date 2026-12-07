"""Audit index, staged diff, all reachable history and new commits before publishing.

Only path and finding type are printed on failure, never matching content.
"""
import re
import subprocess
import sys


PUBLIC_ROOT_FILES = {'.gitignore', 'README.md', 'LICENSE', 'THIRD_PARTY.md', 'config.example.json', 'Start Diplomatic Channel.cmd'}
PUBLIC_DIRECTORIES = {'diplomatic_channel', 'tests', 'mod', 'profiles', 'tools', 'third_party'}
BANNED = re.compile(
    r'(^|/)(\.env(?:\..*)?|settings\.json|config\.json|installation\.json|request-budget\.json|'
    r'[^/]*plan[^/]*\.md|logs|runtime|local|save games|plans|prompts|agent-private|reports|raw-reports|screenshots)(/|$)|'
    r'\.(hoi4|log|sqlite(?:-.*)?|db|dpapi|pem|key|exe|dll|zip|png|jpe?g|webp|bmp|dmp|har|trace)$', re.I)
PATTERNS = {
    'possible provider/GitHub credential': re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{20,})'),
    'private key': re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'possible bearer credential': re.compile(rb'(?i)(?:authorization[\s\x22\x27:=]+bearer\s+)[A-Za-z0-9_.-]{20,}'),
    'possible assigned secret': re.compile(rb'(?i)(?:api_key|apikey|password|secret)\s*[\x22\x27]?\s*[:=]\s*[\x22\x27][A-Za-z0-9_+/=-]{24,}[\x22\x27]'),
}


def git(*args):
    return subprocess.check_output(['git', *args])


def findings(path, content):
    result = []
    if b'\0' in content:
        result.append((path, 'binary file requires distribution review'))
    for kind, pattern in PATTERNS.items():
        if pattern.search(content):
            result.append((path, kind))
    return result


def audit():
    failures = []
    current = set(git('ls-files', '-z').decode().split('\0')) - {''}
    for path in current:
        if path not in PUBLIC_ROOT_FILES and path.split('/', 1)[0] not in PUBLIC_DIRECTORIES:
            failures.append((path, 'outside public source allowlist'))
        if BANNED.search(path):
            failures.append((path, 'forbidden tracked file'))
    blobs = {}
    for line in git('rev-list', '--objects', 'HEAD').decode().splitlines():
        oid, _, path = line.partition(' ')
        if git('cat-file', '-t', oid).strip() == b'blob':
            blobs[(oid, path)] = True
    for line in git('ls-files', '-s').decode().splitlines():
        _, oid, _, path = line.split(maxsplit=3)
        blobs[(oid, path)] = True
    for oid, path in blobs:
        if BANNED.search(path):
            failures.append((path, 'forbidden historical file'))
        failures.extend(findings(path, git('cat-file', 'blob', oid)))
    for commit in git('rev-list', 'HEAD').decode().splitlines():
        failures.extend(findings('[commit ' + commit[:10] + ']', git('cat-file', 'commit', commit)))
    # Scan the staged patch as well; suppress output that might contain a credential.
    staged = git('diff', '--cached', '--no-ext-diff', '--no-color')
    failures.extend(findings('[staged diff]', staged))
    if failures:
        for path, kind in sorted(set(failures)):
            print(path + ': ' + kind)
        return 1
    pending = git('rev-list', '--count', 'HEAD', '--not', '--remotes').decode().strip()
    print(f'PASS: index, staged diff, {len(blobs)} historical blobs; {pending} unpublished commits audited.')
    return 0


if __name__ == '__main__':
    sys.exit(audit())
