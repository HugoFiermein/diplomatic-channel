"""Build a local candidate from the pinned restricted source; never install or launch it."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
import local_env  # noqa: E402

BASELINE_SHA256 = '8935bc06df29229361af9d2702d8dbafc92f1596b7537ef52b949292491b4896'
HEADERS = ('native_chat_input.h', 'native_slider_candidate.h', 'native_slider_fence.h',
           'native_slider_runtime.h', 'native_slider_protocol.h', 'native_slider_binding.h', 'native_secret_runtime.h',
           'native_enter_state.h', 'native_enter_runtime.h')


def candidate_source(data):
    if hashlib.sha256(data).hexdigest() != BASELINE_SHA256:
        raise ValueError('unverified restricted source')
    text = data.decode('utf-8').replace('\r\n', '\n')

    def replace(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError('candidate source anchor mismatch')
        text = text.replace(old, new)

    replace('// Copies up to cap UTF-32 code points; returns the count, or -1 if the box can\'t be read.',
            '#include "native_chat_input.h"\n#include "native_slider_runtime.h"\n'
            'static std::string Query(const std::string& effect);\n'
            '#include "native_slider_binding.h"\n'
            '// Copies up to cap UTF-32 code points; returns the count, or -1 if the box can\'t be read.')
    replace('using EbDtorFn    = void*(__fastcall*)(void* box, unsigned flags);',
            'using EbDtorFn    = void(__fastcall*)(void* box);')
    replace('static void __fastcall hk_ebInsert(void* buffer, void* text) {',
            '#include "native_secret_runtime.h"\n'
             'static std::string EscapeLine(const std::string& s);\n'
             '#include "native_enter_runtime.h"\n'
            'static void __fastcall hk_ebInsert(void* buffer, void* text) {\n'
            '    char secret_name[128];\n'
            '    if (RawBoxName((uint8_t*)buffer - 0x80, secret_name, sizeof secret_name) && dc_secret::Reserved(secret_name)) {\n'
            '        if (dc_secret::BeforeInsert(secret_name)) o_ebInsert(buffer, text);\n'
            '        return;\n'
            '    }')
    replace('    if (!RawBoxName(box, name, sizeof name)) return;\n    std::string utf8;',
            '    if (!RawBoxName(box, name, sizeof name) || dc_secret::Reserved(name)) return;\n    std::string utf8;')
    replace('static void* __fastcall hk_ebDtor(void* box, unsigned flags) {',
            'static void __fastcall hk_ebDtor(void* box) {\n    dc_secret::Destroyed(box);\n    dc_enter_runtime::Destroyed(box);')
    replace('    return o_ebDtor(box, flags);', '    o_ebDtor(box);')
    replace('    if (name.empty()) return "FAIL usage: bridge.editbox NAME | bridge.editbox.set NAME [text] | bridge.editbox.list";',
            '    if (dc_secret::Reserved(name) || (sub == "mirror" && dc_secret::Reserved(value))) return "FAIL reserved field";\n'
            '    if (name.empty()) return "FAIL usage: bridge.editbox NAME | bridge.editbox.set NAME [text] | bridge.editbox.list";')
    replace('        return ApplyLoc({ {key, val} }, "console_bridge/setloc");',
            '        if (dc_secret::Reserved(key)) return "FAIL reserved field";\n'
            '        return ApplyLoc({ {key, val} }, "console_bridge/setloc");')
    replace('static std::string HandleBridgeCommand(const std::string& cmd) {',
            'static bool EnsureLogHook();\n'
            'static std::string HandleBridgeCommand(const std::string& cmd) {\n'
            '    if (cmd.rfind("bridge.chat.", 0) == 0) return dc_enter_runtime::Command(cmd);\n'
             '    if (cmd.rfind("bridge.key.", 0) == 0) return dc_secret::Command(cmd);\n'
            '    if (cmd.rfind("bridge.slider.bind ", 0) == 0 || cmd.rfind("bridge.slider.snapshot ", 0) == 0 ||\n'
            '        cmd.rfind("bridge.slider.release ", 0) == 0 || cmd == "bridge.slider.load" ||\n'
            '        cmd.rfind("bridge.slider.activate ", 0) == 0) {\n'
            '        if (!EnsureLogHook()) return "FAIL slider log hook unavailable";\n'
            '        return dc_slider_binding::Command(cmd);\n'
            '    }')
    replace('    if (g_capturing && text && GetCurrentThreadId() == g_frameThread) {',
            '    dc_slider_binding::Observe(text);\n'
            '    if (g_capturing && text && GetCurrentThreadId() == g_frameThread) {')
    replace('    bool allowed = req.rfind("bridge.query ", 0) == 0 ||',
            '    bool allowed = req == "bridge.chat.diagnostics" || req.rfind("bridge.chat.read ", 0) == 0 ||\n'
             '                   req.rfind("bridge.chat.complete ", 0) == 0 || req.rfind("bridge.chat.release ", 0) == 0 ||\n'
             '                   req.rfind("bridge.key.open ", 0) == 0 ||\n'
            '                   req.rfind("bridge.key.read_new ", 0) == 0 || req.rfind("bridge.key.finish ", 0) == 0 ||\n'
            '                   req.rfind("bridge.slider.bind ", 0) == 0 ||\n'
            '                   req.rfind("bridge.slider.snapshot ", 0) == 0 ||\n'
            '                   req.rfind("bridge.slider.release ", 0) == 0 ||\n'
            '                   req == "bridge.slider.load" || req.rfind("bridge.slider.activate ", 0) == 0 ||\n'
            '                   req.rfind("bridge.query ", 0) == 0 ||')
    replace('static const char* RawPlayerTag() {',
            'static bool ScanChatPlayer() {\n'
            '    auto* entry = FindPattern(g_textStart, g_textEnd, "40 53 48 83 EC 30 48 83 3D ?? ?? ?? ?? 00 48 8B D9 0F 84 ?? ?? ?? ?? 83 39 00 0F 84");\n'
            '    if (!entry) return false;\n'
            '    g_tagName = (TagNameFn)entry;\n'
            '    g_gamestate = (uint8_t**)Rel32(entry + 6, 3, 8);\n'
            '    return g_gamestate != nullptr;\n'
            '}\n'
            'static const char* RawPlayerTag() {')
    replace('!ScanLocalize()) {', '!ScanLocalize() || !ScanChatPlayer()) {')
    replace('    bool created = present &&',
            '    bool created = present && dc_chat_input::Prepare() && dc_slider_runtime::Prepare() && dc_secret::Prepare() && dc_enter_runtime::Prepare() &&')
    replace('        RunQueued();', '        dc_secret::Tick();\n        dc_enter_runtime::Tick();\n        RunQueued();')
    return text


def build(baseline, output):
    baseline, output = Path(baseline).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError('fresh output directory required')
    source = baseline / 'src/dc_probe.cpp'
    text = candidate_source(source.read_bytes())
    deps = baseline / 'deps/minhook'
    vcvars = local_env.vcvars64()
    if not vcvars.is_file() or not (deps / 'lib/libMinHook.x64.lib').is_file():
        raise ValueError('existing build tools or MinHook missing')
    output.mkdir(parents=True)
    (output / 'dc_controls_candidate.cpp').write_text(text, encoding='utf-8', newline='\n')
    for name in HEADERS:
        shutil.copyfile(Path(__file__).resolve().parent / name, output / name)
    command = ('@echo off\nsetlocal\ncall "' + str(vcvars) + '" >nul\n'
               'if errorlevel 1 exit /b 1\n'
               'cl /nologo /O2 /MT /LD /EHa /std:c++17 /W3 '
               f'/I "{deps / "include"}" /I "{baseline / "src"}" '
               'dc_controls_candidate.cpp /Fo:dc_controls_candidate.obj /Fe:dc_controls_candidate.dll '
               f'/link "{deps / "lib/libMinHook.x64.lib"}"\n')
    (output / 'build.cmd').write_text(command, encoding='utf-8')
    subprocess.run(['cmd.exe', '/c', 'build.cmd'], cwd=output, check=True)
    dll = output / 'dc_controls_candidate.dll'
    print('Built only; not installed: ' + str(dll))
    print('SHA256: ' + hashlib.sha256(dll.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    build(args.baseline, args.output)
