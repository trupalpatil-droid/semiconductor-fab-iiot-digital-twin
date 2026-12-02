# macOS deployment

Use Terminal (Apple Silicon or Intel). Install Python 3.12/3.13. If hosting the broker, install Mosquitto using Homebrew (`brew install mosquitto`) or an existing trusted installation. Do not start a second Homebrew Mosquitto service on port 1883. If the binary cannot be located, set `MOSQUITTO_BIN_DIR` to its installation directory. From the extracted repository folder:

```bash
bash macOS/setup.sh
bash macOS/broker_setup.sh
```

Broker setup is a one-time step on the broker host; choose distinct passwords for edge, storage, application and test. If connecting to an existing broker, skip broker setup and configure its address and credentials. See [connection settings](../docs/CONFIGURATION.md) before starting.

## Start

Open a separate Terminal for each command, changing to the repository root in each one. Start in the following order. Each service runs in the foreground and may prompt privately for its password/token.

| Terminal | Command |
|---|---|
| 1 · Broker | `bash macOS/start_broker.sh` |
| 2 · Historical collector (optional, configure Azure first) | `bash macOS/start_collector.sh` |
| 3 · Edge | `bash macOS/start_edge.sh` |
| 4 · Dashboard | `bash macOS/start_dashboard.sh` |
| 5 · Simulation | `bash macOS/start_simulation.sh` |
| 6 · MQTT monitor (optional) | `bash macOS/start_monitor.sh` |

Open http://localhost:8000 for the simulation and http://localhost:8080 for the read-only factory monitoring dashboard. The dashboard may report no cloud connection when history is disabled. Do not stop the broker during first startup; confirm subscriptions and the fresh alarm snapshot.

## Stop

From another Terminal at the root, run `bash macOS/stop_simulation.sh`, verify pending edge and collector records drain, then `bash macOS/stop_edge.sh`, `bash macOS/stop_dashboard.sh`, `bash macOS/stop_collector.sh`, `bash macOS/stop_monitor.sh`, and finally `bash macOS/stop_broker.sh`. Stop only services you started. `bash macOS/status.sh` shows managed service registration, not application health. The scripts only stop services started by the corresponding root scripts. Check ports with `lsof -nP -iTCP:1883 -sTCP:LISTEN` (or 8000, 8765, 8080). See [operations](../docs/OPERATIONS.md) for stale supervisor recovery and Azure deallocation.

## Remote broker/dashboard

Use the active network interface's IPv4 address (System Settings → Network → Details → TCP/IP). `ipconfig getifaddr en0` often returns the Wi-Fi address; verify the interface. Allow broker TCP 1883 only on a trusted private network. For another computer to access the dashboard, explicitly enable LAN binding and review the security guide; do not expose it publicly.
