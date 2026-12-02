# Azure deployment — Ubuntu 24.04, existing VM

This assumes the dedicated `iiot-storage-server` VM (West US 2, 2 vCPUs, 4 GiB RAM, 64 GiB OS disk) already exists. Use the actual SSH administrator and current public IP from its Overview. Recheck the public address after deallocation. No new Azure VM, managed database or paid platform is required. PostgreSQL and Caddy run on this VM. Continue to keep Azure for Students spending protection enabled.

## 1. DNS and network security in Azure Portal

1. Start the VM if deallocated. From Overview click the linked Public IP address resource, then **Configuration**. Set a unique **DNS name label** (e.g. `iiot-storage-yourgroup`), save, and copy the actual DNS name shown by Azure, including any Azure-generated suffix. It may look like `iiot-storage-yourgroup.westus2.cloudapp.azure.com` but do not assume this is the exact name. Verify it resolves to the VM's current public IP. Keep the existing public IP resource.
2. VM → Networking / Network settings → inbound port rules (the attached network security group). Allow TCP 80 and TCP 443 from Internet/Any (public ACME validation and HTTPS). Example priorities 310/320 if unused; leave existing default deny rules. Restrict SSH TCP 22 to your own authorized public IP (CIDR /32), updating it if your ISP changes the address. Confirm SSH remains accessible before closing your session. Do NOT open 1883, 5432 or 8090. The API and PostgreSQL are local to VM. If an OS firewall is active, allow 80/443 there too. Do not enable a firewall that would lock out SSH.
3. Caddy will attempt to obtain and renew a publicly trusted certificate for the actual DNS hostname. DNS and ports 80/443 must work for ACME. If issuance fails, check DNS/NSG and Caddy logs; use a domain you control pointing to the VM if public certificate issuance for the Azure hostname fails. Never bypass certificate validation. No external domain purchase is required if Azure DNS label is accepted by the CA. Port 80 serves certificate challenge/redirect only; clients must use HTTPS and never transmit tokens over HTTP.

References: https://learn.microsoft.com/en-us/azure/virtual-network/ip-services/virtual-network-public-ip-address ; https://caddyserver.com/docs/automatic-https

## 2. Copy package from your computer (local terminal, NOT inside SSH)

```bash
cd "/path/to/repository"
scp -i "$HOME/.ssh/azure_vm_key.pem" -r IIoT_Layer4_Storage/azure_server AZURE_USER@AZURE_PUBLIC_IP:~/
ssh -i "$HOME/.ssh/azure_vm_key.pem" AZURE_USER@AZURE_PUBLIC_IP
```

Replace the repository path, key path, SSH username and IP with your own values. On Windows, use the installed OpenSSH client from PowerShell or Command Prompt with Windows paths. If the SSH fingerprint changes, verify against Azure Run command before trusting it. The private key must stay on your Mac; do not upload it or copy it into the package. `scp` copies only the Azure server folder.

## 3. Install on Azure (inside SSH)

```bash
cd ~/azure_server
sudo bash setup_azure.sh YOUR_ACTUAL_AZURE_DNS_HOSTNAME
```

Replace the placeholder with the actual DNS hostname (without `https://`, slashes or port). The script installs PostgreSQL, Python venv, and Caddy using apt; creates a least-privilege database role and database using local PostgreSQL peer authentication; installs the v1 API; generates separate random write/read tokens (preserved on reinstall); and enables the systemd service and Caddy. The VM must have outbound internet access for dependencies and certificates. The script replaces the dedicated VM's Caddyfile (backs up the existing Caddyfile). Do not use it unchanged on a server hosting other web applications. Running the setup again does not erase existing history or regenerate tokens.

Retrieve tokens privately inside SSH:

```bash
sudo cat /etc/iiot-history/env
```

`IIOT_INGEST_TOKEN` is the collector's **write** token. `IIOT_HISTORY_TOKEN` is the application's **read** token. Never share them in screenshots, public messages or version-controlled config. Store securely in your password manager. `IIOT_DB_DSN` is local peer-authenticated database configuration, not an external password.

Check services:

```bash
sudo systemctl status iiot-history caddy postgresql --no-pager
curl --fail http://127.0.0.1:8090/healthz
sudo journalctl -u caddy -n 50 --no-pager
```

Leave SSH via `exit`. This does not stop services. Test external HTTPS from your Mac before continuing (replace placeholder):

```bash
curl --fail --show-error https://YOUR_ACTUAL_AZURE_DNS_HOSTNAME/healthz
```

Expected `{"service":"iiot-history","schema_version":1}`. If certificate is pending, inspect `sudo journalctl -u caddy -n 100 --no-pager` and DNS/NSG; don't use `curl -k`. Verify read authentication: a request to `/api/v1/history/runs` with no token should return HTTP 401.

## 4. Run collector on Mac (Terminal 6)

```bash
cd "/path/to/repository/IIoT_Layer4_Storage/collector"
open -e config/cloud.json
```

Set `base_url` to `https://` followed by the actual Azure DNS hostname. Keep `max_pending_bytes` unchanged initially. `config/mqtt.json` host stays `127.0.0.1` if broker on same Mac; change to broker's LAN IP if moved. Install and start:

```bash
bash macOS/setup.sh
bash macOS/start.sh
```

Enter broker's `storage` user password, then the Azure write token when prompted. Keep the collector running. A healthy queue drains after upload; messages are batched every ~5 actual seconds, faster when full. If using another computer, see cross-platform README; only that collector's MQTT host and cloud URL need changing.

## 5. Enable existing Layer 5 (configuration only)

Stop the existing Layer 5 Terminal (Ctrl+C). On the application host:

```bash
cd "/path/to/repository/IIoT_Layer5_Application"
open -e config/history.json
```

Replace the base URL with the exact same Azure hostname (not `/api/v1/history`), set `enabled` to true, keep `verify_tls` true. Example (replace placeholder):

```json
{"enabled":true,"base_url":"https://YOUR_ACTUAL_AZURE_DNS_HOSTNAME","token_env":"IIOT_HISTORY_TOKEN","timeout_s":8,"verify_tls":true}
```

Set the read token for this Terminal session using macOS zsh's hidden prompt, then start Layer 5:

```bash
read -s 'IIOT_HISTORY_TOKEN?Azure history READ token: '
export IIOT_HISTORY_TOKEN
printf '\n'
bash macOS/start.sh
```

Enter the **application** MQTT user password when prompted (separate from storage/edge users). If deploying Layer 5 on Windows or Linux, set the environment variable in the same process environment before the existing startup script; use a secure interactive prompt, not a literal token in shell history. If Python cannot validate the certificate, update its trusted CA bundle rather than disabling verification. No further Layer 5 source changes are needed for endpoint configuration. Open `http://localhost:8080` → Historical Analytics. Select a dataset (e.g. alarms), choose run and filters, retrieve records, select a numeric metric and export displayed CSV. A collector that connects mid-run cannot recover every earlier event. For a complete trial, start broker, collector, edge and application, then start simulation. Existing live views are independent of Azure.

## 6. Monitor and stop

On Azure:

```bash
sudo journalctl -u iiot-history -n 50 --no-pager
sudo journalctl -u caddy -n 50 --no-pager
df -h /
free -h
sudo -u postgres psql -d iiot_history -c "SELECT dataset,count(*) FROM records GROUP BY dataset ORDER BY dataset;"
sudo -u postgres psql -d iiot_history -c "SELECT pg_size_pretty(pg_database_size('iiot_history'));"
```

To stop only the history service for recovery testing: `sudo systemctl stop iiot-history`; restart with `sudo systemctl start iiot-history`. For cost control after testing, stop/deallocate the VM in Azure Portal (verify **Stopped (deallocated)**), not just SSH logout. PostgreSQL and Caddy automatically start on next VM boot. Disks/public IP may continue consuming credits. Deleting the VM with Delete with VM enabled destroys its OS disk and database. Do not delete if you need history. The collector buffers while cloud unavailable, within configured bounds. Use a normal shutdown and drain pending records before long downtime. No automatic historical backup is included; CSV is the agreed export.
