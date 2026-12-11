# EG Bar

A small status app for your AI coding setup. It lives in the **macOS menu bar**, the **Windows system tray** and
the **Linux tray**, and shows at a glance:

- your **Claude plan** use (5-hour and weekly),
- the **harnesses** you have open (Claude Code, OpenCode, Agent Deck, other command-line agents, your own),
- **AI proxy** health and **free-model** use (NVIDIA, Groq, Cerebras, Gemini, Cohere, Cloudflare),
- your **DeepSeek** balance and spend today,
- an optional **home server**: its health, backups, disk and memory, with a Wake button,
- **Tailscale** on this computer.

It only **reads**. It never changes anything on your computer's tools or on your server.

| Light | Dark |
|---|---|
| ![EG Bar panel, light](docs/images/panel-light.png) | ![EG Bar panel, dark](docs/images/panel-dark.png) |

The menu bar shows a short title such as `C 30% · NV 120` (Claude 5-hour use · NVIDIA calls today). A sparkles
star means all is well, a red triangle means something needs you, and a clock means the data is old. Click it for
the panel; right-click for Refresh, Open panel, Wake server, Settings and Quit.

---

## Install

Pick the file for your computer from the [latest release](../../releases/latest).

| | How |
|---|---|
| **macOS** (Intel; runs on Apple silicon through Rosetta) | Download `EG-Bar-macos-x86_64.zip`, or run `scripts/install.sh` from a copy of this repository. It installs `~/Applications/EG Bar.app` and starts it at login. |
| **Windows 10/11** | Run `EG-Bar-windows-x64-setup.exe` (no admin needed), or `scripts\install.ps1`. Tick "Start EG Bar when I log in" if you want that. |
| **Linux** (x86_64) | Run `scripts/install.sh` (or unpack `EG-Bar-linux-x86_64.tar.gz`). It installs to `~/.local/share/egbar`, adds `egbar` to `~/.local/bin` and starts at login. Your desktop needs a system tray (StatusNotifier). |

The builds are not signed yet: macOS may say the app is from an unidentified developer (right-click > Open the
first time), and Windows SmartScreen may ask once.

Only one EG Bar is kept on the computer: installing or updating replaces the old copy. To go back to an older
version: `scripts/install.sh v2.0.5` (Mac/Linux) or that release's installer (Windows).

**Updates:** when a newer release is out, the panel shows **Install**. EG Bar downloads it, checks its SHA-256
against the release's `SHA256SUMS`, swaps itself and restarts.

---

## First start

EG Bar looks around this computer and opens **Set up EG Bar**: everything it found, each with a tick box (ticked),
and what it can watch but did not find. Untick what you do not want and press **Save**. Close the window without
saving and it asks again next time.

Later, when something new appears (you install OpenCode, a key file shows up, your proxy starts answering), the
panel shows a **Found** card, and you get one notification:

- **Show**: it shows from now on.
- **Not now**: hidden; EG Bar asks again in a week.
- **Don't show again**: hidden for good. You can still turn it on in Settings.

Drag the panel's header and let go: it stays open as a small window on top of everything. Click the menu bar
icon to put it back under the bar.

---

## What EG Bar reads

Everything is read on this computer, except the home server's health (one read-only ssh command). Keys are read
by the app itself and never printed, logged or put on a command line.

| What | Where it comes from | How often |
|---|---|---|
| Claude plan | `~/.claude/usage-cache.json`, written by your Claude Code status line script (EG Bar shows "no data yet" without it) | 1 min |
| Claude Code sessions | `~/.claude/sessions/*.json` of the Claude Code processes that are running (the `.key` files beside them are never read) | 10 s |
| OpenCode | the `opencode` command: its service status and sessions; use today from `opencode stats` | 15 s / 5 min |
| Agent Deck | `agent-deck status --json` and `agent-deck list --json` | 15 s |
| Other harnesses | the running processes and your PATH: Codex CLI, Gemini CLI, Aider, Goose, Cursor Agent, Qwen Code, Crush, Amp, Copilot CLI, Kimi CLI, plus your own (see below) | 15 s |
| DeepSeek balance | DeepSeek's balance API with your key from `~/.config/opencode/deepseek.key`; spend today is worked out from the balance change (exact decimals) | 15 min |
| AI proxy | `GET /health/liveliness` on port 4000 of your server, by each route you set up (ssh tunnel, home network, Tailscale) | 30 s |
| Local models | the model router's page on port 8080, same routes | 1 min |
| Free-model use | the proxy's usage log: `~/.litellm/usage.jsonl` on this computer and the server's copy that comes with the health check | 1 min |
| Home server health | one `ssh <your server>` running a read-only script: disk, free memory and running containers, plus only what you name in Settings (proxy container, control panel service, backup services) | 1 min |
| Tailscale | whether this computer holds a Tailscale address (100.64.0.0/10); no Tailscale command is run | 30 s |
| Updates | GitHub's releases for this app (while the repository is private: with your GitHub token from the Keychain / Credential Manager item `github-pat`, or `gh auth token`) | 6 h |

A part that cannot be read shows **unknown** with the reason; everything else keeps working.

---

## Connect your home server (optional)

Without a server, EG Bar simply leaves the server parts out. To add one, open **Settings > Home server**:

| Setting | What to put | Example |
|---|---|---|
| Name shown | What the screens call it | `Home server` |
| ssh name | A host name from your `~/.ssh/config` that logs in **with a key, no password** (EG Bar uses `BatchMode`) | `myserver` |
| Home network address | The server's address on your home network | `192.168.1.20` |
| Tailscale address | Its Tailscale address, to reach it away from home | `100.64.0.20` |
| Network card (MAC) | For **Wake server** (Wake-on-LAN) | `02:11:22:33:44:55` |
| Wake-on-LAN broadcast | Your home network's broadcast address | `192.168.1.255` |
| Proxy tunnel | A local port forwarded to the server's proxy, if you use one | `127.0.0.1:14000` |
| Local models tunnel | The same for the model router | `127.0.0.1:18080` |
| Control panel link / Admin page link | Pages you want under **Links** | `https://myserver.local:9090` |

What the health check looks at (each one empty = not checked; disk, memory and running containers are always read):

| Setting | What to put | Example |
|---|---|---|
| AI proxy container (Docker) | The container of your AI proxy: its health and restarts | `ai-proxy` |
| Its usage log, inside the container | The proxy's JSON-lines usage log, for free-model use and the Cohere month count | `/data/usage.jsonl` |
| Its compose folder | Only used in the restart command a fix shows you | `/opt/ai-proxy` |
| Control panel service (systemd) | A service that should be running | `my-panel` |
| Control panel health address | An address on the server that answers when that service is fine | `http://127.0.0.1:8080/health` |
| Backup service / Backup copy service (systemd) | Services whose last run should have succeeded | `backup`, `backup-copy` |

These go into the ssh command, so EG Bar only accepts plain names, paths and addresses (no spaces or shell
characters) and quotes them; anything else is refused in Settings and never sent.

Every field may stay empty; fill in only what you use. A minimal setup is the ssh name plus one address.

Before you save, check from a terminal that this works without asking anything:

```bash
ssh -o BatchMode=yes myserver true
```

An ssh tunnel for the proxy looks like this (keep it running, for example as a login item):

```bash
ssh -N -L 14000:127.0.0.1:4000 -L 18080:127.0.0.1:8080 myserver
```

The AI proxy is expected to answer `/health/liveliness` on port 4000 (as LiteLLM does) and the model router to
serve a page on port 8080.

---

## Your own harness

Any command-line agent can be watched by its program name. **Settings > Your harnesses > Add harness**: a name
and the program you type to start it, for example `Random` and `random`. EG Bar shows whether it is installed and
how many copies are running. A tool that runs inside Node, Python, Bun or Deno is matched by its script name.

---

## Change settings later

**Settings** (panel footer or right-click menu):

- **Start EG Bar when I log in**
- **What shows**: one switch per item, grouped like the panel; "(not found yet)" marks what EG Bar has not seen
- **Your harnesses**
- **Alert levels**: DeepSeek low balance, NVIDIA calls a minute, Claude plan amber/red, server disk and memory,
  Cohere calls a month, when data counts as old
- **How often** each part is checked
- **Home server** (above)

A low DeepSeek balance never turns the menu bar red: it shows a **Heads up** strip you can dismiss (it comes back if
the balance runs low again after a top-up), and the low rows get a small stack of coins.

Settings are saved in `config.toml`; EG Bar's own memory (what it has found, dismissed alerts, recent events) is in
`state.json`, both in:

| macOS | Windows | Linux |
|---|---|---|
| `~/Library/Application Support/EG Bar/` | `%APPDATA%\EG Bar\` | `~/.config/egbar/` |

You can edit `config.toml` by hand while EG Bar is quit; anything it cannot use falls back to the default, one
setting at a time. To start over (the setup window comes back), quit EG Bar and delete `config.toml` and
`state.json`.

```toml
setup_done = true

[show]            # true = show, false = hide; missing = not decided (the Found card asks)
deepseek = true
agent_deck = false
"cli:random" = true

[[harnesses]]
name = "Random"
program = "random"

[forge]           # the home server
name = "Home server"
ssh_host = "myserver"
lan_ip = "192.168.1.20"
proxy_container = "ai-proxy"
backup_service = "backup"
```

---

## Command line

```bash
egbar --text                      # check once, print readable text
egbar --json                      # check once, print JSON
egbar --snapshot panel.png --dark # draw the panel to a PNG
```

On the Mac the app's own command is `~/Applications/EG Bar.app/Contents/MacOS/EGBar` (same options).

---

## Build from source

Needs [uv](https://docs.astral.sh/uv/) and Python 3.13.

```bash
uv sync
uv run egbar                       # the tray app
uv run pyinstaller packaging/egbar.spec
scripts/install.sh --local         # install the build you just made
```

Checks: `uv run ruff format --check .`, `uv run ruff check .`, `uv run pyright`, and
`QT_QPA_PLATFORM=offscreen uv run pytest` (the tests start small local web servers, so run them outside any
sandbox that blocks local ports).

Releases: bump `version` in `pyproject.toml` and `src/egbar/__init__.py`, push, then push a tag `vX.Y.Z`. GitHub
Actions builds and tests on macOS, Windows and Linux and publishes the release with `SHA256SUMS`.

Code layout: `src/egbar/sources/` (one file per thing read), `rules.py` (turns what was read into lines, problems
and the title), `items.py` (what can be shown), `ui/` (panel, settings, setup, tray), `platform/` (per-OS bits),
`updater.py`, `cli.py`. Design notes and decisions: [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md); current state:
[docs/STATUS.md](docs/STATUS.md); changes: [CHANGELOG.md](CHANGELOG.md).
