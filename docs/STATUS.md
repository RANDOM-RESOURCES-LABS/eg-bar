# EG Bar 2 status

## HANDOFF 2026-12-17 (latest): repo public, CI green, 2.1.0 released
- **Public for good** (owner: fine as long as nothing personal is in it). Code, scripts and packaging hold no
  personal values (checked with git grep); the docs name the owner's other projects as context; the server's own name was taken out of the docs too (now "home server").
  GitHub About rewritten (no personal setup; providers, balances, local model servers) + topics `llm`, `local-llm`.
- **CI fix:** `test_opencode_service_not_running` failed on Windows only: `shutil.which` returns `opencode.CMD`
  (PATHEXT spelling); the test now compares without case. `v2.1.0` moved to that commit and released again.
- The block below says the repo went private again and files were downloaded: superseded, neither was needed.

## HANDOFF 2026-12-17 (later; superseded): history cleaned; 2.1.0 released while the repo was briefly public
- **History rewritten** (`git filter-repo --replace-text`, all commits and messages): the owner's real home network
  address, Tailscale address, tailnet name and server MAC were replaced by example values (`192.168.1.20`,
  `100.64.0.10`, `tailnet-name`, `02:11:22:33:44:55`). All tags were moved to the new commits and force-pushed by the
  owner. Backup of the old history: `../eg-bar-backup-2026-12-17.bundle` (outside the repo). All 30 old Actions runs
  were deleted (they named the old commit ids).
- **Release:** the repo was made public so GitHub-hosted runners would start despite the Actions billing problem,
  `v2.1.0` was pushed again (now `4367d18`) and built; the files were downloaded to `../eg-bar-2.1.0-release/`; the
  repo was then made private again. Billing is still not fixed: CI on a private repo will not start until it is.
- **Next:** Windows `scripts\install.ps1`; the panel and Settings on screen.

## HANDOFF 2026-12-17 (v2.1.0; superseded by the block above): tagged, not published (GitHub Actions billing)
- **State:** v2.1.0 committed, pushed and tagged (`5ce6650`). The release and CI runs did not start: GitHub says
  "recent account payments have failed or your spending limit needs to be increased" (owner: Billing & plans).
  No GitHub release exists for 2.1.0. Installed on this Mac with `install.sh --local` (2.1.0, LaunchAgent running).
- **Checked:** pytest 167 passed locally; the PyInstaller build's `--text` run with the owner's real (migrated)
  config: proxy and local models up, Cohere month count, DeepSeek $0.00 shown as empty, harness CLIs found.
- **Next:** once billing is fixed, re-run the release: `gh run rerun 49933094581` (or delete and push the tag
  again); then Windows `scripts\install.ps1`. Still not looked at: panel and Settings on screen.

## HANDOFF 2026-12-17 (config v3; superseded: released as 2.1.0 above): nothing built in for providers, balances, servers
- **State:** uncommitted on `main` (version still 2.0.7). Not built, not installed, not run against real providers.
- **Built:** config v3 (`[[providers]]`, `[[balances]]`, `[[servers]]`, `model_names`, `title`); v1/v2 configs
  migrate (NVIDIA/Cohere/Cloudflare limits and the DeepSeek low level carried over only where switched on).
  `usage.py` (per model / per provider from the usage log, LiteLLM provider names), `sources/balances.py`
  (DeepSeek USD/CNY, Moonshot global/China incl. debt, OpenRouter; Decimal, currency kept; replaces
  `sources/deepseek.py`), `sources/model_servers.py` (LiteLLM, Ollama, LM Studio, llama.cpp, vLLM, OpenAI-style;
  usual local ports + named addresses, GET only), `harnesses.py` (one table of known CLIs/apps), Settings grids
  (`ui/grid.py`), menu bar title `AI <n>` + chosen providers/balances.
- **Fixed while finishing:** a failing balances / model servers check now says why for any found before (was
  silent unless named in Settings); `MOONSHOT_API_KEY` is read for the global platform only (was sent to both);
  a desktop app's own process is "app open", not also "1 running"; v1 "usage off" also turns off the v2 usage items.
- **Checked:** ruff format/check, pyright 0, pytest 167 passed (new: `test_model_servers.py`, `test_harnesses.py`,
  v2->v3 migration, balance kinds/currencies/debt, Settings grids collect and validate).
- **Not looked at:** the panel and Settings on screen, real provider APIs, Windows/Linux.
- **Next:** look at Settings and the panel with `uv run egbar`, then release 2.1.0 (bump, tag).

## HANDOFF 2026-12-11 (v2.0.7): server named and checked from Settings; panel still under the mouse; README
- **State:** v2.0.7 committed, pushed and tagged; installed on this Mac with `install.sh --local`, the only copy.
  v2.0.6 was tagged but not published (its smoke run expected sections on a clean machine; now it checks a status
  was built). The owner's local `config.toml` got `forge.name` (their server's name) and their seven check names (backups
  `config.toml.bak-*` beside it), so their screen is unchanged.
- **Built:** `forge.name` (default "Home server") used on every screen; health check names are settings, quoted and
  pattern-checked before the ssh command, empty = not checked; no home server / EG CTRL / service names left in
  `src`, `packaging`, `scripts` or workflows (checked with git grep). Panel: no redraw without a change, background
  updates wait for the mouse to leave (the reported "disappearing while hovering": every 5 s tick rebuilt the whole
  panel under the cursor). README (install, first start, what is read, home server setup, own harness, settings and
  files, CLI, build/release), CHANGELOG, panel screenshots from test data (`docs/images/`), GitHub description.
- **Checked:** gates clean; pytest 134 passed (new: server name, probe quoting and refusing unsafe values, empty
  checks, Settings refusing unsafe names, hover wait / no-change skip / forced redraw). Generated probe passes
  `bash -n` and `sh -n`; the empty probe gives valid JSON. Not run against the real server (it was off).

## HANDOFF 2026-12-11 (v2.0.6): nothing personal built in; one EG Bar on the computer
- **State:** v2.0.6 committed, pushed and tagged; installed on this Mac with `install.sh --local` (the build moved
  out of `dist/`), the only copy, running from LaunchAgent `com.eg.egbar`.
- **Built:** home server defaults are empty (were the owner's ssh name, LAN/Tailscale addresses, tailnet name, MAC):
  sources skip routes and the ssh check that are not set up, rules hide home server parts and their problems, links
  only when set, wake asks for the MAC, Settings accepts empty fields with neutral examples as placeholders. The
  owner's own values were already in `~/Library/Application Support/EG Bar/config.toml` (checked: all 9 set), so
  nothing changes on this Mac. One copy only: `install.sh` keeps the old app just until the new one is in place
  (rolls back if the move fails), `--local` moves the build out of `dist/`, the in-app updater's leftover
  `.previous` is removed when the new copy starts (`updater.remove_previous`).
- **Cleaned on this Mac:** `~/Applications/EG Bar.app.previous` (2.0.4) and the repo's `dist/` and `build/` moved to
  the Trash. Search by bundle id now finds only `~/Applications/EG Bar.app`; no other EG Bar launch agent or app
  (the old Swift EG Bar exists only as source in the server repo's `mac/eg-bar`).
- **Checked:** gates clean; pytest 129 passed (new: shipped defaults empty, no home server parts/problems/links/NV
  without it, sources skip what is not set up, Settings accepts empty, leftover copy removed at start). Live run with
  an empty config: no home server lines, bar not red, title without NV.

## HANDOFF 2026-12-11 (v2.0.5): what shows per item, setup, Found card, own harnesses, detachable panel; star back
- **State:** v2.0.5 committed, pushed and tagged; installed on this Mac with `install.sh --local` (same code).
  v2.0.4 was tagged but never published: its Windows job failed one test (the fake `random` tool had no `.cmd` on
  Windows; test-only, the app was fine). The tag `v2.0.4` stays, with no release.
- **Built:** menu bar back to the SF Symbol sparkles when all is well (logo stays as app icon and Windows/Linux tray).
  Per-item show/hide (`items.py`, config v2 `[show]`, `setup_done`, `[[harnesses]]`), first-start setup window
  (`ui/setup.py`), Found card with Show / Not now (a week) / Don't show again + one notification per find,
  `sources/clis.py` (known harness CLIs + your own by program name, e.g. `random`), Settings "What shows" and
  "Your harnesses", panel detaches by dragging its header (icon click snaps it back). BUILD_PLAN §7.
- **Checked:** gates clean (ruff format/check, pyright 0); pytest 123 passed (23 new in `tests/test_items.py`:
  found/shown/asking, a week of Not now, found remembered, failing source counts as found, hidden item hides its
  problem and event, title, missing key not found, program-name matching, own harness, card buttons, two at a time,
  setup, Settings keeps untouched finds undecided, own harness rows and checks, header drag detaches, plain click
  does not). Looked at: panel with the Found card, setup window, Settings. Live `egbar --text` on this Mac: Aider
  found (installed), Agent Deck no longer installed so not shown, home server off right now (so local models and the
  free-model providers are not found yet: they will be asked about when they answer).
- **Not looked at:** the real drag on the Mac menu bar (tested offscreen only), Windows/Linux.

## HANDOFF 2026-12-11 (v2.0.3: low balance = Heads up, not red; EG/ logo): released and installed (superseded: see above)
- **State:** v2.0.3 committed, pushed and tagged (`74d57d2`); release run green (Mac zip, Windows installer, Linux tar.gz, SHA256SUMS). Installed on this Mac with
  `install.sh --local` (same code): `~/Applications/EG Bar.app` 2.0.3, LaunchAgent `com.eg.egbar` running.
  The 2.0.2 copy is kept as `EG Bar.app.previous`.
- **Logo:** "EG/" in square-cut terminal letters, dark on a green box, drawn in code (`src/egbar/ui/logo.py`, no
  fonts, same shapes on every OS). Used as: app icon (`packaging/macos/egbar.icns`, `windows/egbar.ico`,
  `linux/egbar.png`, written by `scripts/make_icons.py`, committed), window icon, Windows/Linux tray (box in the
  state colour: green / amber / red / grey when stale). The macOS menu bar keeps the sparkles star when all is well
  (owner: no logo there). Spec sets the icon on Mac and
  Windows; installer.iss has SetupIconFile + UninstallDisplayIcon; Linux build carries the PNG, `install.sh` puts it
  in `~/.local/share/icons/hicolor/256x256/apps/`, desktop entry `Icon=egbar`.
- **Logo checked:** 7 tests (`tests/test_logo.py`: sizes, colours per state, .ico/.icns entries readable, committed
  files valid); `iconutil` reads the .icns; PyInstaller build has `egbar.icns` and runs `--snapshot`. Not seen: the
  real menu bar (no screen capture here), Windows/Linux trays.
- **Built:** DeepSeek low/empty is a `Notice`, not a `Problem`: the menu bar and level stay as they are. Panel shows a
  slim Heads up strip (coins, text, Top up, ×); × hides it until the balance clears (state key `dismissed`), "empty"
  has its own key. One OS notification per new notice. Coins marker on low lines (DeepSeek, Groq/Cerebras <100 left,
  Cohere >=75%); DeepSeek low row is amber, not red. CLI `--text` prints notices as `~` lines. BUILD_PLAN §7.
- **Checked:** gates clean (ruff format/check, pyright 0 errors); pytest 99 passed (with the logo tests) (8 new: notice not problem, empty key,
  dismiss until clear, dismiss low still shows empty, dismissal survives restart, unknown balance quiet, coins on
  low lines, panel strip + × signal, CLI `~`). Snapshots light and dark looked at (strip 30 px, coins at row end).
- **Seen on this Mac:** Agent Deck still shows because it is still installed (Homebrew 1.16.41 at
  `/usr/local/bin/agent-deck`, data in `~/.local/share/agent-deck`, 10 old sessions all "error" from 30 Nov-1 Dec).
  EG Bar reads it correctly; removing it is the owner's call. `~/Applications/EG Bar.app.previous` (2.0.1) is still
  there: macOS refused moving it to the Trash from here (privacy permission).
- **Next:** owner looks at the green EG/ box in the menu bar and the Heads up strip; Windows: `scripts\install.ps1`
  for 2.0.3. `install.sh` keeps a `.previous` copy on every install: if only one copy should remain, change that in `scripts/install.sh`.

## HANDOFF 2026-12-11 (v2.0.2): folded sub-lines, menu bar text colour
- Sub-lines (proxy routes, Claude Code / OpenCode / Agent Deck sessions) are folded under their line with a count
  badge; a click shows them. The OpenCode entries the owner asked about ("Single word OK", "OK single word") are
  OpenCode session titles from today's test runs.
- Menu bar title was black on the dark bar: an attributed title without a colour is always black. Now a plain title
  (follows the bar) unless red for a problem. Checked in-process: normal = controlTextColor, problem = systemRed.
- 84 tests pass; v2.0.2 built, installed on this Mac (`install.sh --local`), pushed and tagged.

## HANDOFF 2026-12-11 (UI pass): v2.0.1
- Panel redesigned after looking at it light and dark: header with the menu bar figures and a status pill
  (needs you / watch / all good / older data), Needs-you card (bold problem, advice as text, commands in a Copy box,
  Wake server button), each section a rounded card under a small caps title, sub-lines (routes, sessions) indented,
  Claude plan on one line with a meter (NVIDIA per minute too), idle counters (Groq 0, Proxy 0 tokens, OpenCode 0)
  left out, home server reason no longer repeated, quiet "›" open buttons, chevrons only on hover.
- 83 tests pass, gates clean. v2.0.1 built and installed on this Mac (`install.sh --local`).
- **Mistake:** the 2.0.1 install moved the 2.0.0 copy into `EG Bar.app.previous`, which deleted the Swift EG Bar that
  was kept there. Its source is untouched in the server repo's `mac/eg-bar` (rebuild with its `build.sh` to go back).
  `install.sh` now keeps a Swift copy once as `EG Bar 1.app` and only rotates EG Bar 2 copies.

## HANDOFF 2026-12-11 (later): v2.0.0 released
- Release https://github.com/RANDOM-RESOURCES-LABS/eg-bar/releases/tag/v2.0.0 : Mac zip 38 MB, Windows installer
  34 MB, Linux tar.gz 80 MB, SHA256SUMS. CI green on all three OSes; each build passed its smoke run (`--once`, `--snapshot`).
- Fixed on the way: unused import (CI lint); Windows refused-connect test (Windows times out instead of refusing);
  the windowed Windows build crashed on `--once` (no stdout) and its error dialog hung CI for hours -> `--out FILE`,
  no stdout needed, error dialogs off, `os._exit` after the answer, smoke runs capped at 3 min, job 30 min.
- **Installed on this Mac** (owner ran `scripts/install.sh --local`, same code as the release): `~/Applications/EG Bar.app`
  v2.0.0 runs from LaunchAgent `com.eg.egbar` (state running); the old Swift app is kept as `EG Bar.app.previous`.
  Open problems it shows right now are real: DeepSeek balance $0.00; home server ssh often slow to answer.
- Next: owner compares it in the menu bar; `scripts\install.ps1` on Windows; README pointer in the server repo's `mac/eg-bar`
  and the GENERAL map (other repos, not done here). Undo: move `EG Bar.app.previous` back and run the old `build.sh`.

## HANDOFF 2026-12-11: built, tested, packaged; pushed and v2.0.0 tagged (superseded: release done, see above)
- **State:** all code committed on `main` and pushed to `RANDOM-RESOURCES-LABS/eg-bar`; tag `v2.0.0` pushed, which runs
  `release.yml` (Mac zip, Windows installer, Linux tar.gz, SHA256SUMS). Nothing installed on this Mac yet: the old Swift
  EG Bar (the server repo's `mac/eg-bar`, LaunchAgent `com.eg.egbar`) is still the one running. Nothing put on the server.
- **Built** (plan §4-§10): 12 sources (`src/egbar/sources/`), rules ported from `eg_bar.py` (same wording/thresholds)
  plus Proxies and Harnesses, collector (thread pool, per-source interval and hard timeout, no overlapping refresh,
  hung source shown as unknown), Decimal money (`money.py`), keys read in-process only (`secrets.py`), Mac
  `NSStatusItem` tray (SF Symbol + title, red when something needs you, clock when stale) and Qt tray on
  Windows/Linux, panel in the old layout, settings window (`config.toml`, atomic, versioned), Wake-on-LAN, in-app
  updater (download + SHA256 check + swap), CLI `--text/--json/--once/--snapshot [--dark]`.
- **Checked:** gates pass (ruff format/check, pyright 0 errors, pytest 78 passed, Qt offscreen). Live on this Mac:
  `egbar --text` shows every section with real data; snapshot light/dark looked at; the menu bar item measured
  141 px wide with title; PyInstaller build `dist/EG Bar.app` (88 MB) runs `--once` and `--snapshot`.
- **Seen live:** home server ssh often answers slowly ("timed out during banner exchange", 3-15 s): ConnectTimeout
  raised 5 → 10 s; the 3-check grace still applies. DeepSeek balance is $0.00 (shows as a problem, correctly).
- **Not looked at:** the menu bar by eye (no screen capture permission here: the owner should glance at it), a real
  Windows PC (paths assumed), any Linux desktop (D8).
- **Next:** 1) check the release run is green (`gh run list --repo RANDOM-RESOURCES-LABS/eg-bar`); 2) on this Mac run
  `scripts/install.sh` (replaces the old app, keeps `EG Bar.app.previous`, same LaunchAgent label) and compare with
  the old bar; 3) on Windows run `scripts\install.ps1`; 4) then add a README line in the server repo's `mac/eg-bar` pointing
  here and update the GENERAL map (D4, plan §11.5).

## HANDOFF 2026-12-10: GitHub repo created (superseded)
- Private repo `RANDOM-RESOURCES-LABS/eg-bar` (next to `eg-opencode`; created as `made-eg/eg-bar`, then transferred); `main` pushed (first commit `e5f8d2a`: docs, `pyproject.toml`, `uv.lock`,
  `.gitignore`). Empty folders are not in git until they hold files. Still no source code: next is the build per plan
  §4-§10 (see the block below).

## HANDOFF 2026-12-09 (later): plan APPROVED (all D1-D10), build started, stopped by the owner
- Owner approved every recommendation in `docs/BUILD_PLAN.md` §12 (PySide6, private `made-eg/eg-bar`, GitHub
  releases, replace Mac EG Bar, keep read-only ssh check, unsigned, Linux built-but-untried, old panel layout).
- State: local git repo (`main`, no commits), `pyproject.toml` (Python 3.13, PySide6-Essentials 6.12.1, httpx, psutil,
  keyring, tomli-w, pyobjc-Cocoa/UserNotifications 13.1 on Mac; dev: pytest 9.2, pytest-qt, ruff 0.17.6, pyright
  1.1.414, pyinstaller 6.22.3), `.gitignore`, `uv sync` done (`.venv`). Empty folders `src/egbar/{sources,ui,platform}`,
  `tests/fixtures`, `packaging/{macos,windows,linux}`, `scripts`, `.github/workflows`. No source code yet. GitHub repo
  not created. Old EG Bar still running.
- Finding (tested): Qt's `QSystemTrayIcon` on macOS squashes a wide icon to ~38 px, so it **cannot show the title
  text**. A pyobjc `NSStatusItem` (variable length, SF Symbol `sparkles` template image + title) works inside Qt's
  event loop (tested: 137 px wide, button frame readable for placing the panel). Plan §7 updated.
- Next: build per plan §4-§10, starting with sources/rules/collector, then the tray backends (Mac NSStatusItem,
  Windows/Linux QSystemTrayIcon), panel, tests, packaging, CI; then create the repo and push.

## HANDOFF 2026-12-09: plan written, waiting for the owner's approval
- State: folder created, docs only (`CLAUDE.md`, `docs/BUILD_PLAN.md`, this file). No code, no git repo yet, no
  GitHub repo yet. Old EG Bar still running from the server repo's `mac/eg-bar` (LaunchAgent `com.eg.egbar`).
- Done: read the old EG Bar (Swift shell + `eg_bar.py` + `build.sh`), GENERAL map/status, global rules, design tools
  list; probed every data source on this Mac:
  - Proxy: tunnel 127.0.0.1:14000 and LAN refused, Tailscale off on this Mac today → home server unreachable from here
    right now (the app must and will show that state).
  - `~/.claude/sessions/<pid>.json` has name, cwd, busy/idle, desktop vs terminal per live Claude Code session.
  - `~/.claude/usage-cache.json` (status line) has 5 h / 7 d %.
  - OpenCode v2.4.5: service at `opencode service status` URL; `opencode api GET /api/session/active` and
    `/api/session` work; `opencode stats --days 0 --json` gives tokens/cost/per model.
  - Agent Deck v1.16.41: `status --json`, `list --json` work; `limits` is off (needs a config change: not used).
  - Proxy `usage.jsonl` row fields: ts, alias, model, ok, in, out, error (+ ms, rl_req, rl_tok on the server).
  - LiteLLM has no spend database (usage comes from the logger file), so per-model counts need the server log (D5).
- Research: PySide6 6.12.1 (macOS 14+ universal2, win_amd64, manylinux), PyInstaller 6.22.3, Tauri v2 compared.
- Next: owner answers D1-D10 in `docs/BUILD_PLAN.md` §12, then build per the plan. Verify the `macos-15-intel`
  runner label when writing CI.
- Not looked at: Windows machine itself (paths assumed to mirror the Mac under `%USERPROFILE%`).
