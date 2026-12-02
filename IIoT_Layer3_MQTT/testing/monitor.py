"""Read-only factory traffic monitor, bounded output (no historical storage)."""
import collections, threading,time,json
from common import parser,connect

def main():
    p=parser(__doc__,'application'); p.add_argument('--seconds',type=float,default=0,help='0 means until Ctrl+C'); a=p.parse_args(); lock=threading.Lock(); counts=collections.Counter(); qos=collections.Counter(); total_bytes=0; malformed=0
    def receive(c,u,m):
        nonlocal total_bytes,malformed
        with lock:
            counts[m.topic]+=1; qos[m.qos]+=1; total_bytes+=len(m.payload)
            try: json.loads(m.payload)
            except (ValueError,UnicodeError): malformed+=1
    c=connect(a,receive,'iiot/factory01/#'); start=time.monotonic()
    try:
        while not a.seconds or time.monotonic()-start<a.seconds:
            time.sleep(5)
            with lock:
                groups=collections.Counter()
                for topic,n in counts.items(): groups['/'.join(topic.split('/')[2:4])]+=n
                print(json.dumps({'elapsed_s':round(time.monotonic()-start),'messages':sum(counts.values()),'payload_bytes':total_bytes,'qos':dict(qos),'invalid_json':malformed,'categories':dict(groups)},indent=2),flush=True)
    except KeyboardInterrupt: pass
    finally: c.disconnect(); c.loop_stop()
if __name__=='__main__': main()
