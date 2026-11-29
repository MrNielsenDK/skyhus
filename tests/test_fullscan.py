"""The full check: the setting, the journal lines and the texts (feature 0022)."""

from datetime import datetime

import pytest

from skyhus import activity, fullscan
from skyhus.activity import Activity, FullScan, parse
from skyhus.config import write_config_value, write_sync_root_files
from skyhus.journal import Entry

from conftest import make_account_dir

T0 = datetime(2026, 11, 29, 19, 21, 45).timestamp()
NOW = datetime(2026, 11, 29, 19, 40, 0)
START = "Performing a full scan of online data to ensure consistent local state"
ITEMS = "Processing 80195 applicable JSON items received from Microsoft OneDrive ....."
DONE = "Sync with Microsoft OneDrive is complete"
DONE_FAILED = "Sync with Microsoft OneDrive has completed, however there are items that failed to sync"


def entry(message, when, pid="100"):
    return Entry("onedrive", pid, message, when)


def scans_of(entries, now=None):
    log = Activity()
    log.add(parse(entries), now=now or entries[-1].timestamp)
    return log


# The setting


@pytest.mark.parametrize("value, choice, label", [
    ("12", fullscan.HOURLY, "Every hour"),
    ("288", fullscan.DAILY, "Every day"),
    ("2016", fullscan.WEEKLY, "Every week"),
    ("0", fullscan.OFF, "Off"),
    ("24", fullscan.CUSTOM, "Every 2 h"),
    ("576", fullscan.CUSTOM, "Every 2 days"),
    ("6", fullscan.CUSTOM, "Every 30 min"),
])
def test_values_with_the_default_interval(home, value, choice, label):
    confdir = make_account_dir(home, "onedrive-x", config=f'monitor_fullscan_frequency = "{value}"\n')

    setting = fullscan.read_setting(confdir)

    assert setting.choice == choice
    assert setting.label == label


def test_no_line_is_the_client_default(home):
    setting = fullscan.read_setting(make_account_dir(home, "onedrive-x", config='sync_dir = "~/X"\n'))

    assert (setting.interval, setting.frequency, setting.choice) == (300, 12, fullscan.HOURLY)


def test_a_commented_line_does_not_count(home):
    confdir = make_account_dir(home, "onedrive-x", config='# monitor_fullscan_frequency = "0"\n')

    assert fullscan.read_setting(confdir).choice == fullscan.HOURLY


def test_choices_use_the_interval_of_the_account(home):
    confdir = make_account_dir(home, "onedrive-x", config='monitor_interval = "600"\nmonitor_fullscan_frequency = "6"\n')

    setting = fullscan.read_setting(confdir)

    assert setting.choice == fullscan.HOURLY
    assert [fullscan.frequency_for(c.key, 600) for c in fullscan.CHOICES] == [6, 144, 1008, 0]


def test_an_interval_below_the_minimum_counts_as_300(home):
    confdir = make_account_dir(home, "onedrive-x", config='monitor_interval = "60"\n')

    assert fullscan.read_setting(confdir).interval == 300
    assert fullscan.frequency_for(fullscan.DAILY, 60) == 288


def test_a_bad_value_is_the_default(home):
    confdir = make_account_dir(home, "onedrive-x", config='monitor_fullscan_frequency = "often"\n')

    assert fullscan.read_setting(confdir).frequency == 12


# Write the setting


def test_write_adds_a_line_and_keeps_the_comments(home):
    config = '# My config\nsync_dir = "~/X"\n# monitor_fullscan_frequency = "1"\n'
    confdir = make_account_dir(home, "onedrive-x", config=config)

    fullscan.write_frequency(confdir, 288)

    assert (confdir / "config").read_text() == config + 'monitor_fullscan_frequency = "288"\n'


def test_write_changes_the_line_in_place(home):
    confdir = make_account_dir(home, "onedrive-x", config=(
        'sync_dir = "~/X"\n# Off - 2026-11-29\nmonitor_fullscan_frequency = "0"\nskip_dotfiles = "true"\n'))

    fullscan.write_frequency(confdir, 12)

    assert (confdir / "config").read_text() == (
        'sync_dir = "~/X"\n# Off - 2026-11-29\nmonitor_fullscan_frequency = "12"\nskip_dotfiles = "true"\n')


def test_write_does_not_add_the_default_value(home):
    confdir = make_account_dir(home, "onedrive-x", config='sync_dir = "~/X"\n')

    fullscan.write_frequency(confdir, 12)

    assert (confdir / "config").read_text() == 'sync_dir = "~/X"\n'


def test_the_general_writer_keeps_the_sync_root_files_behavior(home):
    confdir = make_account_dir(home, "onedrive-x", config='sync_dir = "~/X"')

    write_sync_root_files(confdir, False)
    assert (confdir / "config").read_text() == 'sync_dir = "~/X"'
    write_config_value(confdir, "monitor_interval", "600")
    assert (confdir / "config").read_text() == 'sync_dir = "~/X"\nmonitor_interval = "600"\n'


# The journal lines


def test_a_full_scan_has_start_end_and_items():
    log = scans_of([entry(START, T0), entry(ITEMS, T0 + 826), entry(DONE, T0 + 833)])

    assert log.full_scans() == [FullScan(T0, T0 + 833, 80195, "100")]
    assert log.full_scans()[0].duration == 833
    assert log.running_full_scan() is None


def test_an_end_with_failed_items_also_ends_the_scan():
    log = scans_of([entry(START, T0), entry(DONE_FAILED, T0 + 60)])

    assert [s.finished for s in log.full_scans()] == [T0 + 60]


def test_a_start_without_end_is_running():
    log = scans_of([entry(DONE, T0 - 300), entry(START, T0), entry(ITEMS, T0 + 10)])

    assert log.full_scans() == []
    assert log.running_full_scan() == FullScan(T0, None, 80195, "100")


def test_a_new_process_ends_a_scan_that_did_not_finish():
    log = scans_of([entry(START, T0), entry(DONE, T0 + 600, pid="200")])

    assert log.full_scans() == []
    assert log.running_full_scan() is None


def test_items_of_a_normal_sync_do_not_count():
    log = scans_of([entry("Processing 3 applicable JSON items received from Microsoft OneDrive", T0),
                    entry(DONE, T0 + 2)])

    assert log.full_scans() == []
    assert [e.kind for e in parse([entry(ITEMS, T0)])] == [activity.ITEMS]


def test_a_scan_over_2_reads_is_paired():
    log = Activity()
    log.add(parse([entry(START, T0)]), now=T0)
    assert log.running_full_scan() is not None

    log.add(parse([entry(ITEMS, T0 + 826), entry(DONE, T0 + 833)]), now=T0 + 833)

    assert [s.items for s in log.full_scans()] == [80195]
    assert log.running_full_scan() is None


def test_synced_events_still_count_for_the_summary():
    log = scans_of([entry(START, T0), entry(DONE, T0 + 60)])

    assert log.summary(datetime.fromtimestamp(T0 + 120)).startswith("Last sync: today at 19:22")


# The texts


def setting(frequency, interval=300):
    return fullscan.Setting(interval, frequency)


def test_status_while_running():
    running = FullScan(T0, pid="100")

    text = fullscan.status_text(setting(12), [], running, NOW)

    assert text == "Running now · started today at 19:21 · 18 min"


def test_status_after_scans():
    finished = [FullScan(T0 - 4200, T0 - 4140), FullScan(T0, T0 + 826, 80195)]

    text = fullscan.status_text(setting(12), finished, None, NOW)

    assert text == "Last check: today at 19:35 · took 13 min · 80,195 items · 2 in 24 h"


def test_status_without_scans():
    assert fullscan.status_text(setting(12), [], None, NOW) == "No full check in the last 24 hours"
    assert fullscan.status_text(setting(0), [], None, NOW) == "Normal syncs continue every 5 min"


def test_hint_for_a_long_hourly_scan():
    long_scan = [FullScan(T0, T0 + 826)]

    assert fullscan.hint_text(setting(12), long_scan) == (
        "The last full check took 13 min. A daily check uses less power.")
    assert fullscan.hint_text(setting(24), long_scan) != ""


@pytest.mark.parametrize("frequency, scans", [
    (12, [FullScan(T0, T0 + 60)]),
    (288, [FullScan(T0, T0 + 826)]),
    (0, [FullScan(T0, T0 + 826)]),
    (12, []),
])
def test_no_hint(frequency, scans):
    assert fullscan.hint_text(setting(frequency), scans) == ""


# "Check now" is a resync. Its first line starts the full check.

RESYNC = "Deleting the saved application sync status ..."


def test_a_resync_is_a_full_check():
    log = scans_of([entry(RESYNC, T0), entry(ITEMS, T0 + 500), entry(DONE, T0 + 510)])

    assert log.full_scans() == [FullScan(T0, T0 + 510, 80195, "100", resync=True)]


def test_status_texts_for_a_resync():
    assert fullscan.status_text(setting(0), [], FullScan(T0, resync=True), NOW).startswith(
        "Resync running now · started today at 19:21")
    assert fullscan.status_text(setting(0), [FullScan(T0, T0 + 600, resync=True)], None, NOW) == (
        "Last check (resync): today at 19:31 · took 10 min")
