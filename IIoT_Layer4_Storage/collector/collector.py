import os,json,threading,time,ssl,urllib.request,urllib.parse,getpass,sys
from pathlib import Path
from buffer import Buffer,Full
from system_error_archive import Archive
ROOT=Path(__file__).resolve().parent
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def send(base,token,rows):
    url=urllib.parse.urlsplit(base)
    if url.scheme!='https' or not url.hostname or url.username or url.password or url.query or url.fragment:raise ValueError('cloud base_url must be HTTPS')
    req=urllib.request.Request(base.rstrip('/')+'/api/v1/ingest',data=json.dumps({'records':[r for _,r in rows]},allow_nan=False,separators=(',',':')).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token},method='POST')
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(req,timeout=30) as res:
        data=json.loads(res.read(65536))
    if data.get('schema_version')!=1 or data.get('accepted')!=len(rows):raise RuntimeError('invalid cloud receipt')
def main():
    import paho.mqtt.client as mqtt
    cfg=json.loads((ROOT/'config/mqtt.json').read_text()); cloud=json.loads((ROOT/'config/cloud.json').read_text())
    if urllib.parse.urlsplit(cloud['base_url']).scheme!='https' or 'YOUR-' in cloud['base_url']:raise SystemExit('Configure cloud.json with your actual HTTPS hostname first.')
    pw=os.getenv('IIOT_STORAGE_MQTT_PASSWORD') or getpass.getpass('MQTT password for storage: '); token=os.getenv('IIOT_INGEST_TOKEN') or getpass.getpass('Azure write token: ')
    if not pw or not token:raise SystemExit('Credentials required')
    (ROOT/'runtime').mkdir(exist_ok=True);b=Buffer(ROOT/'runtime/spool.sqlite',int(cloud['max_pending_bytes']));stop=threading.Event()
    archive=Archive(b,os.getenv("IIOT_SYSTEM_ERROR_DB") or ROOT.parent.parent/"IIoT_Layer5_Application/runtime/system_errors.sqlite")
    def upload():
        delay=1;last=0
        while not stop.is_set():
            try:archive.poll()
            except Exception as ex:print('System error archive retry:',type(ex).__name__,flush=True)
            rows=b.batch()
            if rows:
                try:send(cloud['base_url'],token,rows);b.done([i for i,_ in rows]);delay=1
                except Exception as ex:print('Cloud upload retry:',type(ex).__name__,str(ex)[:200],flush=True);stop.wait(delay);delay=min(delay*2,60);continue
            if time.monotonic()-last>30:
                last=time.monotonic();b.maintenance();print('Pending rows / bytes:',b.stats(),flush=True)
            stop.wait(0.05 if rows and len(rows)==500 else 5)
    worker=threading.Thread(target=upload,daemon=True);worker.start()
    try:
        while not stop.is_set():
            reconnect=threading.Event();c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=cfg['client_id'],protocol=mqtt.MQTTv5,manual_ack=True)
            c.username_pw_set(cfg['username'],pw)
            if cfg.get('tls'):c.tls_set(ca_certs=cfg.get('ca_file'))
            c.reconnect_delay_set(1,30);prefix=cfg['prefix'].rstrip('/')+'/'
            def on_connect(c,u,flags,reason,props):
                if reason==0:
                    print('MQTT connected; session present:',flags.session_present,flush=True)
                    c.subscribe([(prefix+x,1) for x in ('history/telemetry','alarms/#','incidents/#','events/#','production/#','kpi/factory','system/run','system/data_gap')])
                else:print('MQTT rejected:',reason,flush=True)
            def on_subscribe(c,u,mid,reasons,props):
                if any(r.is_failure for r in reasons):print('WARNING: subscription rejected',reasons,flush=True)
            def on_message(c,u,m):
                try:b.put(m.topic[len(prefix):],json.loads(m.payload));
                except (ValueError,KeyError,TypeError,AttributeError) as ex:print('Invalid message skipped:',str(ex)[:160],flush=True)
                except Exception as ex:
                    print('Spool error; disconnecting without ACK:',ex,flush=True);reconnect.set();c.disconnect();return
                if m.qos:c.ack(m.mid,m.qos)
            c.on_connect=on_connect;c.on_subscribe=on_subscribe;c.on_message=on_message
            props=mqtt.Properties(mqtt.PacketTypes.CONNECT);props.SessionExpiryInterval=86400;props.ReceiveMaximum=20
            c.connect_async(cfg['host'],cfg['port'],keepalive=30,clean_start=False,properties=props);c.loop_start()
            try:
                while not reconnect.wait(1):pass
            finally:c.disconnect();c.loop_stop()
            stop.wait(10)
    except KeyboardInterrupt:print('Stopping collector; pending spool retained.',flush=True)
    finally:stop.set();worker.join(35)
if __name__=='__main__':main()
