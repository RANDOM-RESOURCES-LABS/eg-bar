# Changelog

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
