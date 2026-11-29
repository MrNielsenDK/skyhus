# Full check frequency per account

Version: 0.15.0
Status: developed
Created: 2026-11-29

## Problem

In `--monitor` mode, the client does a full scan of the online data every `monitor_interval` × `monitor_fullscan_frequency` seconds. The default values are 300 × 12, thus the scan runs 1 time each hour.

A full scan gets the metadata of **all** items in the drive. A `sync_list` does not make the scan smaller: the client gets all items and then removes the items that the rules do not include. On a large drive, the scan uses much CPU time, and the user cannot see it.

Measured on 2026-11-29 (Framework 13 Pro, onedrive v2.5.10):

| Account | Online items | Synced locally | Full scan duration |
|---|---|---|---|
| Private (`onedrive-privat`, 18 folders in `sync_list`) | 80,195 | 4.5 GB, approximately 5,200 folders | 13–14 min, approximately each 70 min |
| Work (`onedrive`) | approximately 2,840 | approximately 600 folders | approximately 1 min |

The private account was in a full scan for approximately 20 % of the time. It used 32 min of CPU time in 1 h 40 min, and it used more battery power than all other processes. The normal syncs each 5 minutes took 3–6 s.

The user thought that the sync did not complete. Skyhus did not show the full scan.

These are the journal lines of a full scan (the strings are in `/usr/bin/onedrive` 2.5.10):

| Line | Meaning |
|---|---|
| `Performing a full scan of online data to ensure consistent local state` | The full scan starts. |
| `Processing <N> applicable JSON items received from Microsoft OneDrive` | The number of online items. The line also comes in normal syncs. |
| `Sync with Microsoft OneDrive is complete` | The full scan ends (the same PID). |
| `Sync with Microsoft OneDrive has completed, however there are items that failed to sync` | The full scan ends with failed items (the same PID). |
| `Deleting the saved application sync status ...` | A resync starts. A resync also gets all items, thus it is also a full check. |

## What the full scan does and does not do

When `monitor_fullscan_frequency = "0"`, these functions continue:
- **Online changes:** each sync uses the `/delta` API. It gives all changes after the last token, also changes when the computer was off or asleep.
- **Local changes:** inotify tells the client about them, and each sync also scans the local folder ("Scanning the local file system … for new data to upload").
- **Start:** each start of the service does the full local check.

The full scan is a safety net for rare problems: `/delta` does not give an item, or inotify does not see a local change. Then a file can be different on the computer and on OneDrive until the next full check. The full scan does not delete files and does not keep files safe. Thus, when the scan is off, the client does not delete more. The recycle bin and the version history on OneDrive continue to work.

## Solution

The account page has the new card "Full check" between "Service" and "Activity". The UI calls the full scan a "full check".

**The row "Full check".** The value shows the setting: "Every hour", "Every day", "Every week", "Off", or for another value, for example, "Every 2 h". The detail line shows the status from the journal (the card "Activity" reads it, feature 0019):
- During a full scan: "Running now · started today at 19:21 · 14 min". A scan is running when its start has no end line from the same PID, no line from a different PID of the client comes after it, and the state of the service is "Running" or "Resyncing". During a resync, the text starts with "Resync running now".
- After a full scan: "Last check: today at 19:35 · took 14 min · 80,195 items". When there were more full scans in the 24 hours, the text adds "· 17 in 24 h". After a resync, the text starts with "Last check (resync)".
- No full scan in the 24 hours: "No full check in the last 24 hours". When the setting is "Off": "Normal syncs continue every 5 min".

The button "Change …" opens the sheet "Full check".

**The row "Check now".** The button "Check now …" starts 1 full check now. The client has no command or signal for 1 full scan in a running service, and a restart does not do a full scan. Thus "Check now" restarts the service 1 time with `--resync --resync-auth`, with the drop-in of feature 0004. A resync gets all items from OneDrive and compares them with the computer, as the full scan does.
- The button opens the confirmation of "Restart with resync" with the title "Check now" and a text about the full check. Nothing happens before "Check now" in the sheet.
- After the confirmation, the action is the same as "Restart with resync": the card "Service" shows the progress (feature 0009), and "Stop resync" stops it (feature 0010). After the resync, the service runs as before, without the drop-in.
- The button has the same conditions as "Change …". It also starts a stopped service.

A second solution was not chosen: a temporary drop-in with `--monitor-fullscan-frequency 1`. It needs 2 restarts, and if Skyhus closes before the second restart, the client does a full scan in each sync.

**The hint.** When the last full scan took 2 min or more, and the setting is more frequent than 1 time each day, the card shows a second row: "The last full check took 14 min. A daily check uses less power."

**The sheet "Full check".** The sheet explains what the full check does, and it has 4 choices with a check box each:

| Choice | `monitor_fullscan_frequency` |
|---|---|
| Every hour (default) | 3600 / `monitor_interval`, thus 12 |
| Every day | 86400 / `monitor_interval`, thus 288 |
| Every week | 604800 / `monitor_interval`, thus 2016 |
| Off | 0 |

Skyhus calculates the value from the `monitor_interval` of the account (default 300, minimum 300, as in the client). The division rounds to the nearest integer, and the minimum is 1. When the config has a value that is not 1 of the 4, no check box is set, and the sheet shows "Now: every 2 h".

"Save" does these steps:
1. Write `monitor_fullscan_frequency = "<N>"` in the `config` of the account. Skyhus changes only this line, as `write_sync_root_files()` does. When there is no line and the value is the default value 12, the file does not change.
2. When the service is "Running" or "Starting", restart it with the "Restart" action of feature 0004. The client reads the config only when it starts. The restart is a critical action (feature 0008).
3. When the service does not run, Skyhus does not start it. The new value applies at the next start.

The button "Change …" and "Save" are disabled while the service is busy, during "Resyncing", and when the account has no service. A change of `monitor_fullscan_frequency` does not make the client ask for `--resync`.

## Scope

- No reminder when the full check is off for 30 days. The card "Activity" keeps only 24 hours.
- Skyhus does not read `--monitor-fullscan-frequency` or `--monitor-interval` in `ExecStart`. Skyhus does not write these options.
- No change to `monitor_interval`.
- No change to the tray icon or the card "Activity".

## Plan

1. `skyhus/config.py` — a general `write_config_value(confdir, key, value, default)`. `write_sync_root_files()` uses it.
2. `skyhus/fullscan.py` (new, no Qt) — the choices, `read_setting()`, `frequency_for()`, `setting_label()`, `write_frequency()`, `status_text()` and `hint_text()`.
3. `skyhus/activity.py` — `Event.pid`, `Event.count`, the kinds `FULL_SCAN_STARTED`, `ITEMS` and `SYNC_ENDED`. `SYNCED` gets the PID. `Activity.full_scans()` gives the full scans with start, end and the number of items, and `Activity.running_full_scan()`.
4. `skyhus/viewmodels.py` — the properties `fullScan` (for the card), `fullScanSheet` (for the sheet) and `resyncFullCheck`, and the slots `openFullScan`, `chooseFullScan`, `saveFullScan`, `closeFullScan` and `requestFullCheck`.
5. `skyhus/qml/AccountPage.qml` — the card "Full check" with the rows "Full check", "Check now" and the hint. `skyhus/qml/sheets/FullScanSheet.qml` (new), in `Main.qml`. `ConfirmResyncSheet.qml` shows the texts of "Check now" when `resyncFullCheck` is true.
6. `README.md`, `CHANGELOG.md` (`[0.15.0]`, `### Added`), `version` 0.15.0.

## Tests

- `fullscan`: the 4 choices with `monitor_interval` 300 and 600; a value that is not 1 of the 4; no line gives "Every hour"; a value below 300 for `monitor_interval` counts as 300.
- `write_frequency`: changes the line in place, adds a line, does not add the default value, keeps the comments.
- `activity.parse`: a full scan with start, items and end gives 1 full scan with the duration and the number of items. An end with failed items also ends it. A start without end is running. A start without end, then a line of a different PID, is not running and is not in the list. The `Processing` line of a normal sync does not count.
- `Activity.full_scans()` with a scan that starts in 1 read and ends in the next read.
- `status_text` and `hint_text` for running, finished, none, "Off", and a short scan (no hint).
- Controller: "Save" with "Every day" writes 288 and restarts a running service. A stopped service is not started. The button is disabled during "Resyncing". The sheet shows the current choice.
- `activity.parse`: the line `Deleting the saved application sync status` starts a full check with `resync`.
- "Check now": waits for the confirmation, then restarts with the resync drop-in and removes it. "Cancel" changes nothing. No request while the service is busy. The card shows "Resync running now".
- QML: the card, the sheet and the confirmation of "Check now" load without warnings.

## Verification

```bash
python3 -m pytest
python3 -m skyhus.app --safe
```

Manual in safe mode, on the user's machine: the account "privat" shows "Off" and "Normal syncs continue every 5 min" (the manual change of 2026-11-29). The account "OneDrive" shows "Every hour" and its last full check. "Save" in safe mode changes nothing.

## Open questions

1. Must Skyhus remind the user when the full check is off and no full check ran in 30 days? This needs a record of the last full check outside the journal window of 24 hours.
