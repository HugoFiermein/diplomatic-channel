"""Explicit offline fixtures for disposable game testing. Never enabled by default."""
import re


def _gameplay_proposal(context, text):
    player, speaker = context['player'], context['speaker']
    simple = {'создать альянс': 'create_faction', 'create faction': 'create_faction',
              'вступить в альянс': 'join_faction', 'join faction': 'join_faction',
              'пакт о ненападении': 'non_aggression', 'non-aggression pact': 'non_aggression'}
    proposal = None
    if text.strip().casefold() in simple:
        proposal = dict(kind=simple[text.strip().casefold()], actor=player, partner=speaker)
    elif text.strip().casefold() in ('вступите в наш альянс', 'join our faction'):
        proposal = dict(kind='join_faction', actor=speaker, partner=player)
    elif match := re.fullmatch(r'(объявить войну|объявите войну|declare war on)\s+([A-Z][A-Z0-9]{2})', text.strip(), re.I):
        actor, partner = (speaker, player) if match[1].casefold() == 'объявите войну' else (player, speaker)
        proposal = dict(kind='declare_war', actor=actor, partner=partner, target=match[2].upper(), war_goal='annex_everything')
    elif match := re.fullmatch(r'(?:передать регионы|transfer states)\s+([0-9]+(?:\s*,\s*[0-9]+)*)', text.strip(), re.I):
        proposal = dict(kind='transfer_states', donor=player, recipient=speaker,
                        states=[int(s.strip()) for s in match[1].split(',')])
    elif match := re.fullmatch(r'(?:передать корабли|transfer ships)\s+([a-z_]+)\s+([1-9][0-9]{0,2})', text.strip(), re.I):
        proposal = dict(kind='transfer_ships', donor=player, recipient=speaker,
                        ship_type=match[1].lower(), quantity=int(match[2]))
    if proposal and proposal['kind'] in context.get('facts', {}).get('allowed_actions', []):
        return proposal
    return None


class OfflineProvider:
    def chat(self, context):
        if context.get('observed_event'):
            return dict(message='[OFFLINE TEST] We propose opening diplomatic talks about this declaration of war.', proposal=None, accept=[])
        latest = context.get('history', [])[-1]['text'] if context.get('history') else ''
        proposal = _gameplay_proposal(context, latest)
        if proposal is not None:
            return dict(message='[OFFLINE TEST] Только предложение; нужно отдельное подтверждение и проверка условий игрой. / Proposal only; separate confirmation and game checks required.', proposal=proposal, accept=[])
        allowed = context.get('facts', {}).get('allowed_equipment', [])
        if 'direct_delivery' not in context.get('facts', {}).get('allowed_actions', ['direct_delivery']):
            return dict(message='[OFFLINE TEST] Автономный ответ без игрового действия. / Offline reply; no game action.', proposal=None, accept=[])
        equipment = next((e for e in allowed if e in latest), None)
        amount = re.search(r'\b([1-9][0-9]{0,4})\b', latest)
        if equipment and amount:
            proposal = dict(kind='direct_delivery', donor=context['player'], recipient=context['speaker'],
                            equipment=equipment, quantity=int(amount[1]))
            return dict(message='[OFFLINE TEST] We accept receiving the proposed direct delivery, subject to the donor’s stock check. / Принимаем прямую поставку при наличии техники у донора.', proposal=proposal, accept=[])
        return dict(message='[OFFLINE TEST] Для тестовой поставки напишите: «Передать 1 infantry_equipment». / To test a delivery, type: “Send 1 infantry_equipment”.', proposal=None, accept=[])
