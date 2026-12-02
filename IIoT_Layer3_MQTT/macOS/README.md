# macOS (Apple Silicon or Intel)
1. Install Homebrew if needed using https://brew.sh/; then `brew install mosquitto`. Check `python3 --version` (Python 3 required). No need to start a Homebrew service.
2. Extract package into Downloads. In Terminal:
   ```bash
   cd ~/Downloads/IIoT_Layer3_MQTT
   bash macOS/setup.sh
   bash macOS/start_broker.sh
   ```
   Setup runs once and prompts for passwords for edge, storage, application, test. Keep terminal open. If port 1883 is in use, check `lsof -nP -iTCP:1883 -sTCP:LISTEN`; stop only your previous broker, e.g. `brew services stop mosquitto` if you started that service.
3. Same Mac edge: host 127.0.0.1. To find your LAN IP for other computers, open System Settings > Network > Wi-Fi (or Ethernet) > Details > TCP/IP and read IPv4 address. In Terminal try `ipconfig getifaddr en0`; if empty or wrong interface, `networksetup -listallhardwareports` identifies the Wi-Fi/Ethernet device, then use `ipconfig getifaddr DEVICE` with the actual device. `route -n get default` can also identify the default interface. Do not use your public internet IP.
4. Allow incoming connections if macOS firewall prompts; keep network private. From another Mac/Linux run `nc -vz BROKER_IP 1883`; Windows PowerShell: `Test-NetConnection BROKER_IP -Port 1883` (replace BROKER_IP). This only checks TCP, not MQTT auth.
5. Follow root README to edit the existing factory `config/mqtt.json`, start edge, simulation and optional monitor.
