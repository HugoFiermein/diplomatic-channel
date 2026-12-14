"""Resolve machine-specific locations at run time instead of hardcoding them.

Environment overrides: DC_VCVARS, DC_TEMP_ROOT, DC_HOI4_EXE, and the variable
passed to external() for optional local research sources.
CLI: python tools/local_env.py vcvars|hoi4|temp
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BS = chr(92)


def _program_files_x86():
    value = os.environ.get('ProgramFiles(x86)') or os.environ.get('ProgramFiles')
    return Path(value) if value else None


def vcvars64():
    """vcvars64.bat from DC_VCVARS or the latest VS install with x64 C++ tools (vswhere)."""
    explicit = os.environ.get('DC_VCVARS')
    if explicit:
        return Path(explicit)
    base = _program_files_x86()
    vswhere = base / 'Microsoft Visual Studio/Installer/vswhere.exe' if base else None
    if vswhere is not None and vswhere.is_file():
        try:
            found = subprocess.run(
                [str(vswhere), '-latest', '-products', '*', '-requires',
                 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
                capture_output=True, text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            found = ''
        if found:
            return Path(found.splitlines()[0]) / 'VC/Auxiliary/Build/vcvars64.bat'
    return Path('vcvars64.bat')  # unresolved: callers must check is_file()


def work_temp(create=True):
    """Scratch root: DC_TEMP_ROOT or <system temp>/opencode."""
    root = Path(os.environ.get('DC_TEMP_ROOT') or Path(tempfile.gettempdir()) / 'opencode')
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root


def external(variable, name):
    """Optional local source tree: $variable or <work_temp>/name."""
    value = os.environ.get(variable)
    return Path(value) if value else work_temp(create=False) / name


def _steam_libraries():
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, BS.join(['Software', 'Valve', 'Steam'])) as key:
            roots.append(Path(winreg.QueryValueEx(key, 'SteamPath')[0]))
    except (ImportError, OSError):
        pass
    base = _program_files_x86()
    if base:
        roots.append(base / 'Steam')
    libraries = []
    for root in roots:
        libraries.append(root)
        try:
            text = (root / 'steamapps/libraryfolders.vdf').read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        libraries += [Path(p.replace(BS * 2, BS)) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    unique = []
    for library in libraries:
        if library not in unique:
            unique.append(library)
    return unique


def hoi4_exe(sha256=None):
    """hoi4.exe from DC_HOI4_EXE or the Steam libraries; with sha256, the matching copy."""
    explicit = os.environ.get('DC_HOI4_EXE')
    if explicit:
        return Path(explicit)
    existing = [c for c in (lib / 'steamapps/common/Hearts of Iron IV/hoi4.exe' for lib in _steam_libraries())
                if c.is_file()]
    if sha256:
        for candidate in existing:
            if hashlib.sha256(candidate.read_bytes()).hexdigest() == sha256:
                return candidate
    return existing[0] if existing else Path('hoi4.exe')


if __name__ == '__main__':
    commands = {'vcvars': vcvars64, 'hoi4': hoi4_exe, 'temp': work_temp}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit('usage: local_env.py vcvars|hoi4|temp')
    print(commands[sys.argv[1]]())
