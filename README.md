# Semiconductor Fab | IIoT Digital Twin

## Project summary

Semiconductor manufacturing involves interconnected process tools, material handling equipment and production workflows. A single equipment failure can generate multiple downstream alarms, making it difficult to identify the originating fault and understand production impact. This project demonstrates a low-cost, modular Industrial Internet of Things (IIoT) testbed for equipment monitoring, causal alarm correlation, material tracking and resilient data integration. A continuously operating semiconductor factory simulation generates equipment and production data. An edge gateway classifies faults, aggregates telemetry and buffers reliable events; MQTT distributes live information independently of cloud storage. An optional Azure service archives selected records in PostgreSQL, while a browser dashboard presents live and historical information. The system supports controlled fault injection and communication recovery experiments without requiring physical manufacturing equipment. It complements rather than replaces existing industrial MES, FDC or equipment-control systems. This academic prototype does not claim production-fab qualification or measured superiority over commercial systems.

## System overview

```mermaid
flowchart LR
  S[1 · Factory simulation] -->|TCP / JSON · 8765| E[2 · Edge gateway]
  E -->|MQTT 5 · 1883| M[3 · Mosquitto broker]
  M --> C[4 · Historical collector]
  C -->|HTTPS · 443| A[Azure: Caddy / FastAPI / PostgreSQL]
  M --> D[5 · Application backend]
  A -->|HTTPS history API| D
  D -->|HTTP / WebSocket · 8080| H[Browser HMI]
```

| Layer | Implementation |
|---|---|
| Physical / simulation | Python, Three.js; four process tools (lithography, plasma etching, CVD deposition, CMP polishing), four stockers, eight robots, eight conveyors, ten AGVs, four charging stations with twelve bays; continuous carrier replenishment |
| Edge | Python, TCP/JSON, SQLite, rule-based alarm correlation, aggregation, persistent outbox and active alarm snapshots |
| Network | Eclipse Mosquitto, MQTT 5, JSON, authenticated publish/subscribe; QoS 0 live and QoS 1 reliable events by default |
| Cloud | Independent collector, SQLite upload buffer, HTTPS, Azure Ubuntu, Caddy, FastAPI, PostgreSQL; ten-day retention |
| Application | Python, WebSocket, HTML/CSS/JavaScript; seven live/historical views, alarm alerts and independent system-error register |

Live monitoring continues without the cloud. Reliable queues are finite; recovery of every record is not guaranteed. The application is intended for monitoring; simulation fault controls are separate.

## How to run: local tutorial

### 1. Prerequisites

Install Git, Python 3.12 or 3.13 and a current WebGL-capable browser. Install Eclipse Mosquitto on the broker computer. Use a trusted private network. Node.js is needed only for frontend tests. Azure is optional.

### 2. Download

```sh
git clone https://github.com/trupalpatil-droid/semiconductor-fab-iiot-digital-twin.git
cd semiconductor-fab-iiot-digital-twin
```

Use an extracted repository folder instead if downloaded as ZIP. Run all commands below from the repository root. Use separate terminals for each service. Do not start a second broker or application on a port already occupied by another installation.

### 3A. macOS

Install Mosquitto with `brew install mosquitto` if using Homebrew. Install Python separately if needed. Then run:

```bash
bash macOS/setup.sh
bash macOS/broker_setup.sh
```

Broker setup is a one-time operation on the broker host. Choose distinct passwords for edge, storage, application and test. Skip this step if using an existing configured broker.

| Terminal | Command |
|---|---|
| 1 | `bash macOS/start_broker.sh` |
| 2 (optional cloud) | `bash macOS/start_collector.sh` |
| 3 | `bash macOS/start_edge.sh` |
| 4 | `bash macOS/start_dashboard.sh` |
| 5 | `bash macOS/start_simulation.sh` |
| 6 (optional monitor) | `bash macOS/start_monitor.sh` |

Start in order; enter the requested service password privately. Skip the collector until cloud setup is complete. See [macOS guide](macOS/README.md).

### 3B. Windows

Install Python with PATH or Python launcher enabled, and [Mosquitto for Windows](https://mosquitto.org/download/). Do not run the installed Mosquitto Windows service concurrently with the repository broker. In Command Prompt (not PowerShell), run:

```bat
Windows\setup.bat
Windows\broker_setup.bat
```

| Terminal | Command |
|---|---|
| 1 | `Windows\start_broker.bat` |
| 2 (optional cloud) | `Windows\start_collector.bat` |
| 3 | `Windows\start_edge.bat` |
| 4 | `Windows\start_dashboard.bat` |
| 5 | `Windows\start_simulation.bat` |
| 6 (optional monitor) | `Windows\start_monitor.bat` |

Use `cd /d "C:\path\to\repository"` in each new Command Prompt. Enter credentials privately. Skip the collector until cloud setup is complete. See [Windows guide](Windows/README.md).

### 4. Open the interfaces

- Factory simulation: <http://localhost:8000>
- Monitoring dashboard: <http://localhost:8080>

The dashboard should receive live equipment data, show subscribed MQTT status and synchronize current alarms. The cloud status can be unavailable or unconfigured in live-only mode. The simulation and edge must be on the same host by default.

### 5. Demonstrate fault detection

In the simulation Control center, select a simulated conveyor (e.g. `CONV-P-01`), choose motor failure and click **Inject fault**. Open Overview and Alarm Management in the dashboard. Expect an active equipment fault, a red thicker outline and an alarm alert. Dependent transfer alarms may appear if the fault blocks a transfer long enough. Use **Clear fault** or **Clear all faults** in the simulation to restore operation. The alert disappears after active alarms clear. The dashboard's **Reset System Errors** button only acknowledges recovered system errors; it does not clear manufacturing faults.

### 6. Optional: configure a remote broker or Azure history

For a remote broker, change `host` in `iiot_factory_v02/config/mqtt.json`, `IIoT_Layer4_Storage/collector/config/mqtt.json` and `IIoT_Layer5_Application/config/mqtt.json` on their respective hosts. Keep distinct MQTT client IDs for parallel instances. See [configuration](docs/CONFIGURATION.md).

To enable cloud history, provision a dedicated Ubuntu 24.04 Azure VM and follow the [Azure deployment guide](IIoT_Layer4_Storage/AZURE_DEPLOYMENT.md). Configure the collector's `config/cloud.json` with the HTTPS URL; configure application `config/history.json` with the same URL and `enabled: true`. Start the collector and application with their separate write/read tokens. No public database port is needed. In Historical Analytics, select a dataset, run, asset and UTC interval, click **Retrieve records**, choose a numeric trend metric and optionally click **Export displayed CSV**. The export contains only the displayed page.

### 7. Stop safely

Stop simulation first, allow reliable edge and collector queues to drain, then stop the remaining managed services in the order below. Skip services that were not started. These scripts target processes started by the corresponding repository launchers.

| Order | macOS | Windows Command Prompt |
|---|---|---|
| 1 | `bash macOS/stop_simulation.sh` | `Windows\stop_simulation.bat` |
| 2 | `bash macOS/stop_edge.sh` | `Windows\stop_edge.bat` |
| 3 | `bash macOS/stop_dashboard.sh` | `Windows\stop_dashboard.bat` |
| 4 | `bash macOS/stop_collector.sh` | `Windows\stop_collector.bat` |
| 5 | `bash macOS/stop_monitor.sh` | `Windows\stop_monitor.bat` |
| 6 | `bash macOS/stop_broker.sh` | `Windows\stop_broker.bat` |

If Azure is running, deallocate it in Azure Portal after successful upload. Disk and public IP charges may remain. Do not delete runtime databases during a normal shutdown.

## Expected output and sample data

| Demonstration | Expected result |
|---|---|
| Continuous simulation | AGVs transport carriers across four manufacturing stages; completed carriers are replenished |
| Overview | Live KPIs and 2D map; active alarm alert appears only when needed |
| Alarm management | Actual, resultant and unresolved classifications; incidents and separate communication errors |
| Broker recovery | Live subscription reconnects; authoritative active alarm snapshot synchronizes |
| Historical analytics (cloud enabled) | Stored records, asset-filtered numeric trends and CSV export |

### Reproducible offline example

The repository includes an eleven-event [fault replay fixture](iiot_factory_v02/fixtures/fault_scenario.jsonl) and a [physical sensor replay fixture](iiot_factory_v02/fixtures/physical_replay.jsonl). The following command replays the fault scenario through the edge classifier using an isolated in-memory database, with MQTT disabled. It does not modify the running system or contact Azure.

macOS:

```bash
.venv/bin/python sample_data/replay_fault_sample.py
```

Windows:

```bat
.venv\Scripts\python.exe sample_data\replay_fault_sample.py
```

The [sample output CSV](sample_data/fault_replay_results.csv) contains six lifecycle records generated by the actual classifier from the scripted fixture: two actual alarms and one resultant alarm, each opened and cleared. These are simulated replay results, not physical-fab measurements.

| Asset | Classification | Condition | Open (sim s) | Clear (sim s) |
|---|---|---|---:|---:|
| CONV-P-01 | ACTUAL | MOTOR_FAILURE | 82.4 | 96 |
| ROBOT-P-01 | RESULTANT | TRANSFER_TIMEOUT | 90 | 99 |
| STOCK-03 | ACTUAL | STORAGE_FAILURE | 91 | 101 |

The robot alarm shares the conveyor incident and identifies the conveyor alarm as its parent. See [sample data documentation](sample_data/README.md) for field descriptions and live-run export collection.

### Screenshots and live-run evidence

The following captures are from the running simulated factory and application on December 1, 2026. They are separate observations, not one synchronized benchmark. No physical-fab measurements are claimed.

**Factory simulation** — continuous virtual material handling at the displayed 10× speed; simulated equipment and control center.

![Running 3D simulation](docs/images/simulation.png)

**Live overview** — at simulation time 103:11:11, 501 completed carriers, 4.9 carriers per simulated hour (run average), 3.1% mean machine utilization, three carriers in progress and ten AGVs available.

![Overview dashboard](docs/images/overview.png)

**AGV tracking** — at 112:04:14 simulated time, 10/10 vehicles reporting; AGV-01 was parked with 100% battery and 614 reported deliveries. Vehicle deliveries are not completed wafer carriers.

![AGV tracking](docs/images/agv_tracking.png)

**Alarm correlation** — at 103:23:29 simulated time, three actual and two resultant active alarms, three active incidents and 75 observed cleared alarms. AGV-01 transfer timeout is attributed to ROBOT-P-01 gripper failure. Active alarms were synchronized.

![Alarm management](docs/images/alarm_management.png)

**Historical data** — the displayed page contains 200 alarm lifecycle records. The screenshot also shows a historical request timeout despite a connected cloud status; it demonstrates the query interface and previously displayed records, not proof of a successful fresh query.

![Historical analytics](docs/images/historical_analytics.png)

**Communication error register** — recorded and acknowledged historical API timeouts and a recovered Azure history API status error, separate from manufacturing faults.

![System communication errors](docs/images/system_recovery.png)

### Archived alarm sample

The [actual dashboard CSV export](sample_data/alarms.csv) contains 200 simulated alarm lifecycle rows across two run IDs and 26 assets, representing 100 distinct alarm IDs. There are 100 OPEN and 100 CLEAR rows; classification totals are 130 ACTUAL, 44 RESULTANT and 26 UNRESOLVED lifecycle rows (not unique fault counts). Recorded UTC timestamps span November 30, 2026 13:09:29 to December 2, 2026 01:00:27. The sample is a displayed page, not a complete run or a classification-accuracy benchmark. See [provenance](sample_data/live_run_notes.md).

## Repository layout

```text
iiot_factory_v02/             Simulation and edge gateway
IIoT_Layer3_MQTT/              Broker configuration and traffic tools
IIoT_Layer4_Storage/           Local collector and Ubuntu cloud service
IIoT_Layer5_Application/       Dashboard backend and frontend
macOS/                        macOS setup/start/stop scripts
Windows/                      Windows setup/start/stop scripts
scripts/                      Shared process supervision
sample_data/                  Reproducible example and export guide
tests/                       Frontend tests
docs/                        Deployment, security and validation notes
.github/workflows/            Automated checks
```

## Further documentation and validation

- [Configuration](docs/CONFIGURATION.md) · [Operations](docs/OPERATIONS.md) · [Security](SECURITY.md)
- [MQTT data dictionary](iiot_factory_v02/MQTT_DATA_DICTIONARY.md) · [Historical API contract](IIoT_Layer4_Storage/HISTORICAL_API_CONTRACT.md)
- [Validation and known limitations](docs/VALIDATION.md) · [Publishing](docs/GITHUB.md)

The consolidated source previously passed 47 Python regression tests and frontend behavior assertions in a Linux test environment. Native Windows/macOS launcher validation and full live cloud recovery testing remain separate deployment tasks. Physical integration is not commissioned. The source has no project-wide open-source license; third-party notices are preserved. Never commit credentials, live endpoints with secrets, private keys, runtime databases or personally identifying information.

## Live Project Demonstration

The following video demonstrates the end-to-end operation
of the Semiconductor Fab IIoT Digital Twin, including
factory simulation, edge intelligence, MQTT communication,
Azure cloud storage and real-time dashboard monitoring.

[Watch / Download Project Demonstration](https://github.com/trupalpatil-droid/semiconductor-fab-iiot-digital-twin/releases/tag/v1.0-demo)
