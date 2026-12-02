# MQTT contract v1

Prefix `iiot/factory01` is configurable. JSON UTF-8. Reliable messages have schema_version, message_id, factory_id, run_id, sequence, timestamp_utc, simulation_time_s, asset_id, source, quality, data. Live per-asset messages carry the same identity except factory_id is implicit in topic. A batch holds original sample sequence/time/UTC/source/quality. IDs are scoped by run; deduplicate by message_id, or `(run_id, sequence)` for raw samples. Sequence numbers are shared across events and telemetry; gaps on a filtered topic are normal. Arrival order can differ from simulation order due to publishing priority. UTC is wall time; sim_s resets per run. All sample rates in simulation time, accelerated playback increases wall-time load.

| Topic suffix | Payload | Default QoS | Retained |
|---|---|---:|---|
| telemetry/agv/{id} | latest vehicle sample | 0 | no |
| telemetry/robot/{id} | latest robot sample | 0 | no |
| telemetry/conveyor/{id} | latest belt sample | 0 | no |
| telemetry/process/{id} | latest process sample | 0 | no |
| telemetry/stocker/{id} | latest stocker sample | 0 | no |
| telemetry/charging/{bay} | latest charging bay sample | 0 | no |
| telemetry/carrier/{id} | latest carrier sample | 0 | no |
| history/telemetry | 10 full factory samples | 1 | no |
| events/sensor,transfer,production,equipment,fault | original event envelope | 1 | no |
| alarms/actual,resultant,unresolved,data_quality | lifecycle alarm record | 1 configurable 2 | no |
| incidents/opened,updated,closed | incident IDs and related alarms or reason | 1 | no |
| production/realtime | current run/cumulative completion + counters | 1 | yes |
| production/hourly | UTC hour and total completions in that hour (as of event) | 1 | no |
| production/daily | UTC day and total completions in that day (as of event) | 1 | no |
| kpi/factory | 60-s production and selected equipment metrics | 1 | no |
| system/heartbeat | run counters | 1 | yes |
| system/run | started/ended, run boundary data | 1 | yes |
| system/data_gap | expected and received sequence | 1 | no |
| system/connection | online boolean; MQTT last will | 1 | yes |

No shift records yet; derive them in cloud from completion events and configured timezone/shift definition. Hour/day are wall-clock UTC, not accelerated simulated hours. `production_complete` counts a carrier once when it reaches final stocker after process four. `delivery_complete` counts AGV deliveries separately. `run_end` includes interrupted carrier IDs.

## Asset samples

All have `asset_id`, `type`, `fault_code`, `fault_active`.
- AGV: position_m (XYZ), heading_deg, velocity_mps, acceleration_mps2, distance_m, battery_percent, state, destination (kind/index tuple), carrier_id, wait_reason, deliveries, operating_s, idle_s.
- Robot: joint_deg (six values), tool_position_m, gripper_closed, transfer_id, cycles, state. Joint velocities and true wrist orientation are not yet published.
- Conveyor: belt_running, belt_speed_mps, entry_sensor, pickup_sensor, carriers_transported, transfer_id. Binary sensor changes also emitted independently as events.
- Process: state, slots (carrier IDs/null), reservation, received, dispatched, processed, operating_s, idle_s, blocked_s, downtime_s, remaining_s, utilization (0–1), progress (0–1), synthetic_process_signals (illustrative, relative unless unit in name).
- Stocker: same common counters/slots plus capacity, occupied, available.
- Charging bay: station, occupied, agv_id, battery_percent. Fault is inherited from station.
- Carrier: position_m, owner (unique asset ID), stage 0–4 for completed process steps and 5 for stored finished carrier, status RAW/WIP/COMPLETE, created_s, completed_s. Ownership history reconstructed from events.
- Factory sample: assets array (66 entries at default inventory), production counters (completed, deliveries, session_completed, wip, raw, inventory), active transfers.

## Events and alarms

Raw envelope: `v,run_id,seq,sim_s,utc,asset,event,source,quality,carrier,transfer,data`. Events: run_start, run_end, heartbeat, telemetry, carrier_released, transfer_expected, transfer_blocked, transfer_unblocked, ownership, belt_start, at_pickup, carrier_lift, carrier_release, transfer_complete, process_start, process_complete, production_complete, delivery_complete, sensor_change, fault_on, fault_off; edge accepts telemetry_stale/fresh and transfer_cancelled for replay/integration. Transfer-specific consumer expectations can use `-AGV` suffix. Alarm records contain alarm_id, incident_id, parent_alarm_id, root_cause_asset, asset_id, classification, condition, carrier_id, transfer_id, onset_s/utc, clearance_s/utc, duration_s, source, evidence_seq, status, severity, lifecycle_action, and optional required_provider/block_evidence_seq/clear_reason. Raw event tables and classified alarm history are separately exportable.

## v0.2 physical observation
`physical_telemetry` events are forwarded on `events/equipment`, carrying canonical observed signals, source sequence and optional source timestamp. They have `source=physical` or `replay`. `source_changed` reports observation and ownership hold. Stale/fresh and fault edges retain their existing lifecycle semantics. Mixed-source sampled telemetry has per-asset `source`, `quality`, and `observed_signals` for CONV-P-01 and ROBOT-P-01. Missing physical fields are null, not fabricated measurements. Virtual carrier transfer is held in observation mode pending commissioning. Incoming subscriber is separate from the edge publisher.
