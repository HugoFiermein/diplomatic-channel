# Diplomatic Channel

**RU:** Мод ИИ-дипломатии для одиночной Hearts of Iron IV. **Разработка, не готовый релиз. В HOI4 пока не проверен.**

**EN:** AI diplomacy companion for single-player Hearts of Iron IV. **Under development, not a playable release yet. No in-game verification has been completed.**

## Реальное состояние / Actual status

- Negotiation domain, separate rooms, independent assent, persistent at-most-once submission journal: automated tests only.
- Direct-delivery effect generator with stock check and before/after receipt: generated-script tests only, **not engine validation**.
- Initial native Python/Tk panel supports `Авто / Русский / English`, immediate switching and local persistence. Chat messages are never translated by UI selection.
- Detected local game reports **1.11.12 Barbarossa**. No compatibility claims for newer versions.
- No game installation, existing playset, save or third-party mod has been modified.
- API transport, DPAPI key storage, compact native export, log ingestion and generated delivery receipts are implemented and fixture-tested. **No live provider request or HOI4 engine validation has been completed.** Installation and full panel wiring are still being implemented; this snapshot is not a playable release.

## Языки / Languages

Панель: переключатель языка без перезапуска; «Авто» читает язык HOI4, иначе English. Настройки хранятся вне репозитория в `%LOCALAPPDATA%/DiplomaticChannel`. Сообщения переговоров хранят исходный язык, независимо от интерфейса.

Panel: language changes immediately without resetting settings or conversations. Auto follows HOI4 settings when detectable, otherwise English. Explicit selection is persisted locally. Existing messages retain their original language; negotiations may use any language.

Native HOI4 screens follow **the game's language**, not the panel selector. Both native localizations (Russian and English) are supplied with the game adapter.

## Development

Windows, existing Python 3.11 with Tk, no third-party runtime dependencies:

```text
python -m unittest discover -s tests -v
python -m diplomatic_channel.ui
```

`config.example.json` contains non-secret defaults. Do not put an API key in it. No actual API requests have been made in this snapshot.

## Architecture / Safety

`diplomatic_channel/core.py`: country/date/equipment-agnostic negotiation domain.
`adapter.py`: narrow HOI4 templates; only allowlisted direct equipment deliveries. No model console/code execution, no save editing, no free units/resources.
`i18n.py`: RU/EN UI and error dictionaries with key/format parity tests.

Unknown or conflicting mod sets are read-only. Manual vanilla selection does not override active foreign mods. Confirming a submission is journaled **before** contacting the game. Unknown outcomes are never automatically retried. Loading an older save may roll back game effects; the companion does not silently replay them.

## Compatibility evidence

| Game / profile | Verified in game | Automated tests only | Unsupported |
|---|---|---|---|
| 1.11.12 / vanilla-1.11 | No | Domain, script generation, profile guard | Actual delivery pending |
| Any / unknown or conflicting mods | No | Read-only guard | All game effects |
| Millennium Dawn / East Showdown | No | No | No verified profile; installed content not found |
| Ironman / multiplayer | No | No | Yes |

## Attribution

Research and narrowly adapted patterns from [Voices of History](https://github.com/tierrewwalessio-crypto/voices-of-history), commit `3226478a81edfc376d63502fa9708c48d309b447`, MIT. See [THIRD_PARTY.md](THIRD_PARTY.md) and the preserved license. The upstream mod is **not bundled**. No Paradox game files are distributed.
