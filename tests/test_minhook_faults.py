import sys
import hashlib
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import local_env  # noqa: E402
VCVARS = local_env.vcvars64()
SOURCE = local_env.external('DC_MINHOOK_SOURCE', 'dc-minhook-134-source-c3fcafdc')
PINS = {
    'src/hook.c': 'edcce4c81985d7dd5b73feae96d6498c8f749b1bca4c3d2d9926ea9a17a84755',
    'src/buffer.h': '9769702bd625249e59a19ede05c84365fcc7707e1fa0e5df08df42227cee13e3',
    'src/trampoline.h': '53ed9934492320617a27bfd952ffe7f5b7a4a1d09963d4512447082fe7b727b4',
    'include/MinHook.h': '62dff05e63155c6bf8135c36a0d79dedbdcaaede9da26fe38daf0bea34323e38',
}

DANGEROUS_IMPORTS = (
    'OpenThread', 'SuspendThread', 'ResumeThread', 'GetThreadContext',
    'SetThreadContext', 'VirtualProtect', 'FlushInstructionCache',
    'CreateToolhelp32Snapshot', 'Thread32First', 'Thread32Next',
)


def check_isolation(imports, symbols):
    for name in DANGEROUS_IMPORTS:
        if '__imp_' + name in symbols:
            raise AssertionError(f'Harness references real {name}')
        # Static CRT may itself import VirtualProtect; our OBJ must not reference it.
        if name != 'VirtualProtect' and re.search(r'\b' + name + r'\b', imports):
            raise AssertionError(f'Harness executable imports real {name}')


class MinHookFaultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for relative, expected in PINS.items():
            path = SOURCE / relative
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise AssertionError(f'MinHook source pin mismatch: {relative}')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-minhook-fault-', dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'fault_harness.exe'
        imports = Path(cls.temp.name) / 'imports.txt'
        symbols = Path(cls.temp.name) / 'symbols.txt'
        command = Path(cls.temp.name) / 'build.cmd'
        command.write_text(
            '@echo off\ncall "' + str(VCVARS) + '" >nul\n'
            'if errorlevel 1 exit /b 1\n'
            'cl /nologo /TC /W4 /WX /MT /O2 /I"' + str(SOURCE / 'src') + '" "' +
            str(ROOT / 'tools/minhook_fault_harness.c') + '" /Fe:"' + str(cls.exe) +
            '" /Fo:fault_harness.obj\nif errorlevel 1 exit /b 1\n'
            'dumpbin /nologo /imports "' + str(cls.exe) + '" > "' + str(imports) + '"\n'
            'if errorlevel 1 exit /b 1\n'
            'dumpbin /nologo /symbols fault_harness.obj > "' + str(symbols) + '"\n',
            encoding='utf-8')
        env = {key: value for key, value in os.environ.items()
               if key.upper() not in {'CL', '_CL_', 'LINK', '_LINK_'}}
        built = subprocess.run(['cmd.exe', '/c', str(command)], cwd=cls.temp.name,
                               capture_output=True, text=True, timeout=90, env=env)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)
        cls.imports = imports.read_text(errors='replace')
        cls.symbols = symbols.read_text(errors='replace')
        check_isolation(cls.imports, cls.symbols)
        cls.isolated = True

    def case(self, name):
        self.assertTrue(self.isolated, 'Isolation preflight must pass before execution')
        result = subprocess.run([str(self.exe), name], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_no_real_thread_patch_or_snapshot_imports(self):
        check_isolation(self.imports, self.symbols)

    def test_isolation_preflight_rejects_real_api_references(self):
        for name in DANGEROUS_IMPORTS:
            with self.subTest(name=name):
                with self.assertRaises(AssertionError):
                    check_isolation('', '__imp_' + name)
                if name != 'VirtualProtect':
                    with self.assertRaises(AssertionError):
                        check_isolation(' 123 ' + name + '\n', '')
        check_isolation(' 123 VirtualProtect\n', '')

    def test_fixture_transaction_audits_bound_success_without_releasing_batch(self):
        self.case('audit-success')

    def test_fixture_transaction_detects_bytes_changed_after_commit(self):
        self.case('audit-bytes')

    def test_fixture_transaction_rejects_copied_bound_result(self):
        self.case('audit-copy')

    def test_fixture_transaction_classifies_partial_failure_without_cleanup_claim(self):
        self.case('audit-partial')

    def test_fixture_transaction_unknown_reports_all_targets_not_only_first_mismatch(self):
        self.case('audit-first')

    def test_fixture_transaction_partial_ip_failure_stays_unknown_and_held(self):
        self.case('audit-ip-partial')

    def test_fixture_capture_rejects_post_write_or_held_inputs(self):
        for name in ['bytes', 'held', 'state', 'owner', 'after']:
            with self.subTest(name=name):
                self.case('audit-capture-' + name)

    def test_fixture_finalization_rejects_owner_binding_loss(self):
        self.case('audit-owner-result')
        self.case('audit-owner-batch')



    def test_fixture_audit_rejects_each_observed_control_mismatch(self):
        for name in ['id', 'handle', 'rip', 'rsp', 'flags', 'cs', 'ss', 'context-flags']:
            with self.subTest(name=name):
                self.case('audit-observed-' + name)

    def test_flow_uses_captured_plan_after_caller_mutation(self):
        for name in ['expected', 'replacement', 'offset', 'mapping-old', 'mapping-new']:
            with self.subTest(name=name):
                self.case('flow-plan-' + name)

    def test_transaction_flow_success_does_not_release_batch(self):
        self.case('flow-success')

    def test_transaction_flow_failure_stays_held_no_resume(self):
        self.case('flow-failure')

    def test_transaction_flow_repeat_finalization_rejected(self):
        self.case('flow-repeat')

    def test_transaction_flow_rejects_incomplete_producer(self):
        self.case('flow-incomplete')

    def test_transaction_flow_partial_ip_failure_remains_unknown_and_held(self):
        self.case('flow-ip-partial')

    def test_fixture_transaction_finalization_is_one_shot_and_never_runtime_permission(self):
        self.case('audit-repeat')

    def test_patch_producer_preflights_all_bytes_ranges_and_overlaps(self):
        for name in ['bytes', 'range', 'overlap']:
            with self.subTest(name=name):
                self.case('producer-preflight-' + name)

    def test_patch_producer_reports_protect_failure_and_partial_prefix(self):
        self.case('producer-protect')

    def test_patch_producer_records_restore_and_cache_failures_separately(self):
        self.case('producer-restore')
        self.case('producer-cache')

    def test_patch_producer_measures_receipts_before_ip_commit(self):
        self.case('producer-success')

    def test_patch_producer_rejects_copied_result_and_repeated_write(self):
        self.case('producer-repeat')

    def test_patch_producer_keeps_release_held_when_ip_map_is_rejected(self):
        self.case('producer-ip-reject')

    def test_ip_commit_rejects_missing_or_false_receipts_without_context_writes(self):
        for name in ['missing', 'patch', 'restore', 'cache', 'slot', 'access']:
            with self.subTest(name=name):
                self.case('ip-receipt-' + name)

    def test_ip_commit_validates_entire_map_before_writing_contexts(self):
        self.case('ip-map')

    def test_ip_commit_checks_last_peer_before_any_context_write(self):
        self.case('ip-batch')

    def test_ip_commit_updates_only_matching_ip_using_original_handles(self):
        self.case('ip-success')

    def test_ip_commit_failure_retains_partial_prefix_without_resume(self):
        self.case('ip-partial')

    def test_ip_commit_and_release_are_one_shot_and_held(self):
        self.case('ip-repeat')

    def test_checked_preparation_rejects_open_failure_before_patching(self):
        self.case('checked-open')

    def test_checked_preparation_rejects_suspend_failure_before_patching(self):
        self.case('checked-suspend')

    def test_checked_preparation_rejects_context_failure_and_releases_peer(self):
        self.case('checked-context')

    def test_checked_preparation_retains_unknown_resume_without_retry(self):
        self.case('checked-resume')

    def test_checked_preparation_retains_unknown_close_without_retry(self):
        self.case('checked-close')

    def test_checked_preparation_success_uses_same_handle_without_ip_changes(self):
        self.case('checked-success')

    def test_checked_preparation_rejects_unexpected_zero_resume_count(self):
        self.case('checked-zero-resume')

    def test_checked_preparation_retains_snapshot_close_failure_without_retry(self):
        self.case('checked-snapshot-close')

    def test_checked_preparation_unwinds_earlier_peers_on_later_failure(self):
        self.case('checked-multiple-open')
        self.case('checked-multiple-context')

    def test_checked_preparation_checks_enumeration_and_capacity(self):
        self.case('checked-bounds')

    def test_open_failure_is_not_reported_by_stock_freeze(self):
        self.case('open')

    def test_suspend_failure_is_not_reported_by_stock_freeze(self):
        self.case('suspend')

    def test_get_and_set_context_failures_are_not_reported(self):
        self.case('context')

    def test_resume_failure_is_not_reported(self):
        self.case('resume')

    def test_patch_failure_leaves_prefix_and_premapped_ip(self):
        self.case('partial')

    def test_restore_and_cache_failures_are_not_reported(self):
        self.case('restore')
        self.case('cache')

    def test_success_control_uses_only_byte_arrays_and_fake_threads(self):
        self.case('success')


if __name__ == '__main__':
    unittest.main()
