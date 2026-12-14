# Native probe menu: handoff

## Текущий GUI: отдельные настройки, без обучающих подсказок

Runtime текстовой версии: штатный Alt+Tab обеспечил foreground; три Close→Open на паузе, gear/open/close, blank Save без страны, сохранение 0/100, отказ для 101 и восстановление 50 после reopen подтверждены снимками. Worker остановлен stop-marker, stderr пуст. Evidence: `local/native-probe/evidence/settings-window-v1/`. Dropdown проверен без worker и Save: список раскрывается, Anthropic выбирается, затем восстановлен OpenAI; после каждого выбора список скрыт. Evidence: `dropdown-open.png`, `dropdown-anthropic-selected.png`, `dropdown-openai-restored.png` в том же каталоге. Сохранение другого формата не проверялось. Итоговый baseline offline Send/invalidation принят в новой кампании `117039-164879`: повторный blank Save без страны, Send/ответ с очищением ввода и сохранением FRA, Save→пустая карточка и FRA→ENG→FRA без старого offer, сохранность черновика после settings Save и dialog reopen, читаемый русский tooltip Великобритании. Игра/worker штатно остановлены, stderr пуст, crashes=0, 3538 файлов Documents неизменны. После нормализации timestamp новых error.log-сообщений=0; хвост game.log 27 байт без newline не считается полностью разобранным. Confirm/HTTP/поставок не было. Evidence: `local/native-probe/evidence/offline-acceptance-v2/`. English runtime и запуск без `-debug` ещё не проверены.

Новое требование: вместо editbox благосклонности — ползунок HOI4 с отметками 0/25/50/75/100 и мягким snap; значения 76/92 также доступны. В observational диагностике настоящий бегунок визуально перемещается; Create/20 drag/2 release/Destroy одного экземпляра зарегистрированы на TID Present. Close/reopen сохраняет положение. Это ещё не рабочая настройка: значение не связано с Save, soft snap и 76/92 не проверены, внешний setter не доказан. Диагностика завершена, baseline DLL/mod восстановлены, игра/worker остановлены; crashes и новых уникальных ошибок нет, 3538 файлов основного Documents неизменны. Evidence: `local/native-probe/evidence/slider-diagnostic-v1/runtime-result.json`; подробности `tools/native-slider.md`. Это требование и результат имеют приоритет над историческими описаниями ниже.

Локальное исследование shipped HOI4 1.20.1:

- `interface/airwingreorganization.gui:99–142`: `scrollbarType`, `horizontal = 1`, диапазон 0–100, `stepSize = 1`, `startValue = 50`; штатные `GFX_scroll_drager`, `yearslider_background`, `GFX_scroll_left/right`.
- `interface/settings.gui:140–183`: аналогичный master-volume slider. Наличие vanilla-контрола не доказывает доступ к его значению из scripted GUI.
- `common/scripted_guis/_documentation.md:52–75`: кнопочные click effects, visibility/enabled triggers, properties координат/кадров. Привязка scrollbar value к переменной и change/drag callback не найдены. `dirty` (:102–105) — обновление GUI, не slider callback.
- `stepSize = 25` не удовлетворяет требованию 76/92. Подмена настоящего перетаскиваемого ползунка кнопками ±1/presets без согласования не допускается. Перед заменой рабочего поля нужен подтверждённый путь получения/установки значения и отдельная механика snap, не теряющая доступ к соседним integers.
- Статическая проверка native checkout `...\Temp\opencode\dc-hoi4-bridge-review`: готовых scrollbar/slider get/set/find команд нет. `src/bridge.cpp:610–627` хранит только замеченные editbox; `RawGuiName` (:557–566) требует уже известный pointer, `SetText` (:579–584) относится только к CEditBox. `bridge.snap` — снимок полей, не snapping. README checkout ориентирован на 1.19.4; его offsets нельзя переносить на 1.20.1. Это не отменяет отдельно доказанные действующие команды pinned restricted DLL в тестовой 1.20.1.
- **Блокер полноценного slider:** нужны подтверждённые для точного EXE 1.20.1 тип/живой экземпляр, lifetime, значение, getter/setter и notification path. Проверка checkout была только статической, без runtime/pipe/HTTP/изменений DLL. Пока этих контрактов нет, drag/wheel/snap не заявлять рабочими.

### Статическая локализация native scrollbar — не готовый API

Точный `hoi4.exe` 1.20.1: SHA256 `b6eac19f0ebf966a2bf2025c0fd1baa187468e4078ad15bcfbb712a26f65e432`, PE AMD64, preferred ImageBase `0x140000000`. Адреса ниже — RVA файла, не ASLR-адреса процесса.

| Класс | TypeDescriptor | Primary vftable | COL / CHD | Функция установки vftables, кандидат в конструктор |
|---|---|---|---|---|
| `CScrollbar` | `0x33D9030` | `0x2BBCED0` | `0x2E60A38` / `0x2E60A60` | `[0x23162E0, 0x231726B)` |
| `CExtendedScrollbar` | `0x33DACB0` | `0x2BC40B0` | `0x2E64410` / `0x2E64438` | `[0x236A040, 0x236AFFE)` |

Основание: decorated RTTI string → TypeDescriptor → COL (`signature=1`, `offset=0`, совпадающий `pSelf`) → pointer на COL перед vftable → RIP-relative LEA/MOV в `.text`, границы функции по `.pdata`. `.text`: RVA `0x1000`, raw `0x400`; для указанных функций file offset = RVA − `0xC00`.

- Общий `TScrollbar` TD `0x33D9008`, base displacement `+0x80`. `CExtendedScrollbar` не подтверждён наследником `CScrollbar`.
- Secondary vftables: `CScrollbar +0x80→0x2BBD170`, `+0xB0→0x2BBD200`; Extended `+0x80→0x2BC4340`, `+0xB0→0x2BC43D0`.
- Type-классы: `CScrollbarType` TD `0x33DEB00`, vftable `0x2BD00C8`; `CExtendedScrollbarType` TD `0x33DE250`, vftable `0x2BCC650`.
- Числовое ядро установлено отдельным статическим этапом: current float32, min/max/step signed fixed-point ×100000, getter, абсолютные setters и set/notify/reposition path. При step=1 алгоритм включает 76/92. Адреса, dataflow и ограничения: `tools/native-slider.md`. Это не runtime API; преимущественный snap к пяти отметкам ещё не реализован. Живой экземпляр, lifetime и GUI-thread контракт остаются независимыми блокерами.
- В reviewed `src/dc_probe.cpp:3048–3091` bridge исполняет очередь из hook `Present`. Это доказывает поток исполнения bridge-команд, **не** тождество с потоком GUI-событий scrollbar. Комментария «main thread» недостаточно для такого вывода.
- Registry/lifetime текстовых полей в `src/dc_probe.cpp:625–652` поддерживается insert/dtor hooks CEditBox. Обобщённого registry нет; mutex и проверка vftable сами по себе не доказывают lifetime нового slider, отсутствие reentrancy и корректность reuse адреса. Не сохранять сырой pointer между командами без подтверждённой invalidation/generation-модели.

Основной source — `probe_gui.py`, отдельное окно — `probe_settings.py`, scripted GUI/router — `local_probe.py`. Новый раздел имеет приоритет над историческим макетом ниже.

- Вместо технической панели — шестерёнка `GFX_theater_group_settings_btn` `(848,25)`, ванильный DDS 23×23 визуально подтверждён как gear.
- Отдельное child-окно `dc_local_settings_window`: `(230,70)`, 600×560 относительно главного. Оно содержит формат Anthropic/OpenAI, URL, модель, **благосклонность 0–100**, сохранение и короткий статус. Это не sampling temperature: такой параметр удалён из конфигурации и обоих API payload.
- Dropdown составлен из обычных кнопок с scripted visibility, без выдуманного comboBox API. Только country-full-name tooltip сохранён. Enter-подсказка, blank-help и длинные режимные инструкции не показываются.
- Старый config-event обслуживается прежним guard; новый контекст окна создаётся `config_open`, обновляется `config_refresh` перед Save, включает campaign/player/day/revision/session и защищён от отката revision/day. Эти два события не освобождают busy, принадлежащий Save. Modern-поля после сохранения не очищаются, чтобы не терять новый черновик.
- Source/staged и 140 целевых тестов PASS; реальные API ответы на 0/50/100 проверены отдельно. Частичная игровая приёмка текстовой версии перечислена выше; не переносить её на ещё не реализованный ползунок. Экспериментальная DLL и Enter не включались.

API-контракты сверены по Context7: [Anthropic SDK migration](https://github.com/anthropics/anthropic-sdk-python/blob/main/MIGRATION.md), [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). Используются REST Messages (`anthropic-version: 2023-06-01`) и Chat Completions, без sampling-параметров, redirects и retries.

## Исправление после игровой проверки

Родитель получил реальную ошибку: `textureFile is only supported if instantTextBoxType = no` на обоих editbox. Первоначальный static PASS не проверял совместимость этих свойств; ссылка на два разных vanilla-примера не обосновывала их сочетание.

Минимальное исправление: удалить `textureFile`, сохранить `editBoxType`, `instantTextBoxType = yes`, IDs, позиции/размеры, padding 8 × 8 и cursor. Перед каждым полем добавить отдельный container background со штатным `console_background` и `alwaystransparent = yes`: `dc_target_frame` `(40,580,200,40)`, `dc_input_frame` `(292,468,568,44)`. Он совпадает с границами поля, но отличается от большой панели; рамка 8 × 8 задаётся cornered sprite. Рабочие editbox остаются root-level siblings, не перемещаются внутрь контейнеров.

Схема подтверждена `interface/chat.gui:40–63`, sprite — `interface/core.gfx:391–397`. Исправление ещё **не проверено мной в игре**: нужно подтвердить видимость рамок, попадание мышью/фокус и отсутствие исходных ошибок. Родитель уже интегрировал импорт GUI, динамическую карточку, busy/status; следующие пункты сохраняют исходный контракт, не являются заявлением, что эти части всё ещё отсутствуют. Экспериментальные scope widgets/RETURN в staged mod не изменялись и этими source-тестами не покрываются.

## Основание и дизайн

Требования: `TODO.md`, раздел 4, настройки из раздела 3, отдельное требование Enter. Просмотрен `steam-preflight-3476000.png`: это **старый** интерфейс, не результат работы. Ранее обещанный именованный стиль в найденной документации не описан. Используется native HOI4: металлическая рамка, тёмные текстурные панели, штатные шрифты/кнопки, без HTML и нового арта.

План: основная работа справа; получатель/временная техническая область слева; Send рядом с вводом, Confirm только в карточке сделки. Нет декоративных индикаторов подключения/сохранения. Цветовой словарь приблизительный, без override DDS: железо `#2B2D27`, панель `#1F211E`, углубление `#10120F`, текст `#DAD7C8`, вторичный `#9D9C85`. Реальные цвета задаёт vanilla. `hoi_24header` — заголовок, `hoi_18mbs` — диалог/управление, `hoi_16mbs` — пояснения. Внешний отступ 24, внутренний 16, межпанельный 16–20 GUI units. Лишние декоративные рамки/мнимые интерактивные флаги исключены.

Окно 1060 × 700, прежняя привязка `top_bar`, позиция `(500,150)`, переносимое. Рабочие bridge/effect IDs остаются непосредственными детьми `dc_local_window`.

```text
┌ [DC_LOCAL_TITLE]                                 Close ┐
│ status  [DC_LOCAL_HINT]: фактический режим/операция      │
│ ┌ recipient 232×272 ┐  ┌ conversation 760×288 ────────┐ │
│ │ reserved flag    │  │ [DC_LOCAL_REPLY] 728×216      │ │
│ │ localized name   │  │                              │ │
│ │ bounded/clipped  │  │                              │ │
│ └──────────────────┘  └──────────────────────────────┘ │
│ ┌ settings 232×268 ┐   ┌ message 760×116 ─────────────┐ │
│ │ temporary-input │   │ [visible inset field] Send   │ │
│ │ explanation     │   │ honest Enter hint            │ │
│ │ [target tag]    │   └──────────────────────────────┘ │
│ │                 │   ┌ offer 760×120 ───────────────┐ │
│ │                 │   │ [DC_LOCAL_OFFER]    Confirm  │ │
│ └─────────────────┘   └──────────────────────────────┘ │
└───────────────────────────────────────────────────────┘
```

Флаг-слот `(104,172,72,48)`, под ним clip-контейнер `(40,236,200,72)` и название 192 × 64 с `fixedsize`/`truncate`. Это **пустые точки интеграции**, не работающий picker. Полное имя/tooltip ещё не связаны с данными. `dc_local_target` оставлен в нижней левой технической панели: текущий bridge продолжает его читать. Замена ручного тега выбором флага пока не завершена.

## Обязательная интеграция родителем

1. Импортировать `GUI` из `diplomatic_channel.probe_gui` вместо старой строки. Сохранить `dc_send_click`, `dc_confirm_click`, `dc_close_click` и backend-проверки сделок; второго канала отправки не создавать.
2. Defined text `DC_LOCAL_TITLE`, `DC_LOCAL_HINT`, `DC_LOCAL_REPLY` должны разрешать текущие динамические локализации; title/hint уже переданы локализационному агенту.
3. **Новый контракт карточки:** `DC_LOCAL_OFFER` → `dc_local_offer_details`. В обеих локализациях начальное значение `dc_local_offer_details` брать из согласованного `dc_local_no_offer`. Worker обновляет `bridge.display('dc_local_offer_details', ...)` при предложении, инвалидировании, подтверждении и ошибке. Без этого не объявлять GUI завершённым: постоянное «нет предложения» ложно при реальном предложении в transcript. Карточка — краткое резюме, полные условия остаются в переписке.
4. Статические ключи: `dc_local_recipient`, `dc_local_conversation`, `dc_local_message`, `dc_local_offer`, `dc_local_no_offer`, `dc_local_settings`, `dc_local_status`. Существующие `dc_local_send`, `dc_local_confirm`, `dc_local_close` сохранены.
5. **Новый статический ключ `dc_local_target_hint`:** RU «Временный ввод тега страны. Выбор флагом ещё не подключён.»; EN «Temporary country-tag input. Flag selection is not connected yet.»
6. **Новый ключ `dc_local_enter_hint`:** пока Enter не подключён, RU «Используйте «Отправить». Enter пока недоступен.» / EN «Use Send. Enter is not available yet.» Только после безопасной интеграции заменить на RU «Enter — отправить сообщение» / EN «Enter — send message». Shift+Enter/multiline не обещать.
7. `[DC_LOCAL_HINT]` — место режима/статуса. Перед запросом показать локализованное «Ожидание ответа…» и запретить повторный Send, после ответа/ошибки восстановить фактический режим. GUI-файл сам запросы не отслеживает; backend-проверка токена Confirm всегда обязательна.
8. Picker-агент привязывает реальный флаг, локализованное имя и **полное имя в tooltip**. Догадки о scope/array в GUI отсутствуют. После интеграции проверить «Соединённое Королевство Великобритании и Северной Ирландии» / «United Kingdom of Great Britain and Northern Ireland». Только затем убрать временный tag-input и заменить источник target.
9. URL/model/key/settings-screen пока не реализованы. **Не добавлять обычный editbox ключа:** подтверждённой маскировки/защиты bridge нет. Заголовок Settings в этой промежуточной панели не означает готовые API-настройки.

## Enter: установленный факт и необходимая интеграция

**Работающего Enter в изменении нет намеренно.** Vanilla подтверждает только `buttonType.shortcut = "RETURN"`: `interface/findview.gui:83–93` (editbox отдельно, строки 44–50); `countryintelligenceagencyview.gui:846–855` (editbox 812–818). Это не доказывает ограничение фокусом сообщения или подавление key-repeat. Подтверждённого `.gui`-свойства `on_enter` не найдено. Глобальный RETURN и hotkey на Confirm не добавлены; тест запрещает их.

Минимальный native/backend путь, **не существующий API**:

- На GUI thread проверить свежий key-down Enter: чат видим, активен разговор, фокус **строго** `dc_local_input`, нет picker/settings/modal и запроса, `text.strip()` не пустой. Не перехватывать URL/model/key/target.
- Активировать тот же обработчик `dc_send` → **существующий** `dc_send_click`; без отдельного HTTP/effect и без синтеза системного Enter. Confirm в этом маршруте отсутствует.
- Общий для клика/Enter in-flight latch установить до enqueue; key-repeat игнорировать до key-up. Общий request/event ID отбрасывает повтор принятого события, но не новое одинаковое сообщение после завершения. Во время ожидания события не должны копиться в очереди. Backend `strip()`/rate-limit сохранить.
- Снять in-flight в одном обработчике результата/ошибки; таймаут не повторять автоматически. Target/session/offer token по-прежнему перепроверяет backend.

Текущий Python `NativeBridge` предоставляет input/clear/display/effect, но не focus/key-event/GUI-activation. Без изменения bridge безопасный Enter нельзя честно реализовать в разрешённых трёх файлах.

## Проверенные vanilla примеры

Все пути относительны установленному `<каталог установки HOI4>`.

- `interface/core.gfx:203–237`: использованные `GFX_tiled_window_thin_border`, `GFX_tiled_window2_1b_border`, `GFX_tiled_window_1b_border`; `:534–539`: `GFX_button_148x34`.
- `countryconstructionsview.gui:18`, `countrydecisionview.gui:17`, `chat.gui:21–28`: tiled backgrounds контейнеров.
- `chat.gui:40–63`: отдельный container background `console_background`/`alwaystransparent = yes` позади `instantTextBoxType = yes` editbox. `core.gfx:391–397`: этот cornered sprite использует `small_tiles_dialog.dds` и рамку 8 × 8. `core.gui:26–37` использует `textureFile` только с `instantTextBoxType = no` и **не является примером допустимой текстуры у instant-editbox**. DDS существует, но наличие файла не подтверждает совместимость GUI-свойств.
- `countrydiplomacyview.gui:55–63`: ограниченный `fixedsize` country-name; `countryintelligenceagencyview.gui:787–799`: `truncate = yes`; `airwingdetails.gui:273–278`: clipping контейнера; `acesview.gui:29–38`: text box/`hoi_18mbs`.

## Проверки и пределы результата

`python -B -m unittest discover -s tests -p test_probe_gui.py -v` — **10 статических тестов PASS**. Новая регрессия сначала падает на исходном `textureFile`: instant-editbox не должен иметь эту несовместимую текстуру, тип/IDs и root-level положение должны сохраниться. Проверяются отдельные click-through backgrounds, совпадение с геометрией полей, вложенность в большие панели, порядок объявления до editbox, внутренние отступы/caret. Остальные проверки: IDs/строки, отступы/пересечения, название, карточка, запрет глобального Enter/secret editbox, allowlist sprites. Это свойства исходного GUI, не доказательство обработки кликов/отрисовки движком.

Fit — **арифметика, не измерение игры**: позиция/размер × scale 1.0/1.25/1.5 плюс условный верхний запас 120 физических px помещаются в 2560 × 1440. Реальные origin `top_bar`, GUI scale, DDS, caret/focus и Cyrillic не проверялись. Больший scale не заявлен. Нужна разрешённая визуальная проверка в игре.

Переписка — bounded-блок последних сообщений, не scrolling history: очень длинный текст обрежется областью 728 × 216. Автоскролл/реальный перенос шрифта не доказаны; фальшивого scrollbar нет. Tooltip длинного имени, данные сделки, waiting/disabled Send и Enter (удержание/дубль/закрытый чат/другие поля) требуют интеграции и игровой проверки. Python PASS этого не доказывает.

Запись только в `probe_gui.py`, `test_probe_gui.py`, этот документ. Игра/worker/HTTP/installation/profile/save/секреты/чужие source не затронуты; коммитов нет.
