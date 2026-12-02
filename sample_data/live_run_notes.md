# Live-run evidence provenance

- Supplied dashboard export: `alarms.csv`, original headers and values unchanged.
- 200 lifecycle rows; 100 distinct alarm IDs; 26 assets; two simulation run IDs (56 and 144 rows).
- UTC record range: 2026-11-30T13:09:29.372832Z to 2026-12-02T01:00:27.851733Z.
- OPEN: 100; CLEAR: 100. Classification rows: ACTUAL 130, RESULTANT 44, UNRESOLVED 26. These count lifecycle rows, not independent faults.
- All rows identify source as simulated. The export is one displayed page, not the entire history. Exact export filter settings and capture time were not independently verified.
- The supplied simulation screenshot displays 10× speed; speed across the entire export interval is unknown. The screenshots represent different capture times and may represent different runs. No claim of uninterrupted wall-clock operation is made.
- Alarm screenshot shows robot gripper failures and dependent AGV transfer timeouts. The full fault-injection schedule is unavailable.
- No redactions were applied to the CSV; review the public-release material before committing. Internal run IDs are retained to preserve event relationships.
- Historical query screenshot includes a timeout; the displayed records may be from a previous successful query. No successful fresh-query or full recovery claim is inferred.
