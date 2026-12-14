import json
import tempfile
import unittest
from pathlib import Path

from diplomatic_channel.core import Rejected
from diplomatic_channel.provider import Provider, validate_url
from diplomatic_channel.settings import Settings
from diplomatic_channel.secrets import protect, unprotect


class FakeHTTP:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def __call__(self, url, body, key, timeout):
        self.calls.append((url, json.loads(body), timeout))
        return self.result


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.settings = Settings(self.temp.name)
        self.settings.values.update(model='fixture-model', base_url='https://example.com/v1')
        self.http = FakeHTTP({'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({'message': 'Здравствуйте', 'proposal': None, 'accept': []}, ensure_ascii=False)}}], 'usage': {'total_tokens': 9}})
        self.provider = Provider(self.settings, lambda: 'fixture-not-a-real-credential', self.http)

    def tearDown(self):
        self.temp.cleanup()

    def test_one_request_bounded_context_and_usage(self):
        result = self.provider.chat(dict(speaker='BBB', history=[], facts={'day': 1}))
        self.assertEqual(result['message'], 'Здравствуйте')
        self.assertEqual(len(self.http.calls), 1)
        body = self.http.calls[0][1]
        self.assertFalse(body['stream'])
        self.assertNotIn('api_key', json.dumps(body))
        self.assertEqual(self.provider.usage['total_tokens'], 9)

    def test_context_prunes_oldest_messages_without_mutating_history(self):
        history = [dict(speaker='AAA', text='x' * 8000) for _ in range(20)]
        context = dict(history=history, speaker='BBB', facts={})
        self.provider.chat(context)
        sent_context = json.loads(self.http.calls[0][1]['messages'][1]['content'])
        self.assertLess(len(sent_context['history']), 20)
        self.assertEqual(len(history), 20)

    def test_rejects_truncated_model_output_no_retry(self):
        self.http.result['choices'][0]['finish_reason'] = 'length'
        with self.assertRaises(Rejected):
            self.provider.chat({})
        self.assertEqual(len(self.http.calls), 1)

    def test_malformed_response_envelopes_are_rejected_without_retry(self):
        self.settings.values['requests_per_minute'] = 100
        for response in (None, [], {}, {'choices': None}, {'choices': []},
                         {'choices': [None]}, {'choices': ['bad']},
                         {'choices': [{'finish_reason': 'stop', 'message': None}]},
                         {'choices': [{'finish_reason': 'stop', 'message': []}]}):
            with self.subTest(response=response):
                self.http.result = response
                before = len(self.http.calls)
                with self.assertRaises(Rejected) as caught:
                    self.provider.chat({})
                self.assertEqual(caught.exception.key, 'api_error')
                self.assertEqual(len(self.http.calls), before + 1)

    def test_rate_budget_persists_after_restart(self):
        self.settings.values['requests_per_day'] = 1
        self.provider.chat({})
        p = Provider(self.settings, lambda: 'fixture', self.http)
        with self.assertRaises(Rejected):
            p.chat({})
        self.assertEqual(len(self.http.calls), 1)

    def test_no_redirect_credentials_or_plain_http(self):
        for url in ['http://example.com/v1', 'https://user:pass@example.com/v1', 'file:///key', 'https://example.com/v1?key=1']:
            with self.subTest(url=url), self.assertRaises(Rejected):
                validate_url(url)
        self.assertEqual(validate_url('https://claude-n-codex.com:8443/v1'), 'https://claude-n-codex.com:8443/v1')

    def test_dpapi_roundtrip_does_not_store_plaintext(self):
        blob = protect('fixture-not-a-real-credential')
        self.assertNotIn(b'fixture-not-a-real-credential', blob)
        self.assertEqual(unprotect(blob), 'fixture-not-a-real-credential')


if __name__ == '__main__':
    unittest.main()
