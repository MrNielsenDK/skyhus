"""The card and the sheet "Full check" (feature 0022)."""

import json
import os
import subprocess
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
from PySide6.QtCore import QObject  # noqa: E402

from skyhus.viewmodels import AppController  # noqa: E402

from conftest import make_account_dir  # noqa: E402
from test_qml import load, visible_items  # noqa: E402,F401
from test_viewmodels import Clock, service_show  # noqa: E402

NOW = time.time()
SERVICE = "onedrive-x.service"


def journal_line(message, cursor, when, pid="100"):
    return json.dumps({"SYSLOG_IDENTIFIER": "onedrive", "_PID": pid, "MESSAGE": message,
                       "__REALTIME_TIMESTAMP": str(int(when * 1_000_000)), "__CURSOR": cursor})


LONG_SCAN = [
    journal_line("Performing a full scan of online data to ensure consistent local state", "c1", NOW - 900),
    journal_line("Processing 80195 applicable JSON items received from Microsoft OneDrive ...", "c2", NOW - 70),
    journal_line("Sync with Microsoft OneDrive is complete", "c3", NOW - 60),
]
RUNNING_SCAN = [
    journal_line("Sync with Microsoft OneDrive is complete", "c1", NOW - 900),
    journal_line("Performing a full scan of online data to ensure consistent local state", "c2", NOW - 600),
]


class FakeSystem:
    """A replacement for ``subprocess.run``: ``journalctl`` gives ``lines`` and ``systemctl show`` gives ``active``."""

    def __init__(self, lines=(), active="active"):
        self.lines = list(lines)
        self.active = active
        self.calls = []

    def __call__(self, args, **kwargs):
        args = list(args)
        self.calls.append(args)
        out = ""
        if args[0] == "journalctl" and "-n" in args:
            out = "\n".join(self.lines) + "\n" if self.lines else ""
        elif args[0] == "systemctl" and "show" in args:
            out = service_show(SERVICE, self.active)
        elif args[0] == "systemctl" and "cat" in args:
            out = '[Service]\nExecStart=/usr/bin/onedrive --monitor --confdir="%h/.config/onedrive-x"\n'
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    def changes(self):
        return [c for c in self.calls if c[0] == "systemctl" and c[2] in ("reset-failed", "restart", "start", "stop")]


def service_home(home, config=""):
    confdir = make_account_dir(home, "onedrive-x", config=config, refresh_token=True)
    unit = home / ".config" / "systemd" / "user" / SERVICE
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text('[Service]\nExecStart=/usr/bin/onedrive --monitor --confdir="%h/.config/onedrive-x"\n')
    return confdir


def pump(controller, predicate, timeout=5.0):
    app = QtGui.QGuiApplication.instance()
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:
        controller._poll_activity()
        controller._poll_status()
        app.processEvents()
        time.sleep(0.01)
    assert predicate()


def ready_controller(home, tmp_path, system, confdir):
    proc = tmp_path / "proc"
    proc.mkdir(exist_ok=True)
    clock = Clock()
    controller = AppController(home, run=system, proc_root=proc, clock=clock, sleep=clock.sleep)
    controller.refreshStatus()
    pump(controller, lambda: controller._status_job is None)
    controller.openActivity(str(confdir))
    pump(controller, lambda: controller.activityState == "ready")
    return controller


# The card


def test_card_shows_the_last_long_scan_and_the_hint(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(LONG_SCAN), confdir)

    card = controller.fullScan

    assert card["visible"] is True
    assert card["label"] == "Every hour"
    assert card["detail"].startswith("Last check: today at ")
    assert card["detail"].endswith(" · took 14 min · 80,195 items")
    assert card["hint"] == "The last full check took 14 min. A daily check uses less power."
    assert card["editable"] is True


def test_card_shows_a_running_scan_without_hint(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(RUNNING_SCAN), confdir)

    card = controller.fullScan

    assert card["detail"].startswith("Running now · started today at ")
    assert card["detail"].endswith(" · 10 min")
    assert card["hint"] == ""


def test_a_stopped_service_has_no_running_scan(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(RUNNING_SCAN, active="inactive"), confdir)

    assert controller.fullScan["detail"] == "No full check in the last 24 hours"


def test_card_for_an_account_with_the_scan_off(app, home, tmp_path):
    confdir = service_home(home, config='monitor_fullscan_frequency = "0"\n')
    controller = ready_controller(home, tmp_path, FakeSystem(), confdir)

    assert controller.fullScan["label"] == "Off"
    assert controller.fullScan["detail"] == "Normal syncs continue every 5 min"


def test_no_card_without_service(app, home, tmp_path):
    confdir = make_account_dir(home, "onedrive-y", config="", refresh_token=True)
    proc = tmp_path / "proc"
    proc.mkdir()
    controller = AppController(home, run=FakeSystem(), proc_root=proc)
    controller.openActivity(str(confdir))

    assert controller.fullScan == {"visible": False}
    controller.openFullScan(str(confdir))
    assert controller.fullScanSheet["open"] is False


# The sheet


def test_sheet_shows_the_current_choice(app, home, tmp_path):
    confdir = service_home(home, config='monitor_fullscan_frequency = "288"\n')
    controller = ready_controller(home, tmp_path, FakeSystem(), confdir)

    controller.openFullScan(str(confdir))
    sheet = controller.fullScanSheet

    assert sheet["open"] is True
    assert sheet["choice"] == "daily"
    assert [c["label"] for c in sheet["choices"]] == ["Every hour", "Every day", "Every week", "Off"]
    assert sheet["current"] == ""
    assert sheet["restarts"] is True
    assert sheet["canSave"] is True


def test_sheet_shows_a_value_that_is_not_a_choice(app, home, tmp_path):
    confdir = service_home(home, config='monitor_fullscan_frequency = "24"\n')
    controller = ready_controller(home, tmp_path, FakeSystem(), confdir)

    controller.openFullScan(str(confdir))

    assert controller.fullScanSheet["choice"] == ""
    assert controller.fullScanSheet["canSave"] is False
    assert controller.fullScanSheet["current"] == "Now: every 2 h (monitor_fullscan_frequency = 24)"


def test_save_writes_the_value_and_restarts_a_running_service(app, home, tmp_path):
    confdir = service_home(home, config='sync_dir = "~/X"\n')
    system = FakeSystem()
    controller = ready_controller(home, tmp_path, system, confdir)

    controller.openFullScan(str(confdir))
    controller.chooseFullScan("daily")
    controller.saveFullScan()

    assert controller.fullScanSheet["open"] is False
    assert (confdir / "config").read_text() == 'sync_dir = "~/X"\nmonitor_fullscan_frequency = "288"\n'
    pump(controller, lambda: not controller._action_jobs)
    assert system.changes() == [["systemctl", "--user", "reset-failed", SERVICE],
                                ["systemctl", "--user", "restart", SERVICE]]
    assert controller.fullScan["label"] == "Every day"


def test_save_does_not_start_a_stopped_service(app, home, tmp_path):
    confdir = service_home(home)
    system = FakeSystem(active="inactive")
    controller = ready_controller(home, tmp_path, system, confdir)

    controller.openFullScan(str(confdir))
    assert controller.fullScanSheet["restarts"] is False
    controller.chooseFullScan("off")
    controller.saveFullScan()

    assert (confdir / "config").read_text() == 'monitor_fullscan_frequency = "0"\n'
    assert system.changes() == []
    assert controller._action_jobs == {}


def test_save_without_a_change_does_nothing(app, home, tmp_path):
    confdir = service_home(home)
    system = FakeSystem()
    controller = ready_controller(home, tmp_path, system, confdir)

    controller.openFullScan(str(confdir))
    controller.saveFullScan()

    assert (confdir / "config").read_text() == ""
    assert system.changes() == []


def test_cancel_changes_nothing(app, home, tmp_path):
    confdir = service_home(home)
    system = FakeSystem()
    controller = ready_controller(home, tmp_path, system, confdir)

    controller.openFullScan(str(confdir))
    controller.chooseFullScan("weekly")
    controller.closeFullScan()
    controller.saveFullScan()

    assert (confdir / "config").read_text() == ""
    assert system.changes() == []


def test_no_change_while_the_service_is_busy(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(), confdir)
    controller._model.set_busy(str(confdir), True)

    assert controller.fullScan["editable"] is False
    controller.openFullScan(str(confdir))
    assert controller.fullScanSheet["open"] is False


def test_unknown_choice_is_ignored(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(), confdir)

    controller.openFullScan(str(confdir))
    controller.chooseFullScan("monthly")

    assert controller.fullScanSheet["choice"] == "hourly"


# QML


def test_card_and_sheet_render_without_warnings(load, home):
    confdir = service_home(home)
    engine, controller, warnings = load(home, run=FakeSystem(LONG_SCAN))
    root = engine.rootObjects()[0]
    controller.openActivity(str(confdir))
    pump(controller, lambda: controller.activityState == "ready")
    QtGui.QGuiApplication.instance().processEvents()

    assert root.findChild(QObject, "fullScanLabel").property("text") == "Every hour"
    assert visible_items(root, "fullScanHint")

    controller.openFullScan(str(confdir))
    QtGui.QGuiApplication.instance().processEvents()

    assert root.findChild(QObject, "fullScanSheet").property("visible") is True
    boxes = visible_items(root, "fullScanChoiceBox")
    assert [b.property("checked") for b in boxes] == [True, False, False, False]
    assert warnings == []


# "Check now"


def resync_lines():
    return [journal_line("Deleting the saved application sync status ...", "c1", NOW - 180)]


def test_check_now_waits_for_the_confirmation_and_restarts_with_resync(app, home, tmp_path):
    confdir = service_home(home)
    system = FakeSystem()
    controller = ready_controller(home, tmp_path, system, confdir)

    controller.requestFullCheck(str(confdir))

    assert controller.resyncAccountName == "x"
    assert controller.resyncFullCheck is True
    assert system.changes() == []
    assert controller.fullScan["editable"] is False

    controller.confirmResync()
    pump(controller, lambda: not controller._action_jobs)

    assert system.changes()[-1] == ["systemctl", "--user", "restart", SERVICE]
    cat = [c for c in system.calls if c[:3] == ["systemctl", "--user", "cat"]]
    assert cat, "the resync reads ExecStart for the drop-in"
    assert controller.resyncFullCheck is False
    assert not (home / ".config" / "systemd" / "user" / f"{SERVICE}.d" / "zz-skyhus-resync.conf").exists()


def test_cancel_check_now_changes_nothing(app, home, tmp_path):
    confdir = service_home(home)
    system = FakeSystem()
    controller = ready_controller(home, tmp_path, system, confdir)

    controller.requestFullCheck(str(confdir))
    controller.cancelResync()

    assert controller.resyncAccountName == ""
    assert controller.resyncFullCheck is False
    assert system.changes() == []


def test_no_check_now_while_busy(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(), confdir)
    controller._model.set_busy(str(confdir), True)

    controller.requestFullCheck(str(confdir))

    assert controller.resyncAccountName == ""


def test_card_shows_a_running_resync(app, home, tmp_path):
    confdir = service_home(home)
    controller = ready_controller(home, tmp_path, FakeSystem(resync_lines()), confdir)

    assert controller.fullScan["detail"].startswith("Resync running now · started today at ")


def test_check_now_confirmation_renders_without_warnings(load, home):
    confdir = service_home(home)
    engine, controller, warnings = load(home, run=FakeSystem())
    root = engine.rootObjects()[0]
    controller.openActivity(str(confdir))
    pump(controller, lambda: controller.activityState == "ready")

    controller.requestFullCheck(str(confdir))
    QtGui.QGuiApplication.instance().processEvents()

    sheet = root.findChild(QObject, "confirmResync")
    assert sheet.property("visible") is True
    assert sheet.property("title") == "Check now"
    assert root.findChild(QObject, "confirmResyncButton").property("text") == "Check now"
    assert warnings == []
