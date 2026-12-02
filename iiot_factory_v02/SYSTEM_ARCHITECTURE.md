# Architecture

Revised user-approved requirements supersede the original Panda3D, 36 × 20 m layout and separate IN/OUT cells. Floor coordinates X/Y in metres, Z up; north process cells Lithography, Plasma etching, CVD deposition, CMP polishing; south stockers. Stocker → process 1 → process 2 → process 3 → process 4 → stocker. Carriers finish in stocker storage, not an exit conveyor. The initial 20 carriers are finite; new inventory is generated at reset. Three 30-minute seed tests completed 3–4 carriers.

```
Browser (native WebGL, local assets)
   ↑ snapshots via WebSocket / ↓ controls
FastAPI + fixed-tick Python engine (50 Hz)
   ↓ ordered events + 10 Hz full sampled state
Simulation SQLite journal → local TCP JSONL → edge SQLite transaction
   ↓                                      ↓
replay unacknowledged records          alarms, production, historical batches
                                          ↓
                                  SQLite MQTT outbox + latest-only live map
                                          ↓
                                   MQTT 5 broker (optional)
                                          ↓
                              future cloud ingestion + dashboard
```

The simulation is sole authority for motion and carrier ownership. Browser interpolation is presentation only. TCP ACK occurs after SQLite commits raw event, edge state, classification and outbox atomically. Duplicate run/seq input is ignored. Gaps generate a diagnostic; full checkpoint negotiation and authoritative snapshot reconciliation are not implemented. The simulation journal writer runs asynchronously; events in RAM before writer commit may be lost on abrupt crash. Network processing is separate from tick; bounded in-memory journal queue can pause simulation when full rather than dropping. Historical telemetry batches are persisted in run_state before publication; the last partial batch is flushed at a run boundary (not on abrupt interruption). The publisher prioritizes critical messages and uses broker ACK, not application commit. QoS 0 is coalesced, not guaranteed. Stable message IDs allow deduplication downstream.

Faults are explicit events. Transfer expectations contain provider, consumer, carrier, deadline and required condition. A resultant requires a matching explicit block event and active fault evidence; otherwise unresolved. Consumer-self faults remain ACTUAL. Root and resultant conditions clear independently. Data-quality stale events suspend relevant deadlines. No inferred causal relationship is created from coincident faults alone. The physical adapter has no command path and is intentionally not wired to material transfers yet.

Source files: `simulation.py` model, `telemetry.py` sampled state, `factory_simulation.py` runtime/web server, `transport.py` local journal/client, `edge_processor.py` processing/server/publisher, `adapters/physical.py` optional input, `web/` procedural GPU renderer and controls. Runtime settings in `config/`.

## v0.2 changes
The browser uses locally bundled Three.js r187 and `web/models.js`; no CDN. The Python loop uses arc-length circular corners, and AGVs rotate at bounded speed before entering/leaving service spurs. Geometry batching merges rigid meshes by material while preserving pivot groups. `adapters/controller.py` stages read-only lithography source selection; live/replay block virtual transfers pending commissioning and propagate observed events with source/quality. Other equipment remains simulated. Historical telemetry samples may contain mixed per-asset source and quality. Edge live envelopes use the asset-level source/quality override where present. The communication, journal and outbox contracts otherwise remain compatible with 0.1.
