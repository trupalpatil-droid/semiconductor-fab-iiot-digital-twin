import json, time, datetime, pathlib, uuid
ROOT=pathlib.Path(__file__).resolve().parent

def config(name): return json.loads((ROOT/'config'/name).read_text())
def utc(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def encode(x): return json.dumps(x,separators=(',',':'),allow_nan=False)
def uid(): return uuid.uuid4().hex

def write_line(f,x): f.write(encode(x)+'\n'); f.flush()
