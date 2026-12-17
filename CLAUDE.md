# EG Bar 2

Cross-platform status app (macOS menu bar, Windows tray, Linux tray) for the owner's AI setup: proxy routes, usage,
active harnesses, home server health. Replaces the Mac-only EG Bar in the server repo's `mac/eg-bar` (decision D4).
Global rules in `~/.claude/rules/` apply (MONEY_RULES for the DeepSeek balance maths, SECRETS_RULES for keys,
the home-server rules for anything touching the server).

Read first: `docs/STATUS.md` (newest HANDOFF on top), then `docs/BUILD_PLAN.md`.

## Hard rules for this project
- **Read-only towards the home server.** HTTP health probes are fine; the ssh check is the old read-only probe only, under
  the owner's standing approval (D9). Never change anything on the server from this app.
- **Keys never printed, logged or passed as command arguments.** Read in-process from where they live (key files,
  Keychain, Windows Credential Manager, `gh auth token`).
- **Money values are Decimal** (DeepSeek balance and spend). No float arithmetic on amounts.
- Every source can fail alone and shows "unknown" with a plain reason; the app never crashes on bad data.
- Plain words on screen; standard short button labels.

## Commands
- `uv sync` · `uv run egbar` (tray app) · `uv run egbar --text` / `--json` / `--snapshot out.png [--dark]`
- Gates: `uv run ruff format --check .` · `uv run ruff check .` · `uv run pyright` · `QT_QPA_PLATFORM=offscreen uv run pytest`
- Build: `uv run pyinstaller packaging/egbar.spec`; install: `scripts/install.sh [vX.Y.Z|--local]` (Mac/Linux), `scripts/install.ps1` (Windows)
- Release: bump `version` in `pyproject.toml` and `src/egbar/__init__.py`, push, then tag `vX.Y.Z` (CI builds and publishes)
- Tests bind 127.0.0.1 ports (fake HTTP server): run pytest outside Claude Code's sandbox.

## Environment notes
- This Mac is Intel (x86_64), macOS 26. Claude Code's sandbox blocks `opencode` (it writes its log) and LAN/Tailscale
  probes: run those checks outside the sandbox.
- OpenCode v2 service: `opencode service status` prints its URL; its API needs auth, so go through `opencode api`.
