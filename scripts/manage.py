"""Portable foreground process supervisor for the repository's local services."""
import argparse, getpass, importlib.util, json, os, signal, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACTORY = ROOT / 'iiot_factory_v02'
BROKER = ROOT / 'IIoT_Layer3_MQTT'
COLLECTOR = ROOT / 'IIoT_Layer4_Storage' / 'collector'
APP = ROOT / 'IIoT_Layer5_Application'
SERVICES = ('broker', 'edge', 'simulation', 'collector', 'dashboard', 'monitor')
RUN = ROOT / '.run'

def config(folder, name):
    return json.loads((folder / 'config' / name).read_text(encoding='utf-8'))

def secret(env, key, label):
    if not env.get(key):
        env[key] = getpass.getpass(label + ': ')
    if not env[key]:
        raise SystemExit(f'{label} is required.')

def command(service, env):
    py = sys.executable
    # Handle console break as an interrupt in Python services on Windows.
    bootstrap = str(ROOT / 'scripts' / 'service_entry.py')
    if service == 'broker':
        spec = importlib.util.spec_from_file_location('broker_launcher', BROKER / 'broker.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        if not (BROKER / 'runtime/passwords').is_file():
            raise SystemExit('Run broker-setup first.')
        return BROKER, [module.locate('mosquitto'), '-c', str(BROKER / 'config/mosquitto.conf')]
    if service == 'edge':
        cfg = config(FACTORY, 'mqtt.json')
        if cfg.get('username'): secret(env, cfg['password_env'], 'Edge MQTT password')
        return FACTORY, [py, bootstrap, 'edge_processor.py', '--mqtt']
    if service == 'simulation':
        return FACTORY, [py, bootstrap, 'factory_simulation.py', '--no-browser']
    if service == 'collector':
        cfg = config(COLLECTOR, 'cloud.json')
        if 'YOUR-' in cfg['base_url'] or not cfg['base_url'].startswith('https://'):
            raise SystemExit('Configure collector/config/cloud.json with your HTTPS endpoint first.')
        secret(env, 'IIOT_STORAGE_MQTT_PASSWORD', 'Storage MQTT password')
        secret(env, 'IIOT_INGEST_TOKEN', 'Cloud ingestion token')
        return COLLECTOR, [py, bootstrap, 'collector.py']
    if service == 'dashboard':
        cfg = config(APP, 'mqtt.json'); hist = config(APP, 'history.json'); web = config(APP, 'web.json')
        if cfg.get('username'): secret(env, cfg['password_env'], 'Application MQTT password')
        if hist.get('enabled'):
            if not hist['base_url'].startswith('https://') or 'YOUR-' in hist['base_url']:
                raise SystemExit('Configure application history.json with your HTTPS endpoint first.')
            secret(env, hist['token_env'], 'Cloud history READ token')
        if web.get('require_login'): secret(env, web['password_env'], 'Dashboard viewer password')
        return APP, [py, bootstrap, 'server.py']
    cfg = config(APP, 'mqtt.json')
    secret(env, 'IIOT_TEST_PASSWORD', 'Application MQTT password')
    args = ['--host', cfg['host'], '--port', str(cfg['port']), '--username', cfg['username']]
    if cfg.get('tls') and cfg.get('ca_file'): args += ['--ca-file', cfg['ca_file']]
    return BROKER / 'testing', [py, bootstrap, 'monitor.py', *args]

def shutdown(proc):
    if proc.poll() is not None: return
    print('Requesting service shutdown...', flush=True)
    try:
        proc.send_signal(signal.CTRL_BREAK_EVENT if os.name == 'nt' else signal.SIGINT)
        proc.wait(timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        if proc.poll() is None:
            print('Graceful shutdown timed out; terminating service. Pending uncommitted data may be lost.', flush=True)
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()

def start(service):
    env = dict(os.environ); folder, args = command(service, env)
    RUN.mkdir(exist_ok=True); lock = RUN / service
    try: lock.mkdir()
    except FileExistsError: raise SystemExit(f'{service}: supervisor directory exists. Use status/stop; see troubleshooting if stale.')
    proc = None
    try:
        kw = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
        proc = subprocess.Popen(args, cwd=folder, env=env, **kw)
        (lock / 'pid').write_text(str(proc.pid))
        print(f'{service} started (PID {proc.pid}); use the matching stop script or Ctrl+C.', flush=True)
        while proc.poll() is None:
            if (lock / 'stop').exists(): shutdown(proc); break
            time.sleep(.25)
        return proc.returncode or 0
    except KeyboardInterrupt:
        if proc: shutdown(proc)
        return 0
    finally:
        if proc and proc.poll() is None: shutdown(proc)
        for name in ('pid','stop'): (lock / name).unlink(missing_ok=True)
        lock.rmdir()

def stop(service):
    lock = RUN / service
    if not lock.is_dir(): print(f'{service}: no managed service found.'); return 0
    try: (lock / 'stop').touch()
    except FileNotFoundError: return 0
    for _ in range(240):
        if not lock.exists(): print(f'{service}: stopped.'); return 0
        time.sleep(.25)
    print(f'{service}: stop not confirmed; inspect the original terminal and process.'); return 1

def main():
    p = argparse.ArgumentParser(); p.add_argument('action', choices=['start','stop','status','broker-setup']); p.add_argument('service', nargs='?', choices=SERVICES); a = p.parse_args()
    if a.action == 'broker-setup': return subprocess.call([sys.executable, 'broker.py', 'setup'], cwd=BROKER)
    if a.action == 'status':
        for s in SERVICES:
            lock = RUN / s; print(f'{s}: '+('supervisor registered (verify service health)' if lock.exists() else 'not managed'))
        return 0
    if not a.service: p.error('Specify a service.')
    return start(a.service) if a.action == 'start' else stop(a.service)

if __name__ == '__main__': sys.exit(main())
