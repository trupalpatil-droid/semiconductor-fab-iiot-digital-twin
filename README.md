# Semiconductor Fab | IIoT Digital Twin

A five-layer industrial monitoring testbed for continuous semiconductor manufacturing simulation, edge analytics, MQTT distribution, cloud history and a browser-based HMI. This academic prototype is not intended to control a production fab.

## Architecture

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

The simulation contains four process tools (lithography, plasma etching, CVD deposition and CMP polishing), four stockers, eight robots, eight conveyors, ten AGVs and four charging stations with twelve bays. Continuous mode replenishes carriers and does not automatically reset. The edge classifies alarms, correlates incidents, aggregates telemetry and buffers reliable messages. Live monitoring and historical ingestion are independent MQTT consumers. The application displays seven views, active alarm alerts, system communication errors and a reset action that acknowledges recovered system errors without clearing equipment faults or deleting audit records.

## Getting started

| Operating system | Guide | Setup command (from repository root) |
|---|---|---|
| macOS | [macOS deployment](macOS/README.md) | `bash macOS/setup.sh` |
| Windows | [Windows deployment](Windows/README.md) | `Windows\setup.bat` (Command Prompt) |

Install Python 3.12 or 3.13 and a current WebGL-capable browser. If hosting the broker, install Eclipse Mosquitto separately; it is not bundled. Use the platform's root scripts for a complete installation. Each command starts one service in its own terminal. The same source code is shared across platforms; the independent launchers use a repository-local virtual environment. Azure is optional for live monitoring, and its server runs on Ubuntu, not on the desktop OS.

## Repository layout

```
iiot_factory_v02/             Simulation and edge gateway
IIoT_Layer3_MQTT/              Broker configuration and traffic tools
IIoT_Layer4_Storage/           Local collector and Ubuntu cloud service
IIoT_Layer5_Application/       Dashboard backend and frontend
macOS/                        macOS setup/start/stop scripts
Windows/                      Windows setup/start/stop scripts
scripts/                      Shared process supervision
tests/                       Frontend tests
docs/                        Deployment, security and validation notes
.github/workflows/            Automated checks
```

## Configuration and deployment

- [Connection settings and cloud deployment](docs/CONFIGURATION.md)
- [Operations, shutdown and recovery](docs/OPERATIONS.md)
- [MQTT data dictionary](iiot_factory_v02/MQTT_DATA_DICTIONARY.md)
- [Historical API contract](IIoT_Layer4_Storage/HISTORICAL_API_CONTRACT.md)
- [Security and data handling](SECURITY.md)
- [Validation and known limitations](docs/VALIDATION.md)
- [Publishing this repository](docs/GITHUB.md)

The checked-in settings are safe example values. Live-only operation uses an authenticated broker on localhost and the dashboard at `http://localhost:8080`; factory simulation at `http://localhost:8000`. Cloud history is disabled until explicitly configured. Configure distinct client IDs if multiple copies of the application or collector use the same broker. Never upload real secrets or runtime files. The source is supplied without a project-wide open-source license; contributors should agree on ownership and licensing before public distribution. The bundled Three.js files retain their upstream MIT license.
