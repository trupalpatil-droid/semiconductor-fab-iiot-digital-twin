"""Run a short independent round-trip test for each MQTT QoS."""
import subprocess,sys
from pathlib import Path
if __name__=='__main__':
    for qos in range(3):
        print(f'\nTesting QoS {qos}',flush=True)
        subprocess.run([sys.executable,str(Path(__file__).with_name('load_test.py')),'--rate','10','--seconds','2','--qos',str(qos),*sys.argv[1:]],check=True)
