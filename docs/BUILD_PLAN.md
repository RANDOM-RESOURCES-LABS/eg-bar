# EG Bar 2 — build plan

Status: **approved 2026-12-09 (all D1-D10)**. **Built 2026-12-11** (v2.0.0): see STATUS for what was checked.

One status app for the owner's AI setup that lives in the **macOS menu bar** and the **Windows system tray** (Linux
tray as a plus). It replaces the Mac-only EG Bar (the server repo's `mac/eg-bar`: SwiftUI shell + `eg_bar.py` data script).
Everything is read automatically; the owner never types anything. Read-only towards the home server.

---

## 1. What the old EG Bar does (kept, all of it)
Read from the server repo's `mac/eg-bar` (`EGBar.swift` 334 lines, `eg_bar.py` 444 lines, `build.sh`):
- Title in the menu bar: `C 30% · NV 120` (Claude 5-hour % · NVIDIA calls today); red triangle when something needs
  the owner, clock badge when data is older than 3 min.
- **Needs you** box: each problem with a fix (Copy for a command, Open for a link), "Wake server" when it is off.
- **Home server** (one read-only ssh round trip): proxy container health + restarts, EG CTRL answering, backups + USB
  mirror, containers / disk / RAM. Slow-but-serving grace (3 checks) after a power cut.
- **This Mac**: Tailscale on/off, proxy :4000 reachable, local-model router :8080 up.
- **Claude plan**: 5-hour and weekly % from `~/.claude/usage-cache.json` (written by `~/.claude/statusline.sh`),
  stale after 6 h.
- **Models**: best model right now, per model calls / ok % / busy / speed / last used / tokens (from the proxy's
  `usage.jsonl`, the server copy fetched over ssh), NVIDIA this minute vs ~40, Groq requests/tokens left (its
  rate-limit headers), tokens today, refused requests, DeepSeek balance and exact spend today (Decimal, from the
  balance change).
- One notification per **new** problem; recent events (last 20 start/clear); refresh on wake and network change;
  25 s hard timeout; links (EG CTRL, Cockpit, DeepSeek top-up, NVIDIA); buttons OpenCode, Claude; Quit;
  `--snapshot file.png [dark]`; LaunchAgent `com.eg.egbar` (start at login, restart on crash, stay quit on Quit).

## 2. What is new
- Runs on **Windows** (tray) and **Linux** (StatusNotifier tray) from one codebase, same data, same look.
- **Proxy routes** shown separately: tunnel `127.0.0.1:14000`, LAN `192.168.1.20:4000`, Tailscale
  `100.64.0.10:4000` — each up/down with latency, and which one the tools will use. Same for the local model server
  (`:18080` tunnel, `:8080` LAN/Tailscale).
- **Active harnesses**, each with one click to open it:
  - Claude Code sessions (`~/.claude/sessions/<pid>.json`: name, folder, busy/idle, desktop app or terminal; only live
    PIDs).
  - OpenCode background service (`opencode service status` → URL) and its sessions (`opencode api GET
    /api/session/active`, recent ones from `GET /api/session`).
  - Agent Deck sessions (`agent-deck status --json`, `agent-deck list --json`; Mac only, hidden when not installed).
  - Home server reachability (from the proxy/ssh checks).
- **OpenCode usage today**: `opencode stats --days 0 --json` (sessions, prompts, tokens in/out/cache, cost, per model).
- **Settings window**: intervals, thresholds, sections on/off, start at login, home server address/MAC; stored in a
  versioned `config.toml`, written atomically.
- **Update check**: new release on GitHub → "Update available" line with one click to install.

## 3. Stack — recommendation: Python 3.13 + PySide6 (Qt 6) + PyInstaller
Researched 2026-12-09 (context7 Qt for Python + Tauri docs; PyPI for versions).

| Option | Tray on Mac / Win / Linux | Rich panel | Size / RAM | Updater, autostart | Fit |
|---|---|---|---|---|---|
| **PySide6 6.12.1** (Qt Widgets) + PyInstaller 6.22 | `QSystemTrayIcon`: all macOS, all Windows, Linux StatusNotifierItem + XEmbed; `geometry()` gives the icon's spot to place the panel | Yes (native-looking widgets, dark mode) | ~90-120 MB on disk, ~80-110 MB RAM | Own small updater (GitHub releases); autostart = LaunchAgent / HKCU Run / XDG autostart | **Owner's language; reuses the proven `eg_bar.py` logic; one codebase for data + UI.** Wheels: macOS 14+ universal2 (Intel ok), win_amd64, manylinux x86_64. |
| Tauri v2 (Rust + webview) | Yes (tray-icon feature, positioner plugin) | Yes (HTML) | ~8-15 MB, ~40-80 MB RAM | Official autostart + signed updater plugins | Smaller and has an updater, but Rust + TypeScript, and the data logic would be rewritten or shipped as a Python sidecar (two packagers). |
| Go + systray (fyne-io/energye) | Yes | **No**: text menus only | ~10 MB | DIY | SwiftBar-level look; owner wants better. |
| Python + pystray | Yes | **No**: text menus only, Mac main-thread quirks | small | DIY | Same as above. |
| Electron | Yes | Yes | 150+ MB, 150+ MB RAM | electron-updater | Too heavy for a status app. |

**Why PySide6:** owner codes in Python; the old data script is Python and battle-tested; Qt gives a real panel
(not a text menu) on all three systems; no second language or sidecar. Cost: a bigger download and our own updater
(about 150 lines, see §8). If size matters more than language, Tauri v2 is the runner-up.

## 4. Layout of the code
```
EG-BAR/
  pyproject.toml            # uv; deps: PySide6-Essentials, httpx, psutil, keyring, tomli-w; dev: pytest, pytest-qt, ruff, pyright, pyinstaller
  src/egbar/
    app.py                  # QApplication, tray icon, panel, timers, notifications
    cli.py                  # egbar --json | --text | --snapshot out.png [--dark] | --once
    config.py               # config.toml (versioned, atomic write, defaults), paths per OS
    collector.py            # runs sources in a thread pool, per-source interval + hard timeout, keeps last good
    model.py                # Status / Section / Line / Problem / Event dataclasses (same contract as old JSON)
    rules.py                # problems, levels, "best model now", title text (ported from eg_bar.py)
    events.py               # last 20 start/clear events, state file
    secrets.py              # read keys from where they live; never logged, never in argv
    platform/               # mac.py, windows.py, linux.py: open app/url/terminal, autostart, wake/network signals, Tailscale state
    sources/
      proxy_routes.py  local_models.py  forge_ssh.py  usage_log.py  claude_plan.py
      claude_sessions.py  opencode.py  agent_deck.py  deepseek.py  tailscale.py  update_check.py
    ui/ panel.py  rows.py  settings.py  theme.py  icons/
    wol.py                  # Wake-on-LAN magic packet (stdlib), replaces calling the server repo's wake script
  tests/                    # see §10
  packaging/ egbar.spec  macos/Info.plist  macos/com.eg.egbar.plist  windows/installer.iss  linux/egbar.desktop
  .github/workflows/ ci.yml  release.yml
```
Every source returns `SourceResult(state, lines, problems, data, checked_at, error)`; one failing source is shown
as "unknown" with its reason and never breaks the others (as the old script did).

## 5. Data sources, intervals, states
| Item | How it is read | Every | Timeout | States shown |
|---|---|---|---|---|
| Proxy routes | `GET /health/liveliness` on tunnel, LAN, Tailscale **in parallel**; latency each | 30 s | 3 s each | each route up/down; "using: tunnel"; all down = **proxy down** |
| Local model server | `GET /login` (as before) on `127.0.0.1:18080`, LAN `:8080`, Tailscale `:8080` | 60 s | 3 s | up / not answering |
| Home server health | the old read-only ssh probe (`ssh -o BatchMode=yes <server>`): proxy container, restarts, EG CTRL, backups, mirror, disk, RAM, containers + last 3000 lines of `/data/usage.jsonl` | 60 s | 20 s | up / slow but serving (3-check grace) / **home server off** |
| Requests today per model | local `~/.litellm/usage.jsonl` + server copy (from the probe) | with probe | — | per-model rows as before; "no calls yet today" |
| Claude plan | `~/.claude/usage-cache.json` (written by the status line) | 60 s | — | 5 h / weekly %; stale after 6 h; "no data yet" |
| Claude Code sessions | `~/.claude/sessions/*.json` (pid alive via psutil; `kind`, `entrypoint`, `status`, `name`, `cwd`) | 10 s | — | busy / idle / none |
| OpenCode service + sessions | `opencode service status`; `opencode api GET /api/session/active`; recent from `GET /api/session` | 15 s | 8 s | service running / not running / **not installed** |
| OpenCode usage | `opencode stats --days 0 --json` | 5 min | 20 s | tokens, cost, per model |
| Agent Deck | `agent-deck status --json`, `list --json` | 15 s | 8 s | running / waiting / idle / error counts; hidden if not installed |
| DeepSeek | `GET https://api.deepseek.com/user/balance` with key from file; spend today = first balance after midnight − now (Decimal; a top-up restarts the count) | 15 min | 6 s | balance; **key missing**; can't reach; low under $0.50 |
| Tailscale on this computer | Mac: 100.64/10 address on an interface; Windows/Linux: `tailscale status --json` if installed | 30 s | 5 s | on / off / not installed |
| Update check | GitHub releases API for `RANDOM-RESOURCES-LABS/eg-bar` | 6 h | 10 s | up to date / update available / can't check |

Plus: refresh 5 s after a wake (detected the same way on every OS: the wall clock jumped more than 2× the tick)
and on network change
(`QNetworkInformation.reachabilityChanged`). A refresh never overlaps itself; a hung command is killed at its timeout.

**Keys (never printed, never in argv, never logged):**
| Key | Mac | Windows / Linux |
|---|---|---|
| Proxy master key (only if a source needs it; today none does) | `~/.litellm/forge.key` | `%USERPROFILE%\.litellm\forge.key` |
| DeepSeek | `~/.config/opencode/deepseek.key` | `%USERPROFILE%\.config\opencode\deepseek.key` |
| GitHub (update check on a private repo) | Keychain `github-pat`, else `gh auth token` | Credential Manager via `keyring`, else `gh auth token` |
Missing key → that line says "key missing" with where to put it (clipboard method, `SECRETS_RULES.md`).

## 6. States the whole app handles
- **Home server off / unreachable**: one problem "The home server is off or unreachable", fix "Wake server" (+ "turn
  Tailscale on" when away and Tailscale is off). Usage rows fall back to the local log and say so.
- **Proxy down but server up**: "Proxy is up on the server but this computer can't reach port 4000".
- **Proxy container unhealthy / restarted / EG CTRL down / backup failed / disk ≥ 85 % / RAM < 1 GB**: as before,
  each with a copyable fix command.
- **Key missing**, **tool not installed** (OpenCode, Agent Deck, Tailscale, ssh): a quiet line, never an alert.
- **Stale**: whole panel greys and the icon shows the clock badge when the last good check is > 3 min old.
- **No tray available** (some Linux desktops): message box once, then runs `egbar --text` style in a small window.
- **Offline entirely**: everything "unknown", no alert storm (alerts only for new problems, as before).

## 7. Screens
- **Tray**: Mac shows icon + short text (`C 30% · NV 120`), template icon so it follows light/dark. Qt's tray icon
  can't show text on macOS (tested: squashed to ~38 px), so on Mac the app owns a pyobjc `NSStatusItem`
  (variable length, SF Symbol + title; click opens the Qt panel under it) and notifications go through
  `UNUserNotificationCenter`. Windows/Linux
  tray can't show text: coloured icon (normal / amber / red / stale) and the same text as the tooltip.
- **Logo** (owner, 2026-12-11): "EG/" in square-cut terminal letters, dark on a green box, drawn in code
  (`ui/logo.py`). App icon on all three OSes (files from `scripts/make_icons.py` in `packaging/`), window icon, the
  Windows/Linux tray (box takes the state colour). Not in the Mac menu bar: it keeps the sparkles star (owner).
- **Panel** (click the icon; frameless popup placed at `QSystemTrayIcon.geometry()`, 380 px wide, closes when focus
  leaves): header with Refresh; **Needs you**; **Heads up** (low balances, see below); **Proxies** (routes, local models, best model now); **Usage** (Claude
  plan, proxy per model, NVIDIA/Groq headroom, OpenCode today, DeepSeek); **Harnesses** (Claude Code, OpenCode, Agent
  Deck, home server — each row clickable); **Home server** health; **Quick actions**; recent events (folded); footer
  "Updated 17:52 · read-only" + Settings + Quit. Rows: one line each, click to unfold details (as the old `LineRow`).
- **Right-click menu** (all OSes): Refresh, Open panel, Wake server, Settings, Quit.
- **Low balances are not problems** (owner, 2026-12-11): DeepSeek under the low line never turns the menu bar red or
  the level to bad. It shows as a slim **Heads up** strip at the top of the panel (coins, "DeepSeek balance low: $x",
  Top up, ×) with one OS notification when it starts. × hides it until the balance is back above the line, then it
  re-arms; "empty" ($0.00) is its own alert, so dismissing "low" still shows "empty". Dismissals live in
  `state.json` (`dismissed`). Lines running low (DeepSeek, Groq/Cerebras under 100 requests, Cohere at 75% of the
  month) get a small stack of four coins at the right of the row; the header pill says Watch.
- **What shows** (owner, 2026-12-11; `items.py`): one switch per item (AI proxy, local models, Claude plan, free
  models, NVIDIA, Groq, Cerebras, Gemini, Cohere, Cloudflare, DeepSeek, Claude Code, OpenCode, Agent Deck, home server,
  Tailscale, recent events, and each harness CLI). An item is *found* once seen on this computer (installed tool,
  key file, data from it, or a source answering with an error: something there but failing); found stays found
  (`state.json` `found`). Shown = the owner's choice (`config.toml` `[show]`), else found and not put off; items
  never found stay out of sight. Lines and problems carry their item, so a hidden item's problems neither show, nor
  turn the bar red, nor make events; a section with nothing left disappears; the title drops C/NV when hidden.
  - **First start** (`setup_done` false): a setup window lists what was found (ticked) and what was not (greyed,
    "asks when it appears"); Save writes the choices; closing without Save asks again next start.
  - **Found card** after setup: "X found. Show it?" with Show / Not now (hidden, asks again in a week, `state.json`
    `later`) / Don't show again (off; Settings can turn it on), two at a time, the rest "Also found: … Choose in
    Settings"; one system notification per new find.
  - **Harness CLIs** (`sources/clis.py`): known programs (Codex CLI, Gemini CLI, Aider, Goose, Cursor Agent, Qwen
    Code, Crush, Amp, Copilot CLI, Kimi CLI) plus **your own** (Settings > Your harnesses: name + program, e.g.
    Random / `random`): installed on the PATH, and how many run (a Node/Python/Bun/Deno process counts by its
    script name).
- **Detachable panel**: drag the panel's header and let go: it stays open as a small always-on-top window where it
  was dropped (does not close when you click elsewhere or open something). A click on the menu bar icon brings it
  back under the bar as the popup; Esc closes it.
- **Nothing personal built in** (owner, 2026-12-11): every home server setting (ssh name, addresses, MAC, tunnels,
  links) is empty by default; the owner's values live only in their own `config.toml`. Until set, the proxy routes,
  local models, home server health and wake stay out of sight (not found), home server links are left out of Links, the
  title has no NV count, and Settings accepts the fields empty (filled ones must be usable).
- **Server named and checked from Settings** (owner, 2026-12-11): the screens call it by `forge.name` (default
  "Home server"); the health probe gets the owner's container/service names and health address as shell variables
  (`forge_ssh.probe_script`: each value must match a plain name/path/address pattern, `config.CHECK_FIELDS`, and is
  `shlex.quote`d; anything else counts as not set). Empty checks are skipped and their lines and problems do not show.
  Links are "Control panel" and "Admin page". Nothing about the owner's server is in the code.
- **Panel stays still under the mouse**: no redraw when nothing on screen changed; a background update waits until
  the mouse leaves (at most a minute); Refresh, choices and Dismiss redraw at once.
- **Settings**: start at login, what shows (per item, "not found yet" marked), your harnesses, intervals,
  thresholds (DeepSeek low, NVIDIA/min, plan %), home server host/IP/MAC, ssh host alias. Plain words, standard labels.
  `config.toml` version 2: a v1 section that was off turns its items off.
- **One click to open**: Claude desktop session → Claude app; Claude terminal session inside Agent Deck →
  `agent-deck switch <id>`; other terminal session → terminal at its folder; OpenCode → OpenCode app (Mac
  `OpenCode EG.app`, Windows the installed OpenCode) or, for a session, a terminal running `opencode -s <id>` in its
  folder; Agent Deck → its app / `agent-deck switch`; EG CTRL, Cockpit, DeepSeek top-up, NVIDIA as links.

## 8. Install, start at login, update
| | Mac (Intel x86_64; universal build is free) | Windows 10/11 x64 | Linux x86_64 (plus) |
|---|---|---|---|
| Build | PyInstaller onedir → `EG Bar.app` (`LSUIElement`, `NSLocalNetworkUsageDescription` so the LAN probe is allowed), zip | PyInstaller onedir → Inno Setup per-user installer (no admin) | PyInstaller onedir → tar.gz (+ `.desktop`) |
| Start at login | LaunchAgent `com.eg.egbar` (same label as today, so it **replaces** the old one; KeepAlive on crash, stays quit after Quit) | `HKCU\...\Run` value | `~/.config/autostart/egbar.desktop` |
| Signing | ad-hoc (`codesign -s -`), as today | unsigned (SmartScreen asks once) | — |
| Install | `scripts/install.sh`: `gh release download` latest, replace `~/Applications/EG Bar.app` (old copy only until the new one is in place; `--local` moves the build out of `dist/`), load agent | `scripts/install.ps1` same with `gh` | `scripts/install.sh` |
| Update | in-app: release newer → download asset + `SHA256SUMS`, verify, swap, restart; the old copy is removed when the new one starts (one EG Bar on the computer, owner 2026-12-11); token from Keychain/Credential Manager/`gh` | same | same |

## 9. CI (GitHub Actions, GitHub-hosted runners)
- `ci.yml` on push/PR: `ruff format --check`, `ruff check`, `pyright`, `pytest` (Qt offscreen) on `ubuntu-latest`,
  `windows-latest`, `macos-15-intel`.
- `release.yml` on tag `v*`: PyInstaller builds on `macos-15-intel` (x86_64), `windows-latest`, `ubuntu-latest`;
  smoke run `egbar --once --json` from the built bundle on each runner; Windows installer via Inno Setup;
  `SHA256SUMS`; GitHub release with the three assets.
- No secrets needed in CI (unsigned builds). No home server runner (it may be offline).

## 10. Tests (pytest + pytest-qt)
- Each source against fixtures: a local fake HTTP server for proxy routes (up, down, slow, 500, mixed routes), sample
  `usage.jsonl` (today/yesterday rows, 429s, cache hits, refused, Groq headers), sample `~/.claude/sessions` (dead PID,
  busy, idle), recorded `opencode` / `agent-deck` JSON, not-installed tools, timeouts (hung command killed).
- Rules: every problem and level from §6; slow-but-serving grace; event start/clear; notification only on new problems.
- DeepSeek money (MONEY_RULES, display-only but still exact): Decimal only, top-up mid-day, zero, malformed amount,
  wrong currency, missing USD, absurdly large values; no float anywhere (test asserts types).
- Secrets: run every source with a dummy key and assert the key never appears in logs, JSON output, argv of child
  processes or exceptions.
- Collector: one source hangs → others still report; no overlapping refreshes; last good kept, stale after 3 min.
- UI: panel builds offscreen with live-shaped data; `--snapshot` renders light and dark; tray menu actions wired.
- Config: defaults, upgrade from an older version, atomic write, corrupt file → defaults + warning.
- Real Mac check: run the built app in this Mac's menu bar, compare every line with the old EG Bar and with the
  sources read by hand; screenshots light/dark.

## 11. Done when
1. The owner approved this plan (§12 decisions).
2. On this Mac the built `EG Bar.app` runs from the LaunchAgent in the real menu bar and shows live proxy routes,
   usage (Claude plan, proxy per model, OpenCode, DeepSeek) and harnesses (Claude Code, OpenCode, Agent Deck,
   home server), with one click opening each; the old EG Bar is retired (decision D4).
3. CI is green on all three OSes and the release workflow produces Mac, Windows and Linux assets.
4. All gates pass: ruff format/check, pyright, pytest.
5. `docs/STATUS.md` handoff written; the server repo's `docs/STATUS.md` and GENERAL `CLAUDE.md` map point to the new app.

## 12. Owner decisions (with my recommendation)
| # | Decision | Recommendation |
|---|---|---|
| D1 | Stack | **Python + PySide6 + PyInstaller** (§3). Runner-up: Tauri v2 if a ~10 MB app matters more than staying in Python. |
| D2 | Repo name / visibility | **`RANDOM-RESOURCES-LABS/eg-bar`, private**, next to `eg-opencode` (owner, 2026-12-10; was `made-eg/eg-bar`). |
| D3 | Distribution | **GitHub releases** + install scripts using `gh`, in-app updater with the token from Keychain / Credential Manager / `gh`. (A private repo needs a token to download; making the repo public would avoid that — no secrets are in it.) |
| D4 | Replace the Mac EG Bar? | **Yes**: same LaunchAgent label; no old copy kept (owner 2026-12-11: one EG Bar on the computer; go back with `install.sh vX.Y.Z`); the server repo's `mac/eg-bar` gets a README line pointing here (code left in place, nothing deleted). |
| D5 | Per-model requests on the server | **Keep the read-only ssh probe** (works today, no server change). Windows then needs the server's ssh key/config too; without it Windows shows route health only. Later option: a tiny read-only `/usage/today` endpoint on home server (server change, your call). |
| D6 | Claude plan % on Windows | It comes from the Claude Code status line. **Add the same status-line writer to Windows' `~/.claude/settings.json`** (I give you one command); until then the line says "no data on this PC". |
| D7 | Code signing | **Unsigned / ad-hoc** (personal use). Apple Developer ($99/yr) and a Windows certificate only if you want to hand it to others. |
| D8 | Linux | **Build it in CI, mark "not tried on a real desktop"** until you have one to test on. |
| D9 | Home server ssh from the app | The app makes the same read-only ssh check every minute as the current EG Bar does. The owner's server rules ask before connecting: **approve this standing read-only check for the app** (no changes on home server, ever). |
| D10 | Panel look | **Keep the old panel's layout** (owner already uses it) with the new Proxies/Harnesses sections; system font, system light/dark. |

## What was built (2026-12-11)
As §4, with these differences: sources return raw data and `rules.py` builds every line (so one rule can use several
sources, e.g. the home server grace uses the proxy routes); `money.py`, `procs.py` (tool lookup + hard timeout that kills
the whole process tree), `platform/cocoa.py` (pyobjc loaded by name so pyright checks the rest), `updater.py`; the
old script's newer providers (Cerebras, Gemini, Cohere month, Cloudflare) are kept. Packaging: `packaging/egbar.spec`,
`packaging/entry.py`, `packaging/windows/installer.iss`, `packaging/linux/egbar.desktop`, `scripts/install.sh`
(Mac/Linux, `--local` for a dist/ build), `scripts/install.ps1`. CI: `.github/workflows/ci.yml` (3 OSes),
`release.yml` (tag `v*`, tag must equal `egbar.__version__`).

## Config v3 (2026-12-17)
Nothing about one setup is built in: providers come from the proxy's usage log (`usage.py`, names/limits from
Settings `[[providers]]`), balances from keys found in the usual places or `[[balances]]` (`sources/balances.py`:
DeepSeek, Moonshot global/China, OpenRouter), model servers from the usual local ports or `[[servers]]`
(`sources/model_servers.py`), harness CLIs/apps from one table (`harnesses.py`). Items `provider:<id>`,
`balance:<kind>`, `server:<kind>@<addr>`. Older configs migrate in `config.migrate`.

## Not done (named)
- Install on this Mac and retire the old Swift EG Bar (owner's look first; `scripts/install.sh`), then the README
  pointer in the server repo's `mac/eg-bar` and the GENERAL map (§11 items 2 and 5).
- Windows: never run on the real PC; Claude/OpenCode app paths are the usual install folders, unverified.
- Linux: built and smoke-run in CI only (D8).
- Claude plan % on Windows needs the status-line writer there (D6).
