"""UI messages; saved diplomatic text is deliberately never translated."""
import re

EN = {
    'title': 'Diplomatic Channel', 'language': 'Interface language', 'auto': 'Auto',
    'russian': 'Русский', 'english': 'English', 'prototype': 'Development build — not yet verified in HOI4.',
    'waiting': 'In HOI4, open Decisions → Diplomatic Channel → Open channel.',
    'settings': 'Settings', 'save': 'Save locally', 'endpoint': 'API base URL', 'model': 'Model ID',
    'key': 'API key (stored with Windows DPAPI)', 'profile': 'Compatibility profile',
    'initiative': 'Enable country initiatives', 'usage': 'Track optional usage counters',
    'rpm': 'Requests per minute', 'rpd': 'Requests per day', 'timeout': 'Request timeout (seconds)',
    'max_tokens': 'Maximum output tokens', 'country': 'Country', 'open': 'Open dialogue',
    'invite': 'Invite country', 'address': 'Address this country', 'send': 'Send', 'inbox': 'Inbox',
    'reply': 'Reply', 'accept': 'Accept my obligations', 'execute': 'Confirm direct delivery',
    'refresh': 'Refresh', 'rooms': 'Conversations', 'deals': 'Deal cards', 'no_deals': 'No proposed deals.',
    'delivery': 'Direct delivery: {donor} → {recipient}; {equipment} × {quantity}',
    'accepted': 'Agreed: {countries}', 'status': 'Status: {status}', 'proposed': 'Awaiting agreement',
    'submitted': 'Sent to game; awaiting receipt', 'verified': 'Stock changes verified by game receipt',
    'uncertain': 'Uncertain outcome — will NOT retry', 'expired': 'Expired after loading / context change',
    'rejected': 'Rejected by game; no automatic retry', 'confirm_title': 'Execute deal?',
    'confirm_body': '{delivery}\nThe game must be paused, with the console closed.\nExecute once?',
    'api_busy': 'Waiting for API. The game continues; no deal is executed automatically.',
    'saved': 'Settings saved locally.', 'api_error': 'API unavailable or invalid response. No effects applied; retry manually.',
    'rate_limit': 'Request budget reached. No automatic retry.', 'api_config': 'Configure HTTPS endpoint, model and key first.',
    'bad_settings': 'Invalid setting. Use positive integer limits and a valid endpoint.',
    'profile_readonly': 'Read-only diplomacy: {reason}', 'profile_ready': 'Vanilla 1.11 adapter; in-game verification pending.',
    'no_country': 'Select a country exported by the current campaign.',
    'no_room': 'Open a dialogue first.', 'no_selection': 'Select a deal or incoming letter.',
    'bridge_missing': 'HOI4 window not found or not foreground. Nothing was sent.',
    'bridge_unverified': 'Bridge is not acknowledged. Reopen the channel in HOI4.',
    'bridge_sent': 'Command sent once. Waiting for in-game receipt; no automatic retries.',
    'loaded': 'Campaign loaded: pending deals expired; initiatives have no backlog.',
    'incoming': '{country}: {kind}', 'war': 'A declaration of war concerns this country',
    'letter_prompt': 'Send a brief diplomatic initiative in response to this observed event: {kind}. No deal or acceptance.',
    'share_hint': 'A new conference does not copy private messages. Share information by typing it explicitly.',
    'not_supported': 'Not supported in this build.', 'unknown_profile': 'Unknown or conflicting playset',
    'invalid_id': 'Invalid identifier.', 'action_only': 'Only a structured direct delivery is permitted.',
    'same_parties': 'Donor and recipient must differ.', 'bad_quantity': 'Quantity must be an integer from 1 to 100000.',
    'no_campaign_id': 'No reliable campaign identifier.', 'open_current': 'Open the channel in the current campaign.',
    'wrong_room': 'Room does not belong to the current campaign.', 'other_country': 'Select another country.',
    'already_member': 'Country is already in the room.', 'room_full': 'Maximum four countries including the player.',
    'not_member': 'Sender is not a room member.', 'bad_message': 'Message must contain 1–8000 characters.',
    'proposal_parties': 'Only a party to a proposal in this room can make it.', 'deal_missing': 'Deal not found in this campaign.',
    'stale_deal': 'Deal expired or already sent. Negotiate again.', 'own_obligation': 'A country cannot sign another party’s obligation.',
    'self_assent': 'A representative may accept only for their own country.', 'replay': 'Repeat execution or expired deal is forbidden.',
    'need_assent': 'Both parties must agree separately.', 'wrong_receipt': 'Receipt belongs to a different campaign.',
    'bad_receipt': 'Receipt has no verifiable measurements.', 'changed_session': 'Game was reloaded during the request. Response discarded.',
    'bad_response': 'Invalid API response structure. No actions.', 'bad_response_text': 'Invalid API response text.',
    'bad_accept': 'Invalid acceptance list.', 'cross_room': 'Cannot sign a deal from another room.',
    'effects_disabled': 'Operations disabled: {reason}', 'unknown_equipment': 'Equipment ID unknown to profile. No changes.',
    'bad_deal_id': 'Invalid deal ID.', 'bad_campaign': 'Invalid campaign ID.', 'bad_tag': 'Game tag unsupported by adapter.',
    'bad_day': 'Invalid game day.', 'bad_mods': 'Could not read the active mods in dlc_load.json.',
    'foreign_mods': 'Unknown or conflicting mod set: {mods}', 'unsupported_version': 'Effects not verified for game version {version}',
    'readonly_profile': 'Selected profile does not allow game effects: {profile}',
    'key_windows': 'Secure key storage requires Windows.', 'key_failed': 'Windows could not protect or read the API key.',
    'install': 'Install own mod / test playset', 'installed': 'Own mod and inactive test playset installed. Existing playsets unchanged.',
    'install_close': 'Close HOI4 and Paradox Launcher before installation.', 'install_conflict': 'An existing unowned file conflicts with installation.',
    'diagnostic': 'Diagnostics', 'error': 'Error', 'stock': 'Insufficient stock or parties are unavailable/at war.',
    'stale': 'Game rejected stale context or an already processed transaction.',
}

RU = {
    'title': 'Diplomatic Channel', 'language': 'Язык интерфейса', 'auto': 'Авто',
    'russian': 'Русский', 'english': 'English', 'prototype': 'Сборка в разработке — пока не проверена в HOI4.',
    'waiting': 'В HOI4 откройте Решения → Дипломатический канал → Открыть канал.',
    'settings': 'Настройки', 'save': 'Сохранить локально', 'endpoint': 'Базовый URL API', 'model': 'ID модели',
    'key': 'API-ключ (хранится через Windows DPAPI)', 'profile': 'Профиль совместимости',
    'initiative': 'Разрешить инициативу стран', 'usage': 'Учитывать usage, если провайдер его возвращает',
    'rpm': 'Запросов в минуту', 'rpd': 'Запросов в сутки', 'timeout': 'Тайм-аут запроса (секунды)',
    'max_tokens': 'Максимум выходных токенов', 'country': 'Страна', 'open': 'Открыть диалог',
    'invite': 'Пригласить страну', 'address': 'Обратиться к стране', 'send': 'Отправить', 'inbox': 'Входящие',
    'reply': 'Ответить', 'accept': 'Согласиться со своими обязательствами', 'execute': 'Подтвердить прямую поставку',
    'refresh': 'Обновить', 'rooms': 'Переписка', 'deals': 'Карточки сделок', 'no_deals': 'Предложенных сделок нет.',
    'delivery': 'Прямая поставка: {donor} → {recipient}; {equipment} × {quantity}',
    'accepted': 'Согласились: {countries}', 'status': 'Статус: {status}', 'proposed': 'Ожидает согласия сторон',
    'submitted': 'Отправлена в игру; ожидается квитанция', 'verified': 'Изменения запасов проверены игровой квитанцией',
    'uncertain': 'Результат неопределён — повтор НЕ выполняется', 'expired': 'Истекла после загрузки / смены контекста',
    'rejected': 'Отказ игры; автоматического повтора нет', 'confirm_title': 'Применить сделку?',
    'confirm_body': '{delivery}\nИгра должна быть на паузе, консоль закрыта.\nВыполнить один раз?',
    'api_busy': 'Ожидание API. Игра продолжается; сделки автоматически не исполняются.',
    'saved': 'Настройки сохранены локально.', 'api_error': 'API недоступен или вернул неверный ответ. Эффектов нет; повторите вручную.',
    'rate_limit': 'Лимит запросов исчерпан. Автоматического повтора нет.', 'api_config': 'Сначала настройте HTTPS endpoint, модель и ключ.',
    'bad_settings': 'Неверная настройка. Нужны положительные целые лимиты и допустимый endpoint.',
    'profile_readonly': 'Дипломатия только для чтения: {reason}', 'profile_ready': 'Адаптер ванили 1.11; игровая проверка ещё не пройдена.',
    'no_country': 'Выберите страну из экспорта текущей кампании.',
    'no_room': 'Сначала откройте диалог.', 'no_selection': 'Выберите сделку или входящее письмо.',
    'bridge_missing': 'Окно HOI4 не найдено или не на переднем плане. Ничего не отправлено.',
    'bridge_unverified': 'Нет подтверждения моста. Откройте канал в HOI4 заново.',
    'bridge_sent': 'Команда отправлена один раз. Ожидается игровая квитанция; автоповторов нет.',
    'loaded': 'Кампания загружена: неподтверждённые сделки устарели; накопленных писем нет.',
    'incoming': '{country}: {kind}', 'war': 'Объявление войны затрагивает эту страну',
    'letter_prompt': 'Напиши краткое инициативное дипломатическое письмо по наблюдаемому событию: {kind}. Без сделки и согласий.',
    'share_hint': 'Новая конференция не копирует личные сообщения. Делитесь сведениями явно, текстом.',
    'not_supported': 'Не поддерживается в этой сборке.', 'unknown_profile': 'Неизвестный или конфликтующий плейсет',
    'invalid_id': 'Недопустимый идентификатор.', 'action_only': 'Разрешена только структурированная прямая поставка.',
    'same_parties': 'Донор и получатель должны различаться.', 'bad_quantity': 'Количество должно быть целым числом от 1 до 100000.',
    'no_campaign_id': 'Нет надёжного идентификатора кампании.', 'open_current': 'Откройте дипломатический канал в текущей кампании.',
    'wrong_room': 'Комната не принадлежит текущей кампании.', 'other_country': 'Выберите другую страну.',
    'already_member': 'Страна уже в комнате.', 'room_full': 'Максимум четыре страны вместе с игроком.',
    'not_member': 'Отправитель не входит в комнату.', 'bad_message': 'Сообщение должно содержать 1–8000 символов.',
    'proposal_parties': 'Предложение допустимо только от одной из его сторон в комнате.', 'deal_missing': 'Сделка не найдена в этой кампании.',
    'stale_deal': 'Сделка устарела или уже отправлена. Договоритесь заново.', 'own_obligation': 'Страна не может подписать чужое обязательство.',
    'self_assent': 'Представитель подтверждает только собственное согласие.', 'replay': 'Повторное исполнение или устаревшая сделка запрещены.',
    'need_assent': 'Нужно отдельное согласие обеих сторон.', 'wrong_receipt': 'Квитанция другой кампании.',
    'bad_receipt': 'Квитанция не содержит проверяемые замеры.', 'changed_session': 'Во время запроса игра была загружена заново. Ответ не применяется.',
    'bad_response': 'API вернул неверную структуру ответа. Никаких действий.', 'bad_response_text': 'Неверный текст ответа API.',
    'bad_accept': 'Неверный список согласий.', 'cross_room': 'Нельзя подписывать сделку из другой комнаты.',
    'effects_disabled': 'Операции отключены: {reason}', 'unknown_equipment': 'ID техники неизвестен профилю. Изменений нет.',
    'bad_deal_id': 'Неверный ID сделки.', 'bad_campaign': 'Неверный ID кампании.', 'bad_tag': 'Игровой тег не поддерживается адаптером.',
    'bad_day': 'Неверный игровой день.', 'bad_mods': 'Не удалось прочитать фактически включённые моды dlc_load.json.',
    'foreign_mods': 'Неизвестный или конфликтующий набор модов: {mods}', 'unsupported_version': 'Игровые эффекты не проверены для версии {version}',
    'readonly_profile': 'Выбран профиль без разрешённых игровых эффектов: {profile}',
    'key_windows': 'Защищённое хранение ключа требует Windows.', 'key_failed': 'Windows не удалось защитить или прочитать API-ключ.',
    'install': 'Установить свой мод / тестовый плейсет', 'installed': 'Свой мод и неактивный тестовый плейсет установлены. Существующие плейсеты не изменены.',
    'install_close': 'Перед установкой закройте HOI4 и Paradox Launcher.', 'install_conflict': 'Установке мешает существующий файл, не принадлежащий проекту.',
    'diagnostic': 'Диагностика', 'error': 'Ошибка', 'stock': 'Недостаточный запас, стороны недоступны или воюют между собой.',
    'stale': 'Игра отклонила устаревший контекст или уже обработанную транзакцию.',
}


def game_language(userdir):
    for name in ('settings.txt', 'pdx_settings.txt'):
        try:
            text = (userdir / name).read_text(encoding='utf-8-sig')
        except OSError:
            continue
        m = re.search(r'(?:language|l_english)\s*[:=]\s*"?(l_)?(russian|english)', text, re.I)
        if m:
            return 'ru' if m[2].lower() == 'russian' else 'en'
    return 'en'


class Language:
    def __init__(self, selected='auto', detected='en'):
        self.selected, self.detected = selected, detected

    def text(self, key, **values):
        lang = self.detected if self.selected == 'auto' else self.selected
        return (RU if lang == 'ru' else EN).get(key, key).format(**values)
