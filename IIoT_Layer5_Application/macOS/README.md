# macOS
Move `IIoT_Layer5_Application` into Documents/IIoT Digital Twin. Install Python 3 if needed (the factory already uses Python). In Terminal:

```bash
cd "$HOME/Documents/IIoT Digital Twin/IIoT_Layer5_Application"
bash macOS/setup.sh
```

If a newer Python release cannot install a dependency, use `PYTHON=python3.13 bash macOS/setup.sh` with Python 3.13 installed.

Edit `config/mqtt.json` host if the broker is on another computer. The default `127.0.0.1` is correct only when the broker is on this Mac. Find the broker host IP using `ipconfig getifaddr en0` or System Settings > Wi-Fi > Details > TCP/IP. Start:

```bash
bash macOS/start.sh
```

Enter the broker's `application` password. Open http://localhost:8080. For a remote viewer use this Mac's LAN IP and port 8080. Allow incoming connections if the macOS firewall prompts. Stop with Ctrl+C. No need to stop the running simulation. See root README for history, authentication and configuration.
