# Diplomatic Channel

## Текущий этап: игровой функционал HOI4 1.20.1

Для внутриигрового native-профиля добавлен source-маршрут предложений и отдельного Confirm: создание/вступление в альянс, война с существующей целью, передача явных регионов, пакт о ненападении, передача существующих кораблей по классу. **Эти действия ещё не приняты в игре и не считаются готовым релизом.** Есть целевые offline tests и engine parser-only без исполнения. В активную игру новые исходники не установлены.

Мгновенная передача снаряжения в native-профиле отключена: она не отвечает требованию игровой логистики. Автоматическое создание штатного ленд-лиза, доставка самолётов/прочего оборудования по нему и обычный выбор фокуса **пока не реализованы**. Корабли передаются как существующие единицы, а не создаются и не едут конвоями. Произвольный текст ответа никогда не исполняется как код.

Effects по умолчанию выключены; новый `--enable-actions` не заменяет согласия на игровую приёмку. Старый `--enable-delivery` не разрешает новые действия. Подробный статус, ограничения и offline-фразы: `tasks/gameplay-actions.md`. Следующие разделы описывают прежний отдельный desktop/vanilla-1.11 путь, не новый native-профиль.

**RU:** ИИ-дипломатия для одиночной Hearts of Iron IV. **Тестовая сборка 0.1, не готовый релиз. Поставка в самой игре пока не подтверждена.**

**EN:** AI diplomacy for single-player Hearts of Iron IV. **0.1 development build, not a finished release. An actual in-game delivery has not yet been verified.**

Production, divisions, supply, economy and the standard military AI remain unchanged. No Player2 or extra AI subscription is required; configure your own OpenAI-compatible provider. Provider access may incur its own charges.

## Установка и запуск — Windows

Нужен Python 3.11+ с Tk (на текущем тестовом компьютере уже установлен). Сторонние Python-пакеты не нужны.

1. Скачайте исходники в отдельную папку. Запустите **`Start Diplomatic Channel.cmd`** двойным щелчком.
2. Закройте HOI4 и Paradox Launcher. В панели нажмите **«Установить свой мод / тестовый плейсет»**. Добавляются только свой мод и отдельный **неактивный** плейсет `Diplomatic Channel - Vanilla Test`. Старые плейсеты не переключаются и не редактируются.
3. В лаунчере сами выберите этот тестовый плейсет. Только Diplomatic Channel должен быть включён. Для диагностики добавьте `-debug` в параметры запуска игры один раз. Начните **новую одноразовую кампанию без Ironman**, не используйте важный сейв.
4. В игре: **Решения → Дипломатический канал → Открыть канал**. Панель должна быть запущена заранее. Выберите страну из актуального экспорта и нажмите «Открыть диалог».
5. Для первого теста включите в настройках **«Автономный тестовый провайдер»**. API и ключ для этого не нужны. У игрока должен быть хотя бы один винтовочный комплект в запасе: если запас нулевой, в этой одноразовой кампании на паузе распустите одну свою пехотную дивизию, вернув её снаряжение на склад. Это штатное возвращение существующей техники, не её создание модом. Напишите `Передать 1 infantry_equipment`. Появится явно помеченный `[OFFLINE TEST]` ответ и карточка поставки **от игрока собеседнику**.
6. Нажмите **«Согласиться со своими обязательствами»**, затем **«Подтвердить прямую поставку»**. Перед подтверждением поставьте HOI4 на паузу, закройте консоль и включите **английскую раскладку**. Приложение само отправит одну фиксированную команду; ничего вводить в консоль вручную не нужно.
7. Успех — только статус **«Изменения запасов проверены игровой квитанцией»** и замеры: у донора −1, у получателя +1. Дополнительно сравните склады в самой тестовой кампании. Если квитанции нет, это **не успех**; автоматического повтора нет.
8. Для живых переговоров выключите автономный провайдер. В настройках укажите URL `https://claude-n-codex.com:8443/v1`, **точный ID модели, доступной вашему аккаунту**, и ключ. Модель не выбирается наугад. Ключ вводится только в локальном окне и защищается Windows DPAPI. Настройки без ключа сохраняются отдельно от проекта.

**Это прямая поставка, не штатный ленд-лиз:** эффект `send_equipment` переносит уже существующую технику. Перед переносом игра проверяет запас донора, наличие сторон, отсутствие войны между ними, кампанию, игровой день и флаг транзакции. Нет бесплатной техники, дивизий или ресурсов. Первая версия разрешает только `infantry_equipment`, `support_equipment`, `artillery_equipment` ванильного профиля. Количество целое, 1–100000. Отсутствующий запас/неизвестный ID/устаревшая сделка дают отказ; пакты и гарантии пока выключены.

## Install and play — Windows

Python 3.11+ with Tk is required. No third-party Python packages are needed.

1. Extract the project into its own folder and double-click **`Start Diplomatic Channel.cmd`**.
2. Close HOI4 and Paradox Launcher. Click **Install own mod / test playset**. Only the owned mod and the inactive `Diplomatic Channel - Vanilla Test` playset are added. Existing playsets are not changed or selected.
3. Select that playset yourself in the launcher; enable only Diplomatic Channel. Add `-debug` to game launch options once for diagnostics. Start a **new disposable non-Ironman campaign**, never an important save.
4. With the panel already running, use **Decisions → Diplomatic Channel → Open channel**. Select an exported country and open a dialogue.
5. Enable **Offline test provider** in Settings. The player needs at least one infantry equipment item in stock. If none is available, disband one existing infantry division while paused in this disposable campaign to return its equipment to stock; the mod does not create equipment. Type `Send 1 infantry_equipment`. The fixture produces an explicitly marked `[OFFLINE TEST]` reply and a proposed delivery from the player to the representative.
6. Click **Accept my obligations**, then **Confirm direct delivery**. Pause HOI4, close its console and select an **English keyboard layout** first. The companion sends a single fixed command automatically; there is no manual console or copy/paste workflow.
7. Success requires **Stock changes verified by game receipt**, donor −1 and recipient +1, followed by inspection of both stockpiles in the disposable campaign. No receipt means **not verified**, not success. Unknown outcomes are never automatically retried.
8. For real conversations, disable the fixture. Enter `https://claude-n-codex.com:8443/v1`, an exact model ID offered by your provider, and your key in local Settings. Keys are stored with Windows user-bound DPAPI, outside the project. No live provider access is needed for fixture tests.

A **direct delivery**, not vanilla lend-lease, moves existing equipment using `send_equipment`. Both parties must agree independently and the player must explicitly execute the card. The game rechecks stocks and current context. Pacts and guarantees remain disabled until delivery has passed actual engine testing.

## Языки / Languages

Панель: **«Авто / Русский / English»**; переключение сразу, без перезапуска, потери переписки, черновика или полей настроек. «Авто» берёт язык HOI4 из пользовательских настроек; если определить его нельзя — English. Явный выбор сохраняется локально.

Panel language changes immediately. Auto follows detectable HOI4 settings, otherwise English. Explicit selection persists locally. RU/EN dictionaries have automated key and formatting-placeholder parity checks.

**Нативные решения следуют языку HOI4**, а не переключателю панели. Есть русская и английская локализации. Native decisions follow **the game's language**, independently of the panel.

Сообщения не переводятся задним числом. Язык интерфейса не ограничивает язык переговоров. Existing messages retain their original language; you can negotiate in a different language from the interface.

## Переговоры, письма, конференции / Talks, letters, conferences

- Выбор адресата означает **одного** отвечающего в ходе; остальные страны не вызываются моделью автоматически. Context includes only that room's history and exported participant data. Unknown stock quantities, ideology, economy and frontlines are explicitly marked unavailable, not fabricated.
- «Пригласить страну» из личного диалога создаёт **отдельную** комнату; из конференции добавляет участника. Максимум четыре страны с игроком. Личная история не копируется. Share private information only by explicitly writing it into the conference.
- Каждая страна подтверждает только свои обязательства; приглашённый посредник не подписывает за донора, получателя или игрока. No autonomous secret country-to-country negotiations.
- First initiative rule: a declaration of war directly involving the player may trigger one letter from the other country. The game rule selects sender and event; the model only writes the text. Max three letters per seven game days, minimum fourteen game days between letters from one country. Disable initiatives in Settings. No daily model scan, no historical backlog at startup, no automatic API retry.
- Incoming letters have a Reply button and persist locally. A failed initiative request consumes its event instead of building a retry backlog.

## Safety, privacy and compatibility

- Only allowlisted structured delivery proposals. The model cannot run console commands, code, raw effects, file edits or save edits.
- The fixed console bridge is local Windows input automation. It does not inject DLLs, patch the game, block physical input, change keyboard layout or request administrator privileges. It needs the game window foreground and a closed console. Its owned `dc_command.txt` is neutralized after sending.
- A submission is recorded **before** contacting the game. A crash or missing receipt leaves a non-retryable unknown outcome. A persistent game transaction flag also blocks repeat application. Loading/starting a campaign invalidates unsigned cards; reload detection closes the bridge until fresh in-game opening. Loading an older save can roll back game effects: the companion **does not silently replay** them. This is conservative at-most-once submission, not a cross-save transaction system.
- HTTPS is required, certificate validation stays enabled, redirects are refused, responses/context are size-limited. Requests are limited per minute/day and have a finite timeout. Optional `usage` counters are accepted when provided. API errors do not stop the game or execute unconfirmed deals.
- Only compact exported participant facts and the last forty messages of the active room are sent. No save file is read or uploaded. Keys never enter model context, tests or logs. Conversations and settings are local in `%LOCALAPPDATA%/DiplomaticChannel`; game data is in the standard HOI4 Documents directory.
- Profile detection checks the **actual** enabled mods in `dlc_load.json`, not just a playset name. Unknown/conflicting mods or versions fail closed to conversation/read-only mode; manual vanilla selection cannot override a conflict. `profiles/global-mod-template.json` is a template, not a working compatibility claim.

### Evidence matrix — честный статус

| Game / profile | Verified in game / В игре | Tests only / Только тесты | Unsupported / Не поддерживается |
|---|---|---|---|
| 1.11.12 / vanilla-1.11 | **Not yet / Пока нет** | Fixture flow, receipt comparison, stock guard generation, persistence, native localization shape | Live delivery and console behavior not yet confirmed |
| Any / unknown or conflicting mods | Not yet | Effects blocked; reliable exported fields only | Game effects |
| Millennium Dawn / East Showdown | No | No verified profile | Compatibility not claimed |
| Other game versions | No | Read-only guard | Effects until adapter validation |
| Ironman / multiplayer | No | No | Yes |

Automated tests are **not** evidence that the HOI4 engine has executed a transfer. Script balance checks are **not** an engine parser check. The offline provider is deliberately a fixture, not an AI service.

## Откат / Uninstall

В лаунчере выберите другой плейсет, закройте лаунчер и игру. В настройках панели нажмите «Удалить свой мод / тестовый плейсет». Удаляются только принадлежащие проекту файлы и записи. Если мод добавлен вами в другой плейсет, удалите его оттуда вручную сначала: приложение не редактирует чужие плейсеты. Старые сейвы, ваниль и чужие моды не восстанавливаются и не переписываются, потому что установщик их не меняет. Локальная переписка и защищённый ключ остаются; при необходимости удалите `%LOCALAPPDATA%/DiplomaticChannel` самостоятельно.

Select another playset, close HOI4 and its launcher, then use **Uninstall own mod / test playset** in Settings. Only owned files/rows are removed. If you added the mod to another playset yourself, remove that reference manually first. Local conversations/settings/key are retained; delete the local application-data folder yourself if desired. A launcher-database backup is kept locally for recovery, but is never automatically restored over later user changes.

## Tests

```text
python -m unittest discover -s tests -v
```

Tests use fictional tags and fixture responses, not real credentials, saves or provider calls. Tk tests need an interactive Windows desktop. No runtime dependencies beyond the Python standard library.

## License and attribution

MIT. Narrowly adapted interoperability patterns from [Voices of History](https://github.com/tierrewwalessio-crypto/voices-of-history), source revision `3226478a81edfc376d63502fa9708c48d309b447`. See [THIRD_PARTY.md](THIRD_PARTY.md) and the preserved upstream license. The upstream mod is **not bundled**. No Paradox game files, assets, binaries, saves or foreign mod content are distributed. Unofficial project, not affiliated with Paradox Interactive.
