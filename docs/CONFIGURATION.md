# Configuration and cloud setup

The repository defaults to local simulation, authenticated MQTT on 127.0.0.1:1883 and a localhost-only application. Keep the simulation and edge on the same computer (loopback TCP 8765). The broker, collector and dashboard can be on separate computers, provided the clients can reach the broker. For cloud error archival the collector must be able to read the application's local system-error SQLite journal; co-locate them or explicitly provide a locally accessible journal path with `IIOT_SYSTEM_ERROR_DB`. Do not place an actively written SQLite database on an unreliable network filesystem.

| Configuration file | Settings |
|---|---|
| `iiot_factory_v02/config/factory.json` | Layout, timing, continuous mode, battery and carrier parameters |
| `iiot_factory_v02/config/mqtt.json` | Edge host, port, username `edge`, QoS and outbox limit |
| `IIoT_Layer3_MQTT/config/mosquitto.conf` | MQTT listener, persistence, ACL and password file |
| `IIoT_Layer4_Storage/collector/config/mqtt.json` | Broker host, username `storage`, client ID |
| `IIoT_Layer4_Storage/collector/config/cloud.json` | Actual HTTPS cloud base URL, queue limit (512 MiB) |
| `IIoT_Layer5_Application/config/mqtt.json` | Broker host, username `application`, client ID |
| `IIoT_Layer5_Application/config/history.json` | `enabled`, HTTPS base URL, read token environment variable |
| `IIoT_Layer5_Application/config/web.json` | HTTP bind address, port, optional login |

The MQTT topic prefix is `iiot/factory01`. The provided ACL grants the edge publish rights and storage/application subscribe rights. Changing the prefix requires a corresponding ACL and monitor update. The edge uses QoS 0 for live data and QoS 1 for reliable history/events/alarms by default. The broker must be on a trusted private LAN; plaintext MQTT is not suitable for public networks. To move the broker, stop the old broker gracefully, set up the new host, change `host` in each client's MQTT configuration, then restart affected clients. Change `client_id` if multiple subscriber instances run concurrently.

## Cloud (optional)

For a complete deployment, create or use a dedicated Azure Ubuntu 24.04 VM with a public DNS hostname, 2 vCPUs, 4 GiB RAM and adequate disk (64 GiB is a reference size). Consult [Azure deployment](../IIoT_Layer4_Storage/AZURE_DEPLOYMENT.md) for exact server setup. The VM runs Caddy, FastAPI and PostgreSQL; do not expose PostgreSQL or the internal API port publicly. Use the Azure firewall to permit HTTPS/HTTP for certificate issuance and restrict SSH to authorized addresses. The setup script is intended for a dedicated VM, not shared production infrastructure.

After HTTPS works, edit the collector cloud configuration:

```json
{"base_url":"https://YOUR-AZURE-HOSTNAME","max_pending_bytes":536870912}
```

Edit application history configuration:

```json
{"enabled":true,"base_url":"https://YOUR-AZURE-HOSTNAME","token_env":"IIOT_HISTORY_TOKEN","timeout_s":8,"verify_tls":true}
```

Replace the placeholder with the same actual hostname in both files. The root scripts prompt for `IIOT_INGEST_TOKEN` (collector write) and `IIOT_HISTORY_TOKEN` (application read). Retrieve them privately on the cloud server from `/etc/iiot-history/env`. Do not share the write token with dashboard users or use HTTP for transmitting tokens. The server applies ten-day retention. The cloud VM may continue accruing storage/IP charges after deallocation.

## Network and access

The default dashboard binds to localhost. To intentionally allow other devices on a trusted LAN, change `host` in web.json to `0.0.0.0` and enable `require_login`; configure the viewer username and supply the password when prompted. HTTP Basic credentials are not encrypted on ordinary HTTP; use a trusted network or a properly configured TLS reverse proxy. Never expose the dashboard or MQTT ports directly to the public internet. Retain the default loopback simulation address. The simulation's controls are not intended for remote public access.
