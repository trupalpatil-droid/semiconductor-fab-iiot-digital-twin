# Windows deployment

Use Windows 10/11 and Command Prompt (cmd.exe). Install Python 3.12/3.13 with the Python launcher or PATH enabled, and a WebGL-capable browser. If hosting MQTT, install the official Eclipse Mosquitto Windows package from https://mosquitto.org/download/. Do not run its Windows service and the repository broker simultaneously; both would use TCP 1883. The launcher searches Program Files and PATH; if necessary set `MOSQUITTO_BIN_DIR` to the binary directory in your command prompt. No WSL is required for the local four processes or dashboard; the cloud server is separate Ubuntu infrastructure.

From the repository root in Command Prompt:

```bat
Windows\setup.bat
Windows\broker_setup.bat
```

Broker setup is a one-time step on the broker host. Choose separate passwords for edge, storage, application and test. Skip it if the broker is hosted elsewhere. Configure addresses and optional cloud URL as described in [connection settings](../docs/CONFIGURATION.md).

## Start

Open a new Command Prompt for each command below. Use `cd /d "C:\path\to\repository"` in each window. In PowerShell use ` .\Windows\start_edge.bat` (and equivalent paths) instead. Passwords and tokens are prompted privately; never paste them into a script or commit them.

| Terminal | Command |
|---|---|
| 1 · Broker | `Windows\start_broker.bat` |
| 2 · Historical collector (optional, configure Azure first) | `Windows\start_collector.bat` |
| 3 · Edge | `Windows\start_edge.bat` |
| 4 · Dashboard | `Windows\start_dashboard.bat` |
| 5 · Simulation | `Windows\start_simulation.bat` |
| 6 · MQTT monitor (optional) | `Windows\start_monitor.bat` |

Open http://localhost:8000 and http://localhost:8080. Validate fresh data and the synchronized alarm indicator. When cloud history is disabled, live monitoring remains available.

## Stop

Run the following from another Command Prompt at the repository root. Stop simulation first, then allow the edge and collector queues to drain before stopping the other services. Do not delete runtime files.

```bat
Windows\stop_simulation.bat
```

After verifying pending data has drained:

```bat
Windows\stop_edge.bat
Windows\stop_dashboard.bat
Windows\stop_collector.bat
Windows\stop_monitor.bat
Windows\stop_broker.bat
Windows\status.bat
```

The stop scripts target only managed processes launched by the corresponding root scripts. Windows console-break behavior must be verified on your installation; the supervisor warns before forced termination if a graceful stop fails. Verify port state with `netstat -ano | findstr :1883` (look for LISTENING; use the other port numbers as needed). See [operations](../docs/OPERATIONS.md).

## Connect across computers

Run `ipconfig` to find the IPv4 address of the active Wi-Fi/Ethernet adapter. For a remote broker on a private network, in PowerShell run `Test-NetConnection BROKER_IP -Port 1883`. Allow inbound TCP 1883 on the broker host's private network firewall profile only, restricted to authorized devices. Do not disable Windows Firewall. Dashboard LAN access requires explicit configuration; use localhost by default. If the broker is remote, run only the local services assigned to this PC and change their MQTT host. Different computers can run different components without duplicating the broker.
