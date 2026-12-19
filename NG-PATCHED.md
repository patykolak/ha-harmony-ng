# ha-harmony-ng 0.1.18 + patykolak's patches

This branch is the integration running in my Home Assistant (2026.12.2) with my patched
Harmony-NG 4.0.0 Hub (`patykolak/harmony-ng`, branch `ng-patched`).

| Patch | Commit | Proposed upstream |
|---|---|---|
| Command states: options step "Command states for the remote's buttons", report entry `commands` (firmware capability `device_state_commands`) | `b885d43` | Harmony-NG/ha-harmony-ng#96 |
| Now playing: `title` / `artist` of a reported media player (firmware capability `device_state_media`) | `cdd50c4` | Harmony-NG/ha-harmony-ng#96 |
| Coalescing 0.25 s instead of 2 s (the Hub's 1 report per second stays) | `da956d7` | question in #96 |

The same commits rebased on upstream `main` for pull requests: `feat/state-commands-media`
(command states and now playing) and `feat/fast-reports` (the coalescing, on top of it).
