"""Synthetic loopback load; isolated from factory topics. One client publishes and subscribes."""
import json, time, threading, uuid, math, statistics
from common import parser, connect

def main():
    p=parser(__doc__,'test'); p.add_argument('--rate',type=float,default=500); p.add_argument('--seconds',type=float,default=60); p.add_argument('--qos',type=int,choices=[0,1,2],default=1); p.add_argument('--bytes',type=int,default=600); p.add_argument('--window',type=int,default=100); a=p.parse_args()
    if not (0<a.rate<=100000 and a.seconds>0 and 64<=a.bytes<=8000000 and 1<=a.window<=1000): p.error('Invalid load parameters')
    topic='iiot/layer3-test/'+uuid.uuid4().hex; lock=threading.Lock(); seen=set(); duplicates=0; lat=[]
    def received(c,u,m):
        nonlocal duplicates
        try: x=json.loads(m.payload); i=x['id']; delta=(time.monotonic_ns()-x['t'])/1e6
        except (ValueError,KeyError,TypeError): return
        with lock:
            if i in seen: duplicates+=1
            else: seen.add(i); lat.append(delta)
    c=connect(a,received,topic,a.qos)
    sent=0; pending=[]; start=time.monotonic(); failed=0
    try:
        while time.monotonic()-start<a.seconds:
            target=start+sent/a.rate
            if target>time.monotonic(): time.sleep(min(target-time.monotonic(),.05)); continue
            x={'id':sent,'t':time.monotonic_ns(),'pad':''}; base=json.dumps(x,separators=(',',':')); x['pad']='x'*max(0,a.bytes-len(base)); payload=json.dumps(x,separators=(',',':'))
            info=c.publish(topic,payload,qos=a.qos)
            if info.rc!=0: failed+=1; break
            pending.append(info); sent+=1
            if len(pending)>=a.window:
                first=pending.pop(0); first.wait_for_publish(timeout=10)
                if not first.is_published(): failed+=1; break
        elapsed=time.monotonic()-start
        for info in pending:
            info.wait_for_publish(timeout=10)
            if not info.is_published(): failed+=1
        deadline=time.monotonic()+10
        while len(seen)<sent and time.monotonic()<deadline: time.sleep(.05)
    finally: c.disconnect(); c.loop_stop()
    lat.sort(); report={'qos':a.qos,'requested_rate':a.rate,'sent':sent,'unique_received':len(seen),'duplicates':duplicates,'missing':sent-len(seen),'publish_failures':failed,'actual_send_rate':round(sent/max(elapsed,.001),2),'median_ms':round(statistics.median(lat),3) if lat else None,'p95_ms':round(lat[max(0,math.ceil(.95*len(lat))-1)],3) if lat else None}
    print(json.dumps(report,indent=2)); return int(bool(failed or (a.qos>0 and len(seen)!=sent)))
if __name__=='__main__': raise SystemExit(main())
