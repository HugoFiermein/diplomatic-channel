# Third-party attribution

## Voices of History — MIT

Source: https://github.com/tierrewwalessio-crypto/voices-of-history
Reviewed revision: `3226478a81edfc376d63502fa9708c48d309b447`.
Copyright (c) 2026 Voices of History — HOI4 AI Mod contributors.
Full upstream license, preserved verbatim: `third_party/Voices-of-History-LICENSE.txt`.

Narrowly adapted patterns:
- `ARCHITECTURE.md`, `mod/.../common/scripted_effects/ai_diplo_export.txt`: prefixed, pipe-delimited game.log state export.
- `middleware/llm_client.py`: bounded OpenAI-compatible chat-completions exchange and usage extraction (transport is independently implemented using the Python standard library).
- `middleware/injector.py`: fixed `run <owned file>` bridge design. Implementation does not copy input blocking, broad console execution, foreground fallbacks, or third-party input dependencies.

No upstream game content, assets, strategic pilot, Player2 runtime, broad actions catalog or complete mod is redistributed. Upstream's add-before-subtract equipment path is **not used**; this project generates the engine's `send_equipment` with guards and receipts.

## Hearts of Iron IV

Hearts of Iron IV is a trademark of Paradox Interactive. This is an unofficial fan project, not affiliated with or endorsed by Paradox. No game binaries, saves, vanilla scripts or third-party mod content are distributed. Engine API names and illustrative effect invocations are used only for interoperability.
