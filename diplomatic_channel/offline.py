"""Explicit offline fixtures for disposable game testing. Never enabled by default."""
import re


class OfflineProvider:
    def chat(self, context):
        if context.get('observed_event'):
            return dict(message='[OFFLINE TEST] We propose opening diplomatic talks about this declaration of war.', proposal=None, accept=[])
        latest = context.get('history', [])[-1]['text'] if context.get('history') else ''
        allowed = context.get('facts', {}).get('allowed_equipment', [])
        equipment = next((e for e in allowed if e in latest), None)
        amount = re.search(r'\b([1-9][0-9]{0,4})\b', latest)
        if equipment and amount:
            proposal = dict(kind='direct_delivery', donor=context['player'], recipient=context['speaker'],
                            equipment=equipment, quantity=int(amount[1]))
            return dict(message='[OFFLINE TEST] We accept receiving the proposed direct delivery, subject to the donor’s stock check. / Принимаем прямую поставку при наличии техники у донора.', proposal=proposal, accept=[])
        return dict(message='[OFFLINE TEST] Для тестовой поставки напишите: «Передать 1 infantry_equipment». / To test a delivery, type: “Send 1 infantry_equipment”.', proposal=None, accept=[])
