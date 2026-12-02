"""Standalone broker launcher; no factory imports or third-party Python dependencies."""
import argparse, os, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
USERS = ('edge', 'storage', 'application', 'test')
def locate(name):
    suffix = '.exe' if os.name == 'nt' else ''
    names = [name + suffix]
    candidates = [Path('/opt/homebrew/sbin'), Path('/opt/homebrew/bin'), Path('/usr/local/sbin'), Path('/usr/sbin')]
    if os.name == 'nt':
        candidates = [Path(os.environ.get(k, r'C:\Program Files')) / 'mosquitto' for k in ('ProgramFiles','ProgramFiles(x86)')]
    if os.environ.get('MOSQUITTO_BIN_DIR'):
        candidates.insert(0, Path(os.environ['MOSQUITTO_BIN_DIR']))
    for n in names:
        if shutil.which(n): return shutil.which(n)
        for d in candidates:
            if (d/n).is_file(): return str(d/n)
    raise SystemExit(f'{name} not found. Install Mosquitto or set MOSQUITTO_BIN_DIR.')
def main():
    p=argparse.ArgumentParser(); p.add_argument('action', choices=['setup','start']); a=p.parse_args()
    os.chdir(ROOT); runtime=ROOT/'runtime'; runtime.mkdir(exist_ok=True)
    passwords=runtime/'passwords'
    if a.action=='setup':
        if passwords.exists(): raise SystemExit('Credentials already exist. Keep them, or edit with mosquitto_passwd. Do not overwrite unintentionally.')
        tool=locate('mosquitto_passwd'); tmp=runtime/'passwords.new'
        if tmp.exists(): tmp.unlink()
        try:
            for i,user in enumerate(USERS):
                print(f'Choose a password for {user}:',flush=True)
                subprocess.run([tool,*(['-c'] if i==0 else []),str(tmp),user],check=True)
            if os.name!='nt': tmp.chmod(0o600)
            tmp.replace(passwords)
        finally:
            if tmp.exists(): tmp.unlink()
        print('Credentials created. Keep passwords private. Start broker next.')
    else:
        if not passwords.is_file(): raise SystemExit('Run setup first.')
        print('MQTT on TCP 1883; private LAN only. Ctrl+C to stop.',flush=True)
        try: sys.exit(subprocess.call([locate('mosquitto'),'-c',str(ROOT/'config/mosquitto.conf')]))
        except KeyboardInterrupt: pass
if __name__=='__main__': main()
