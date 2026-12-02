# Operation and recovery

Start broker, optional historical collector, edge, dashboard and simulation in that order, using the platform guide. Keep each launcher terminal open. The optional traffic monitor is read-only. The root launchers supervise child processes and use local stop-request files; they do not kill unrelated processes by name. A status registration is not a health check. Verify ports and the dashboard's system-health panel.

## Normal shutdown

Stop simulation to stop generation. Wait for reliable edge publications and collector pending rows/bytes to drain. Stop edge and dashboard, allow final dashboard system-error audit records to be archived, then stop collector, monitor and broker. Stop or deallocate Azure through the Azure portal when not needed; closing SSH does not stop the VM. The OS disk and IP can still incur charges. Restarting simulation creates a new run; no exact equipment-state checkpoint is provided.

## Failure recovery

Stop the broker using the platform stop script while other processes remain running, then restart. Verify MQTT reconnects, the active alarm snapshot is fresh, and active manufacturing alarm classifications match simulation state. Test cloud loss separately: the collector retains accepted history locally until upload succeeds, within queue limits. Live QoS 0 messages may be lost, and historical coverage is not guaranteed during prolonged outages. System errors are recorded in the application audit journal. Reset System Errors only acknowledges recovered errors; active issues remain visible and manufacturing alarms are not reset. Cloud archival of the application audit requires the collector to have access to the local journal. The dashboard only removes synchronization warnings after a fresh authoritative snapshot; it cannot reconstruct every missed lifecycle event.

## If a terminal was closed or the stop command fails

The launchers write service registration under `.run/<service>/`. If the terminal was forcibly closed, registration can be stale and a child process may still be running. Inspect the original process and port before taking action. On macOS use `ps -p PID -o command=` and `lsof -nP -iTCP:PORT -sTCP:LISTEN`; on Windows use Task Manager or `Get-Process -Id PID` and `Get-NetTCPConnection -LocalPort PORT` in PowerShell. The PID is stored in `.run/<service>/pid` but can be reused; verify the executable and command line before stopping it. Do not remove the directory until you have verified the supervisor and child are stopped. After verification, delete only that service's stale `.run` directory and restart. If using original component-level scripts rather than root launchers, stop those processes via their own terminal or the OS process manager; root stop scripts will not manage them.

## Troubleshooting

- Broker cannot bind: check for a separately installed Mosquitto service or an old instance on 1883.
- Not authorized: verify the correct user-specific password, ACL and topic prefix.
- Edge awaiting data: check simulation on port 8000 and edge on 8765; resume simulation if paused.
- No history: verify HTTPS `/healthz`, cloud service status, tokens and collector spool statistics.
- Browser stale: use a hard refresh. Do not reset simulation or delete databases just to fix a display problem.
