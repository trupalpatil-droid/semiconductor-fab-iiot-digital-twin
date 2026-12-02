"""Run a service with console-break handling on Windows."""
import runpy, signal, sys
from pathlib import Path

def interrupt(signum, frame):
    raise KeyboardInterrupt

if hasattr(signal, 'SIGBREAK'):
    signal.signal(signal.SIGBREAK, interrupt)
script = Path(sys.argv[1]).resolve()
sys.argv = [str(script), *sys.argv[2:]]
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name='__main__')
