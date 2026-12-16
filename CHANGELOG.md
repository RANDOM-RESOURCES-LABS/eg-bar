# Changelog

## 2.1.0
- No providers, balances or model servers built in: EG Bar shows what it finds and what you add in Settings.
- Providers come from the proxy's usage log (any LiteLLM provider); Settings > Providers gives names, menu bar
  labels, model fragments and per-minute / per-month limits. Settings > Model names renames models.
- Balances: DeepSeek (USD or CNY), Moonshot (global and China, below zero when in debt) and OpenRouter. A balance
  shows once its key is in `~/.config/egbar/keys/<provider>.key`, its usual environment variable or the keychain
  item `<provider>-api-key`; Settings > Balances sets another key file or alert level. Exact amounts, currency kept.
- Model servers: LiteLLM, Ollama, LM Studio, llama.cpp and vLLM found on this computer at their usual ports, plus
  any server added by address in Settings (read-only checks).
- Menu bar: choose up to 4 things (Claude plan, calls today, any provider or balance).
- A harness's desktop app shows as "app open" without also counting as a running program.
- Older settings files upgrade themselves; your switches and limits are kept.

## 2.0.7
- The home server has a name you choose (Settings > Home server > Name shown, default "Home server"); nothing about
  any particular server is built into the app. Its links are "Control panel" and "Admin page".
- What the server health check looks at is set in Settings (proxy container and its usage log, control panel
  service and health address, backup and backup copy services); each empty one is not checked. Values are checked
  and quoted before they go into the ssh command.
- The panel no longer redraws under the mouse: a background update waits until the mouse leaves (Refresh and your
  own clicks still show at once), and nothing is redrawn when nothing changed.
- Release smoke runs check that a status was built (a clean machine shows no sections).
- README.

## 2.0.6 (tagged, not published: its release smoke run expected sections on a clean machine)
- Nothing personal in the defaults: every home-server setting starts empty and its parts stay out of sight until
  set; Settings accepts the fields empty.
- One EG Bar on the computer: installing or updating keeps no old copy.

## 2.0.5
- Windows test fix (2.0.4 was tagged but not published).

## 2.0.4
- One switch per item (Settings > What shows), a first-start setup window, and a Found card for new finds (Show /
  Not now / Don't show again) with one notification.
- Other harness command-line tools by program name, including your own.
- Drag the panel's header to keep it open as a small window.
- The menu bar keeps the sparkles star when all is well.

## 2.0.3
- A low DeepSeek balance is a dismissable Heads up, not a red menu bar; low rows get a stack of coins.
- New app icon: "EG/" on a green box (app, window, Windows/Linux tray).

## 2.0.2
- Sub-lines fold under their line with a count; the menu bar title follows the bar's colour.

## 2.0.1
- Panel redesign: header with a status pill, section cards, meters for the Claude plan and NVIDIA.

## 2.0.0
- First release of EG Bar 2: macOS menu bar, Windows and Linux tray from one codebase.
