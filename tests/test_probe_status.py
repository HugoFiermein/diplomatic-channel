import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.probe_status import scan_log


ROOT = Path(__file__).resolve().parents[1]


class ProbeStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.log = self.root / 'game.log'

    def test_returns_only_validated_event_fields(self):
        self.log.write_text('DC_PROBE|campaign=123456-654321|tag=AAA|day=2|op=send|target=BBB|revision=1|key=private-value\n'
                            'DC_PROBE|tag=private-value|op=not-an-operation|day=hidden\n', encoding='utf-8')
        result, cursor = scan_log(self.log, {})
        self.assertEqual(result['events'][0], dict(kind='PROBE', campaign='123456-654321', tag='AAA',
                                                  day='2', op='send', target='BBB', revision='1'))
        self.assertNotIn('private-value', json.dumps(result))
        self.assertEqual(result['events'][1], {'kind': 'PROBE'})
        self.assertEqual(cursor['offset'], self.log.stat().st_size)

    def test_native_save_epoch_and_close_are_visible_without_raw_data(self):
        self.log.write_text('DC_PROBE|op=config|save=2|epoch=17|format=openai|key=private-value\n'
                            'DC_PROBE|op=config_close|epoch=17\n'
                            'DC_PROBE|save=01|epoch=1000001\n', encoding='utf-8')
        result, _ = scan_log(self.log, {})
        self.assertEqual(result['events'], [dict(kind='PROBE', op='config', save='2', epoch='17', format='openai'),
                                             dict(kind='PROBE', op='config_close', epoch='17'), dict(kind='PROBE')])
        self.assertNotIn('private-value', json.dumps(result))

    def test_send_turn_and_native_ui_ops_are_numeric_only(self):
        self.log.write_text('DC_PROBE|op=send|turn=12|key=private-value\nDC_PROBE|op=key_show|turn=0\n'
                            'DC_PROBE|op=key_hide|turn=01\nDC_PROBE|op=panel_close|turn=1000001\n', encoding='utf-8')
        result, _ = scan_log(self.log, {})
        self.assertEqual(result['events'], [dict(kind='PROBE', op='send', turn='12'),
                                          dict(kind='PROBE', op='key_show', turn='0'),
                                          dict(kind='PROBE', op='key_hide'), dict(kind='PROBE', op='panel_close')])
        self.assertNotIn('private-value', json.dumps(result))

    def test_next_read_returns_only_appended_events(self):
        self.log.write_bytes(b'DC_LOAD|tag=AAA\n')
        first, cursor = scan_log(self.log, {})
        self.assertEqual(len(first['events']), 1)
        self.assertEqual(scan_log(self.log, cursor)[0]['events'], [])
        with self.log.open('ab') as stream:
            stream.write(b'DC_PROBE|tag=BBB|op=select\n')
        result, _ = scan_log(self.log, cursor)
        self.assertEqual(result['events'], [dict(kind='PROBE', tag='BBB', op='select')])

    def test_partial_line_is_not_consumed(self):
        self.log.write_bytes(b'DC_LOAD|tag=AAA')
        result, cursor = scan_log(self.log, {})
        self.assertEqual(result['events'], [])
        self.assertTrue(result['partial_line'])
        self.assertEqual(cursor['offset'], 0)
        with self.log.open('ab') as stream:
            stream.write(b'\n')
        self.assertEqual(scan_log(self.log, cursor)[0]['events'], [dict(kind='LOAD', tag='AAA')])

    def test_rewritten_log_resets_even_when_larger_than_old_offset(self):
        self.log.write_bytes(b'DC_LOAD|tag=AAA\n')
        _, cursor = scan_log(self.log, {})
        self.log.write_bytes(b'DC_LOAD|tag=BBB\nDC_LOAD|tag=CCC\n')
        result, _ = scan_log(self.log, cursor)
        self.assertTrue(result['reset'])
        self.assertEqual([event['tag'] for event in result['events']], ['BBB', 'CCC'])

    def test_event_limit_keeps_unread_events_for_next_call(self):
        self.log.write_bytes(b'DC_LOAD|tag=AAA\n' * 5)
        result, cursor = scan_log(self.log, {}, limit=2)
        self.assertEqual(len(result['events']), 2)
        self.assertGreater(result['pending_bytes'], 0)
        next_result, _ = scan_log(self.log, cursor, limit=2)
        self.assertEqual(len(next_result['events']), 2)

    def test_first_read_is_bounded_and_reports_skipped_history(self):
        self.log.write_bytes(b'x\n' * 100 + b'DC_LOAD|tag=AAA\n')
        result, _ = scan_log(self.log, {}, max_bytes=64)
        self.assertGreater(result['skipped_bytes'], 0)
        self.assertLessEqual(result['read_bytes'], 64)
        self.assertEqual(result['events'], [dict(kind='LOAD', tag='AAA')])

    def test_slider_diagnostic_keeps_event_type_and_numeric_kind(self):
        self.log.write_bytes(b'slider_diag kind=4 role=2 gen=1 frame=30 thread=40 live=1 active=0 secret=hidden\n')
        result, _ = scan_log(self.log, {})
        self.assertEqual(result['events'][0]['kind'], 'slider_diag')
        self.assertEqual(result['events'][0]['diagnostic_kind'], '4')
        self.assertNotIn('hidden', json.dumps(result))

    def test_error_log_does_not_expose_raw_lines(self):
        self.log.write_bytes(b'Authorization: private-value\nAuthorization: private-value\n')
        result, _ = scan_log(self.log, {}, errors=True)
        self.assertEqual(result['new_lines'], 2)
        self.assertEqual(len(result['fingerprints']), 1)
        self.assertNotIn('private-value', json.dumps(result))

    def test_baseline_skips_existing_lines_without_modifying_source(self):
        original = b'DC_LOAD|tag=AAA\n'
        self.log.write_bytes(original)
        result, cursor = scan_log(self.log, {}, baseline=True)
        self.assertEqual(result['events'], [])
        self.assertEqual(scan_log(self.log, cursor)[0]['events'], [])
        self.assertEqual(self.log.read_bytes(), original)

    def test_missing_log_is_explicit(self):
        result, cursor = scan_log(self.log, {})
        self.assertEqual(result['status'], 'missing')
        self.assertEqual(cursor, {})

    def test_oversized_line_does_not_stall_cursor(self):
        self.log.write_bytes(b'x' * 150 + b'\nDC_LOAD|tag=AAA\n')
        _, cursor = scan_log(self.log, {}, baseline=True)
        self.log.write_bytes(b'x' * 150 + b'\nDC_LOAD|tag=BBB\n')
        results = []
        for _ in range(5):
            result, cursor = scan_log(self.log, cursor, max_bytes=64)
            results.extend(result['events'])
        self.assertEqual(results, [dict(kind='LOAD', tag='BBB')])

    def test_baseline_in_partial_line_does_not_report_old_event(self):
        self.log.write_bytes(b'DC_LOAD|tag=AAA')
        _, cursor = scan_log(self.log, {}, baseline=True)
        with self.log.open('ab') as stream:
            stream.write(b'\nDC_LOAD|tag=BBB\n')
        result, _ = scan_log(self.log, cursor)
        self.assertEqual(result['events'], [dict(kind='LOAD', tag='BBB')])

    def test_cli_refuses_to_overwrite_source_with_cursor(self):
        logs = self.root / 'logs'
        logs.mkdir()
        source = logs / 'game.log'
        original = b'DC_LOAD|tag=AAA\n'
        source.write_bytes(original)
        result = subprocess.run([sys.executable, str(ROOT / 'tools/probe_status.py'),
                                 '--userdir', str(self.root), '--cursor', str(source)],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['error'], 'cursor_is_source')
        self.assertEqual(source.read_bytes(), original)

    def test_cli_round_trip_and_invalid_cursor_fail_closed(self):
        logs = self.root / 'logs'
        logs.mkdir()
        (logs / 'game.log').write_bytes(b'DC_LOAD|tag=AAA\n')
        (logs / 'error.log').write_bytes(b'private-value\n')
        cursor = self.root / 'cursor.json'
        command = [sys.executable, str(ROOT / 'tools/probe_status.py'), '--userdir', str(self.root),
                   '--cursor', str(cursor)]
        first = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertNotIn('private-value', first.stdout)
        self.assertEqual(json.loads(first.stdout)['logs']['game']['events'][0]['tag'], 'AAA')
        second = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)['logs']['game']['events'], [])
        cursor.write_text('{invalid', encoding='utf-8')
        failed = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(failed.returncode, 2)
        self.assertEqual(json.loads(failed.stdout)['error'], 'invalid_cursor')
        self.assertEqual(cursor.read_text(), '{invalid')


if __name__ == '__main__':
    unittest.main()
