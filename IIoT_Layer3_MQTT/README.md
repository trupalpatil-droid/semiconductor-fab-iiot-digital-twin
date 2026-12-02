# Layer 3 — Standalone MQTT communication

This folder can be copied to any participating computer. It uses the installed Eclipse Mosquitto 2.x broker (MQTT 5), not a custom broker implementation. It does not import the simulation, edge, database or application code. It is not necessary to copy any factory files to the broker host. No internet is required after installation. See macOS/README.md, Windows/README.md or Linux/README.md for host-specific instructions.

## Setup and launch
Install Python 3 and Mosquitto (including mosquitto_passwd). From the package root run `python3 broker.py setup` (Windows: `py -3 broker.py setup`) once. Choose four passwords: edge, storage, application, test. Passwords are entered interactively and stored as hashes in runtime/passwords. Keep the chosen passwords securely; no default password is supplied. Then run `python3 broker.py start` (Windows: `py -3 broker.py start`). Stop with Ctrl+C. Do not run as root/administrator unless needed for installation. The launcher runs Mosquitto in the foreground, from the package root. If discovery fails, set MOSQUITTO_BIN_DIR to the directory containing the executables.

TCP 1883 listens on all IPv4 interfaces; use only a trusted isolated LAN, do not port-forward it to the internet. Authentication is enabled, but this listener is NOT encrypted. Restrict firewall access to the private network/participating hosts. For same-machine-only use, change listener to `listener 1883 127.0.0.1` before launching. For untrusted networks configure TLS certificates, key and a TLS listener (typically 8883), update clients' port, CA and TLS flags; TLS certificates are not supplied. See https://mosquitto.org/man/mosquitto-conf-5.html. Do not share runtime/passwords publicly.

ACL: edge can publish iiot/factory01/#; storage and application can subscribe to that prefix; test can publish/subscribe only to iiot/layer3-test/#. If you change the factory prefix update ACL too. No historical database is included. Broker persistence stores retained messages and eligible queued/session state; it is not an archive. Queue limits: 100000 messages or 128 MiB per client, max packet 8 MiB. Limits can cause loss when exceeded; monitor disk and queues and test with real load. Persistent subscriber sessions must be configured on future clients. No guarantee of end-to-end storage follows from a broker acknowledgement.

## Existing edge configuration (verified against continuous-operation update)
Open iiot_factory_v02/config/mqtt.json on the EDGE computer, not this package. Edit the existing fields, keeping all other fields intact:

```json
"host": "127.0.0.1",
"port": 1883,
"username": "edge",
"password_env": "IIOT_MQTT_PASSWORD",
"tls": false,
```

This is a fragment, not a complete JSON file. Use the broker host LAN IPv4 address instead of 127.0.0.1 when remote. In the Mac edge terminal:

```bash
cd ~/Downloads/iiot_factory_v02
source .venv/bin/activate
read -s 'IIOT_MQTT_PASSWORD?Edge MQTT password: '
export IIOT_MQTT_PASSWORD
printf '\n'
python edge_processor.py --mqtt
```

The read command uses macOS default zsh. For bash use `read -rsp 'Edge MQTT password: ' IIOT_MQTT_PASSWORD` instead. Use the password selected for edge. `--mqtt` enables publishing even when enabled is false in the config. No Python changes necessary. If the dependency is missing use `python -m pip install paho-mqtt==2.1.0` in the edge virtual environment. Restart the edge after editing configuration. Start the simulation normally in a different terminal.

## Diagnostics (optional Python dependency)
In this package create a venv or use a separate Python environment, install `python -m pip install -r testing/requirements.txt`. On Mac/Linux `python3 -m venv .venv` then `source .venv/bin/activate`. On Windows `py -3 -m venv .venv` then `.venv\Scripts\activate.bat` from CMD. Use the active environment's `python` for commands below.

- `python testing/monitor.py --host 127.0.0.1` — enter application password; summaries every five seconds; Ctrl+C to stop. Actual factory data, read only.
- `python testing/mqtt_test.py --host 127.0.0.1` — enter test password for each QoS run; reports sent, received, duplicates and missing counts.
- `python testing/load_test.py --host 127.0.0.1 --qos 1 --rate 500 --seconds 1800 --bytes 600` — synthetic 30-minute load test. Increase rate and bytes using actual monitor measurements; repeat for 3600 seconds if desired. Do not run alongside final demo unless deliberately stress-testing. Test uses a single loopback client, reports round-trip latency, not one-way latency or database durability; it is not a substitute for a real 10x production test. QoS 0 loss is reported; QoS 1/2 missing messages or publish failures produce nonzero exit. Test data isolated from factory topics.

For real test: start broker, monitor, edge, simulation; run 1x then 10x for 30–60 actual minutes; observe monitor categories, edge outbox backlog, CPU/RAM/disk; inject/clear faults; stop/restart broker and verify recovery. On the edge, SQLite outbox counts can be checked with `python -c "import sqlite3; c=sqlite3.connect('logs/edge.sqlite'); print(c.execute('select sent,count(*) from outbox group by sent').fetchall())"` from the factory root. `sent=0` means pending; `sent=1` means acknowledged/published according to edge logic, not database commit. For a load test use the test account, never publish synthetic test records under factory topics. Future storage layer must confirm commits separately.

## Validation status
Python syntax and launcher shell syntax checked on Linux, Python 3.13.5. Existing edge config and ACL prefix inspected. Mosquitto and Paho unavailable in build environment; actual broker startup, authentication, ACL enforcement, QoS, TLS, Windows/macOS execution, restart, and sustained throughput remain to be verified on target hosts. No simulation/edge files changed. This standalone package supersedes the earlier local-only Layer 3 folder; do not run both brokers on port 1883.
