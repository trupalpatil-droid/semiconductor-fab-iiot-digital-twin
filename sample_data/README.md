# Sample data

## Included and reproducible

- [`fault_replay_results.csv`](fault_replay_results.csv): six actual output rows from the edge classifier processing the bundled scripted simulation fixture. Not measured hardware or a live factory export.
- [`replay_fault_sample.py`](replay_fault_sample.py): repeatable generation in memory, no MQTT or cloud connection. Run from repository root after setup: `.venv/bin/python sample_data/replay_fault_sample.py` (macOS) or `.venv\Scripts\python.exe sample_data\replay_fault_sample.py` (Windows CMD).
- Original input: [`fault_scenario.jsonl`](../iiot_factory_v02/fixtures/fault_scenario.jsonl), 11 events. Additional input: [`physical_replay.jsonl`](../iiot_factory_v02/fixtures/physical_replay.jsonl), simulated sensor observations.

`record_sim_s` is simulated seconds; `record_utc` is the fixture's scripted wall timestamp, not a measured test date. `asset_id`, `alarm_id`, `incident_id`, `parent_alarm_id` and `root_cause_asset` identify alarm relationships. `classification`, `condition`, `lifecycle_action` and `status` describe the event. `duration_s` is simulated elapsed time on clearance; blank for open events. Floating-point values may contain rounding artifacts.

## Live-run CSV exports

Included: [alarms.csv](alarms.csv), an unmodified 200-row dashboard export. See [provenance](live_run_notes.md). Other exports below are optional extensions.

Open Historical Analytics in the running dashboard, confirm cloud connected, click Refresh runs & assets, select dataset and run, then select the asset if indicated. Set page size to 100 (200 if needed); use a narrow UTC interval that actually contains the events, or leave dates blank for the first query. Retrieve records, confirm nonempty results, then Export displayed CSV. Rename the file as indicated below. CSV headers are the dashboard's original display labels; preserve them. Export is the displayed page only, not all history.

| Destination filename | Dataset label | Run / asset filter | Desired evidence |
|---|---|---|---|
| production.csv | Production records | One run; All assets initially | 100 rows or available subset with completion/cycle or hourly records |
| agv_telemetry.csv | Equipment telemetry | Same run; AGV-01 | 100–200 sequential rows, battery and position/velocity when available |
| alarms.csv | Alarm lifecycle | Same run; All assets | Actual/resultant alarm open and clear events (if available) |
| system_errors.csv | System communication errors | All runs initially; APPLICATION if listed | Disconnect, recovery and acknowledgment records |
| incidents.csv (optional) | Incident records | Same run; All assets | Root/affected relationship lifecycle |

If no records appear, broaden date filters, select another run or check collector upload status. System records can have a different run or SYSTEM-UNASSIGNED. Do not fabricate rows or force a fault in an important ongoing test; use a separate demonstration if necessary. Ten-day retention applies. Review details and remove sensitive hostnames, IP addresses, tokens, personal names and other private data before publishing. If redacted, document what was removed. Avoid modifying measured values. Include the following provenance in a new `live_run_notes.md`: actual UTC capture interval, run ID (or consistent anonymized alias), simulation speed, asset filters, row counts, injected faults and any redaction. Do not call these samples full-run benchmarks.

The alarm export and offline replay sample are included. Production, AGV, system-error and incident CSV exports are optional supplementary evidence and are not included.
