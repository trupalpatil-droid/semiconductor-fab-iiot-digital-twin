# Linux (including Raspberry Pi OS)
Install Python 3 and the venv module if needed (on Debian/Ubuntu/Raspberry Pi OS: `sudo apt install python3 python3-venv`). Extract the application folder into a directory of your choice. Example:

```bash
cd "$HOME/Documents/IIoT Digital Twin/IIoT_Layer5_Application"
bash Linux/setup.sh
```

Edit the `host` field in `config/mqtt.json` to the broker host IP unless the broker is on this machine (`127.0.0.1`). `hostname -I` or `ip -4 addr` finds local IP addresses. Start:

```bash
bash Linux/start.sh
```

Enter the broker `application` password. Open http://localhost:8080 or http://<application-host-IP>:8080 from another device. Permit incoming TCP 8080 on the trusted LAN if a firewall is enabled. Stop with Ctrl+C. See root README for details. No Mosquitto installation required unless this host is also the independent broker.
