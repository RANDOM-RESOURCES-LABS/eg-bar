# EG Bar 2 status

## HANDOFF 2026-12-10: GitHub repo created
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
  GitHub repo yet. Old EG Bar still running from `EG-FORGE/mac/eg-bar` (LaunchAgent `com.eg.egbar`).
- Done: read the old EG Bar (Swift shell + `eg_bar.py` + `build.sh`), GENERAL map/status, global rules, design tools
  list; probed every data source on this Mac:
  - Proxy: tunnel 127.0.0.1:14000 and LAN refused, Tailscale off on this Mac today → EG-FORGE unreachable from here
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
