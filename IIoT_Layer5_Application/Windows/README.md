# Windows (Command Prompt)
Install Python 3 (Python 3.13 recommended) from python.org and ensure Python or the Python launcher `py` is available. Extract the application folder, e.g. `%USERPROFILE%\Documents\IIoT Digital Twin\IIoT_Layer5_Application`. Open Command Prompt (cmd.exe):

```bat
cd /d "%USERPROFILE%\Documents\IIoT Digital Twin\IIoT_Layer5_Application"
Windows\setup.bat
```

In `config\mqtt.json` edit `host` to the broker computer's IPv4 address. If the broker is on this same Windows PC, leave `127.0.0.1`. Find the IP of a Windows host with `ipconfig` (look at the connected Wi-Fi/Ethernet adapter's IPv4 Address). Then:

```bat
Windows\start.bat
```

Enter the broker `application` password. Open http://localhost:8080. Other devices on the LAN can use http://<application-PC-IP>:8080. Allow Python incoming access on private networks only, if required by the firewall. Stop using Ctrl+C. Do not copy a .venv from a different PC or OS. See root README for history and security.
