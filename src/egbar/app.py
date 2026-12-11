"""The tray app: tray icon + panel, a background refresh loop, alerts for new problems, clicks that open things.

Refreshes run in a worker thread (the UI never waits on a probe). A refresh happens when a source is due (5 s tick),
5 s after a wake (the wall clock jumped) or a network change, and when the owner presses Refresh."""

from __future__ import annotations

import contextlib
import dataclasses
import getpass
import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QIcon, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket, QNetworkInformation
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from egbar import config, platform, rules, updater, wol
from egbar.collector import Collector
from egbar.model import Action, Status
from egbar.platform import cocoa
from egbar.state import State
from egbar.ui import logo
from egbar.ui.panel import Panel
from egbar.ui.settings import SettingsDialog
from egbar.ui.setup import SetupDialog
from egbar.ui.tray import ClickGuard, Tray, make_tray

log = logging.getLogger(__name__)

TICK_S = 5
SETTLE_MS = 5000  # give Wi-Fi and Tailscale a few seconds after a wake or network change
UPDATE_EXIT = 75  # non-zero on purpose: launchd (KeepAlive SuccessfulExit=false) starts the new copy


class EGBar(QObject):
    status_ready = Signal(object)  # Status | None, from the worker thread
    update_done = Signal(str, str)  # outcome ("restart" / "quit" / ""), error sentence

    def __init__(self, qapp: QApplication) -> None:
        super().__init__()
        self.qapp = qapp
        self.cfg, warning = config.load()
        self.state = State()
        self.collector = Collector(self.cfg, self.state)
        self.status: Status | None = None
        self.known: set[str] = set()
        self.first_status = True
        self.refreshing = False
        self.user_refresh = False
        self.last_wall = time.time()
        self.guard = ClickGuard()
        self.setup_open = False

        self.panel = Panel(popup=True)
        self.panel.refresh_requested.connect(lambda: self.refresh(force=True, by_user=True))
        self.panel.settings_requested.connect(self.open_settings)
        self.panel.quit_requested.connect(self.quit)
        self.panel.wake_requested.connect(self.wake)
        self.panel.action_requested.connect(self.do_action)
        self.panel.copy_requested.connect(lambda text: QGuiApplication.clipboard().setText(text))
        self.panel.dismiss_requested.connect(self.dismiss)
        self.panel.choice_requested.connect(self.choose)
        self.panel.hidden.connect(self.guard.panel_hidden)

        self.menu = QMenu()
        for label, slot in (
            ("Refresh", lambda: self.refresh(force=True, by_user=True)),
            ("Open panel", self.open_panel),
            ("Wake server", self.wake),
            ("Settings", self.open_settings),
            ("Quit", self.quit),
        ):
            act = QAction(label, self.menu)
            act.triggered.connect(slot)
            self.menu.addAction(act)

        self.tray: Tray | None = make_tray(self.menu)
        if self.tray is None:
            QMessageBox.information(
                None, "EG Bar", "No system tray was found on this desktop, so EG Bar opens as a small window instead."
            )
            self.panel = self._window_panel()
        else:
            self.tray.clicked.connect(self.toggle_panel)
            self.tray.menu_requested.connect(self.show_menu)
        platform.setup_notifications()

        self.status_ready.connect(self.on_status)
        self.update_done.connect(self.on_update_done)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_S * 1000)
        self._watch_network()
        if warning:
            self.panel.set_status(None, stale=False, busy=True, error=warning)
        self.refresh(force=True)

    # ---- window fallback (no tray) ----
    def _window_panel(self) -> Panel:
        p = Panel(popup=False)
        p.setWindowTitle("EG Bar")
        for sig, slot in (
            (p.refresh_requested, lambda: self.refresh(force=True, by_user=True)),
            (p.settings_requested, self.open_settings),
            (p.quit_requested, self.quit),
            (p.wake_requested, self.wake),
        ):
            sig.connect(slot)
        p.action_requested.connect(self.do_action)
        p.copy_requested.connect(lambda text: QGuiApplication.clipboard().setText(text))
        p.dismiss_requested.connect(self.dismiss)
        p.choice_requested.connect(self.choose)
        p.show()
        return p

    # ---- refresh loop ----
    def tick(self) -> None:
        now = time.time()
        jumped = now - self.last_wall > 2 * TICK_S + 1
        self.last_wall = now
        if jumped:  # the computer slept: same test on every OS
            QTimer.singleShot(SETTLE_MS, lambda: self.refresh(force=True))
            return
        self.refresh()
        self._paint()

    def _watch_network(self) -> None:
        try:
            if QNetworkInformation.loadDefaultBackend():
                ni = QNetworkInformation.instance()
                if ni is not None:
                    ni.reachabilityChanged.connect(
                        lambda *_: QTimer.singleShot(SETTLE_MS, lambda: self.refresh(force=True))
                    )
        except Exception:
            log.info("no network change notifications on this system")

    def refresh(self, force: bool = False, by_user: bool = False) -> None:
        if self.refreshing:
            return
        self.refreshing = True
        self.user_refresh = by_user
        if by_user:
            self.panel.set_busy(True)
        threading.Thread(target=self._work, args=(force,), name="egbar-refresh", daemon=True).start()

    def _work(self, force: bool) -> None:
        try:
            status = self.collector.refresh(force=force)
        except Exception as e:  # never let the loop die
            log.warning("refresh failed: %s", type(e).__name__)
            status = None
        self.status_ready.emit(status)

    def stale(self) -> bool:
        if self.status is None:
            return False
        return time.time() - self.status.ts > self.cfg.thresholds.stale_after_s

    def on_status(self, status: Status | None) -> None:
        self.refreshing = False
        if status is not None:
            self.status = status
            self.notify_new(status)
        self._paint()
        if status is not None and not self.cfg.setup_done and not self.setup_open:
            QTimer.singleShot(0, self.open_setup)

    def _paint(self, force: bool = False) -> None:
        s = self.status
        stale = self.stale()
        if self.tray is not None:
            self.tray.set_state(s.title if s else "EG", s.level if s else "good", stale)
        busy = self.refreshing and self.user_refresh
        self.panel.set_status(s, stale=stale, busy=busy, force=force or self.user_refresh)

    def notify_new(self, status: Status) -> None:
        """One alert per new problem or low balance; none while it stays, none when it clears or is dismissed."""
        alerts = [("EG Bar: needs you", p.text) for p in status.problems]
        alerts += [("EG Bar: heads up", n.text) for n in status.notices]
        alerts += [
            ("EG Bar: found", f"{i.name} found on this computer. Open EG Bar to choose whether it shows.")
            for i in status.items
            if i.asking
        ]
        now = {text for _, text in alerts}
        for title, text in sorted(alerts):
            if text in self.known:
                continue
            if not platform.notify(title, text) and self.tray is not None:
                self.tray.show_message(title, text)
        self.known = now

    def dismiss(self, key: str) -> None:
        """Hide a low-balance alert until its condition clears (kept across restarts in the state file)."""
        rules.dismiss(self.state, key)
        if self.status is not None:
            self.status = dataclasses.replace(self.status, notices=[n for n in self.status.notices if n.key != key])
        self._paint(force=True)

    def choose(self, key: str, choice: str) -> None:
        """The Found card: Show, Not now (ask again in a week) or Don't show again (Settings can turn it on)."""
        if choice == "later":
            rules.put_off(self.state, key)
        else:
            self.cfg.show[key] = choice == "show"
            self._save_config()
        self._rebuild()

    def _save_config(self) -> None:
        try:
            config.save(self.cfg)
        except OSError:
            QMessageBox.warning(None, "EG Bar", "Your choice could not be saved; it lasts until EG Bar quits.")

    def _rebuild(self) -> None:
        try:
            self.status = self.collector.rebuild()
        except Exception as e:  # keep the last screen rather than none
            log.warning("rebuild failed: %s", type(e).__name__)
        self._paint(force=True)

    def open_setup(self) -> None:
        """First start: pick what shows from what was found. Closing without Save asks again next start."""
        if self.setup_open or self.cfg.setup_done or self.status is None:
            return
        self.setup_open = True
        self._activate()
        dlg = SetupDialog(self.status.items)
        try:
            if not dlg.exec():
                return
            self.cfg.show.update(dlg.choices)
            self.cfg.setup_done = True
            self._save_config()
            self._rebuild()
        finally:
            self.setup_open = False

    # ---- clicks ----
    def toggle_panel(self, anchor: QRect) -> None:
        if self.panel.isVisible() and self.panel.detached:
            self.panel.show_at(anchor)  # a dragged-off window snaps back under the icon
            return
        if self.panel.isVisible():
            self.panel.hide()
            return
        if not self.guard.should_open():
            return
        self._activate()
        self.panel.show_at(anchor)

    def open_panel(self) -> None:
        if self.tray is not None:
            self._activate()
            self.panel.show_at(self.tray.anchor())
        else:
            self.panel.show()
            self.panel.raise_()

    def show_menu(self, pos: QPoint) -> None:
        self.panel.hide()
        self._activate()
        self.menu.popup(pos)

    @staticmethod
    def _activate() -> None:
        if sys.platform == "darwin":
            try:
                ak = cocoa.appkit()

                ak.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            except Exception:
                pass

    def do_action(self, a: Action) -> None:
        if a.kind == "url":
            QDesktopServices.openUrl(QUrl(a.target))
            self.panel.close_if_popup()
            return
        if a.kind == "update":
            self.install_update(a.target)
            return
        try:
            platform.open_action(a)
        except platform.OpenFailed as e:
            QMessageBox.warning(None, "EG Bar", str(e).capitalize())
            return
        self.panel.close_if_popup()

    def wake(self) -> None:
        f = self.cfg.forge
        if not f.mac:
            QMessageBox.information(
                None, "EG Bar", "Add the server's network card (MAC) address in Settings > Home server to wake it."
            )
            return
        try:
            sent = wol.wake(f.mac, f.broadcast or "255.255.255.255")
        except ValueError as e:
            QMessageBox.warning(None, "EG Bar", str(e))
            return
        msg = (
            f"Wake signal sent to {config.server_name(self.cfg)}; it takes about a minute to start."
            if sent
            else "No wake signal could be sent."
        )
        if not platform.notify("EG Bar", msg) and self.tray is not None:
            self.tray.show_message("EG Bar", msg)
        QTimer.singleShot(60_000, lambda: self.refresh(force=True))

    def open_settings(self) -> None:
        self.panel.close_if_popup()
        self._activate()
        dlg = SettingsDialog(self.cfg, self.status.items if self.status else [])
        if not dlg.exec() or dlg.result_cfg is None:
            return
        try:
            config.save(dlg.result_cfg)
        except OSError:
            QMessageBox.warning(None, "EG Bar", "Settings could not be saved.")
            return
        self.cfg = dlg.result_cfg
        self.collector.cfg = self.cfg
        if dlg.autostart_changed is not None:
            try:
                platform.set_autostart(dlg.autostart_changed)
            except OSError:
                QMessageBox.warning(None, "EG Bar", "Start at login could not be changed.")
        self.refresh(force=True)

    # ---- update ----
    def install_update(self, tag: str) -> None:
        if not platform.frozen():
            QMessageBox.information(
                None, "EG Bar", f"{tag} is out. This copy runs from source: update it with git pull, then uv sync."
            )
            return
        ask = QMessageBox.question(None, "EG Bar", f"Install EG Bar {tag} now? EG Bar restarts when it is done.")
        if ask != QMessageBox.StandardButton.Yes:
            return
        assets = {}
        u = self.collector.results.get("update_check")
        if u is not None and u.ok:
            assets = dict(u.data.get("assets") or {})
        threading.Thread(target=self._update_work, args=(assets,), daemon=True).start()

    def _update_work(self, assets: dict[str, int]) -> None:
        try:
            outcome = updater.install(assets)
        except updater.UpdateFailed as e:
            self.update_done.emit("", str(e))
            return
        except Exception as e:
            self.update_done.emit("", f"the update failed ({type(e).__name__}); nothing was changed")
            return
        self.update_done.emit(outcome, "")

    def on_update_done(self, outcome: str, error: str) -> None:
        if error:
            QMessageBox.warning(None, "EG Bar", f"Update not installed: {error}.")
            return
        if outcome == "restart":
            cmd = updater.restart_command()
            if cmd:
                with contextlib.suppress(platform.OpenFailed):
                    platform.spawn(cmd)
                self.quit()
            else:
                self._exit(UPDATE_EXIT)
        else:
            self.quit()

    # ---- quit ----
    def _exit(self, code: int) -> None:
        if self.tray is not None:
            self.tray.hide()
        self.collector.shutdown()
        self.state.save()
        self.qapp.exit(code)

    def quit(self) -> None:
        self._exit(0)  # exit 0: the LaunchAgent leaves it quit


def _single_instance(qapp: QApplication) -> QLocalServer | None:
    """Only one EG Bar per user. Returns the server to keep alive, or None if another copy runs."""
    name = f"egbar-{getpass.getuser()}"
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(300):
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)  # a stale socket left by a crash
    server = QLocalServer(qapp)
    server.listen(name)
    return server


def app_icon() -> QIcon:
    """The logo at the sizes windows, the task bar and dialogs ask for."""
    ic = QIcon()
    for size in (16, 32, 64, 128, 256):
        ic.addPixmap(QPixmap.fromImage(logo.icon(size)))
    return ic


def run() -> int:
    logging.basicConfig(level=os.environ.get("EGBAR_LOG", "WARNING"))
    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName("EG Bar")
    qapp.setWindowIcon(app_icon())
    qapp.setQuitOnLastWindowClosed(False)
    server = _single_instance(qapp)
    if server is None:
        print("EG Bar is already running.", file=sys.stderr)
        return 0
    if updater.remove_previous():
        log.info("removed the copy kept from before the last update")
    bar = EGBar(qapp)
    code = qapp.exec()
    del bar, server
    return code
