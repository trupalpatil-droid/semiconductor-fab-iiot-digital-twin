# Historical REST interface — version 1 (Layer 4 implementation contract)

This contract is fixed for the existing Layer 5 application. Layer 4 owns ingestion, durable storage, indexing, retention and historical calculations. Layer 5 owns read-only presentation. Layer 5's live MQTT subscriber never depends on the database. The application HTTP backend proxies two endpoints; the storage server need not expose CORS. This document describes a future server, not an already implemented database.

Base URL in `config/history.json`: e.g. `http://192.168.1.130:8090`. The application adds `/api/v1/history/` to it. Optional `Authorization: Bearer <token>` is read from the `token_env` environment variable. Use HTTPS with a trusted certificate when appropriate. All endpoints are GET, return JSON, schema_version=1. Use UTF-8. Non-2xx responses and invalid schemas are displayed as unavailable; requests time out independently of live streaming. Keep each response under 8 MiB and no more than 1,000 rows. A reachable private LAN and compatible authentication are required.

## 1. List simulation runs

`GET /api/v1/history/runs?limit=100`

Response:

```json
{
  "schema_version": 1,
  "runs": [
    {"run_id": "factory-run-identifier", "started_utc": "2026-11-30T10:00:00Z", "ended_utc": null, "status": "STARTED"}
  ]
}
```

`run_id` is required and unique; `started_utc`, `ended_utc` and `status` are optional. Sort newest run first, cap to limit, return an empty array when no runs exist. Use original MQTT run IDs, not synthetic IDs. UTC wall timestamps must remain distinct from simulation seconds.

## 2. Query archived records

`GET /api/v1/history/query?dataset=telemetry&run_id=factory-run-identifier&asset_id=AGV-01&from_utc=2026-11-30T10%3A00%3A00Z&to_utc=2026-11-30T11%3A00%3A00Z&limit=200`

Parameters:

| Parameter | Requirement |
|---|---|
| dataset | Required enum, see table below |
| run_id | Optional exact run filter |
| asset_id | Optional exact asset identifier filter; dataset-specific owner/asset relationships may be supported with clear semantics |
| from_utc | Optional inclusive RFC3339 UTC time |
| to_utc | Optional exclusive RFC3339 UTC time |
| limit | 1–1000; default 200 |
| cursor | Optional opaque continuation token returned by previous page with the same filters |

Query in a stable deterministic order (time, message ID/sequence as tie-breaker). Reject incompatible cursors or malformed filters with an appropriate 4xx. Use parameterized queries. Do not silently replace missing values with zero. The application displays all returned columns; it automatically provides metric selection for numeric columns and draws charts when a timestamp or simulation time column is available. CSV exports the currently displayed page. `next_cursor` is null when the result is complete.

Example response (illustrative records, not actual measurements):

```json
{
  "schema_version": 1,
  "columns": [
    {"key":"timestamp_utc","label":"Timestamp (UTC)","type":"datetime"},
    {"key":"run_id","label":"Run ID","type":"string"},
    {"key":"asset_id","label":"Asset","type":"string"},
    {"key":"simulation_time_s","label":"Simulation time","type":"number","unit":"s"},
    {"key":"battery_percent","label":"Battery","type":"number","unit":"%"}
  ],
  "rows": [
    {"timestamp_utc":"2026-11-30T10:00:10Z","run_id":"factory-run-identifier","asset_id":"AGV-01","simulation_time_s":100,"battery_percent":87.2},
    {"timestamp_utc":"2026-11-30T10:00:11Z","run_id":"factory-run-identifier","asset_id":"AGV-01","simulation_time_s":110,"battery_percent":87.1}
  ],
  "next_cursor": null
}
```

Column keys must be unique. Each column requires `key` and `label` strings. Types: `number`, `string`, `boolean`, `datetime` (or `timestamp` as synonym), `json`. Units optional. Use JSON numbers for numeric values, `null` for missing data, JSON primitives/objects for nonnumeric data. `timestamp_utc` with `type:datetime` is recommended for all datasets; if absent, `simulation_time_s` or `sim_s` numeric supports the simulation-time chart. Label relative/synthetic signals honestly. Flatten useful scalar fields for charting (e.g. `position_x_m`, `joint_1_deg`, `battery_percent`). Empty results return the same schema with `rows:[]`. Don't require additional application parameters.

## Dataset names (exact lowercase strings)

| Dataset | Recommended historical records |
|---|---|
| telemetry | Equipment/carrier telemetry, source and quality, per-asset scalar measurements |
| production | Carrier completion and process events, hourly/daily summaries, cycle time and counters; distinguish sim vs UTC hours |
| alarms | Actual/resultant/unresolved/data-quality open/clear records, classification, parent/root, incident, onset/clear, duration |
| incidents | Incident relationships and lifecycle, root and affected assets |
| carriers | Arrival, movement, ownership, processing, completion, retirement, carrier and owner |
| transfers | Transfer identifiers, equipment, carrier, status and timestamps |
| sensor_events | Sensor transitions and physical/replay quality, asset and signal |
| kpis | Factory and equipment statistics with units and denominators |
| charging | Charge/occupancy sessions, station/bay, AGV, duration, starting/ending battery |

Each dataset may choose its columns dynamically based on query/asset type. Include useful identifiers, UTC timestamp and simulation time where available. Record datasets must be backed by actual received information, not fabricated values. If a dataset has not been ingested or the requested period is unavailable, return empty records or a clear 503 rather than invent history. Deduplicate original MQTT message_id and history sample `(run_id,sequence,asset_id)` identities as appropriate. The storage ingestion service must subscribe independently to MQTT; broker acknowledgements are not database-commit guarantees. Historical durability and receipt acknowledgements will be designed with Layer 4. This contract does not require the application to subscribe to historical batches.

## Acceptance tests for Layer 4

- With Layer 5 source unchanged, set history enabled and base URL, restart it, retrieve runs, filter records, select metric, navigate the next page, and export CSV.
- Stop storage service while MQTT remains available; live views continue, historical requests return clear errors.
- Verify UTC and sim-time semantics, retained records across restarts, deduplication, alarms and completed carriers.
- Verify bounded response size, deterministic pagination and optional token authentication.
