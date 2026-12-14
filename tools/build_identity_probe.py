"""Compile an inert local DLL envelope only; never install, load or activate it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
import local_env  # noqa: E402

APPROVED = local_env.work_temp(create=False)
SOURCE = Path(__file__).resolve().with_name('native_identity_probe_dll.cpp')
VCVARS = local_env.vcvars64()
ARTIFACT = 'identity_probe_inert.dll'


def validate_output(output, approved=None):
    root = Path(approved if approved is not None else APPROVED).resolve(strict=True)
    raw = Path(output)
    if os.path.lexists(raw):
        raise ValueError('fresh output directory required')
    target = raw.resolve()
    if target == root or not target.is_relative_to(root):
        raise ValueError('output must be strictly inside the approved temp root')
    if not target.parent.is_dir():
        raise ValueError('existing output parent required')
    if any(not re.fullmatch(r'[A-Za-z0-9_.-]+', part) for part in target.relative_to(root).parts):
        raise ValueError('unsafe output component')
    return target


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(output):
    output = validate_output(output)
    if not SOURCE.is_file() or not VCVARS.is_file():
        raise ValueError('existing source and MSVC x64 environment required')
    output.mkdir()
    # Recheck canonical destination before any compiler writes.
    if output.resolve() != output or not output.resolve().is_relative_to(APPROVED.resolve()):
        raise ValueError('output path changed')
    copied = output / 'identity_probe_inert.cpp'
    shutil.copyfile(SOURCE, copied)
    command = ('@echo off\nsetlocal\ncall "' + str(VCVARS) + '" >nul\n'
               'if errorlevel 1 exit /b 1\n'
               'cl /nologo /O2 /MT /LD /EHa /std:c++17 /W4 /WX '
               'identity_probe_inert.cpp /Fo:identity_probe_inert.obj /Fe:' + ARTIFACT + '\n')
    (output / 'build.cmd').write_text(command, encoding='utf-8')
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in {'CL', '_CL_', 'LINK', '_LINK_'}}
    subprocess.run(['cmd.exe', '/c', 'build.cmd'], cwd=output, check=True, timeout=120, env=environment)
    artifact = output / ARTIFACT
    if not artifact.is_file() or artifact.is_symlink():
        raise ValueError('compiler did not produce the inert artifact')
    manifest = {
        'artifact': ARTIFACT,
        'source_sha256': sha256(copied),
        'dll_sha256': sha256(artifact),
        'built_only': True,
        'runtime_allowed': False,
        'hook_backend': False,
        'install': False,
        'core_linked': False,
        'core_harness_separate': True,
        'game_compatibility_proven': False,
    }
    with (output / 'manifest.json').open('x', encoding='utf-8') as stream:
        json.dump(manifest, stream, indent=2)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.output), indent=2))
