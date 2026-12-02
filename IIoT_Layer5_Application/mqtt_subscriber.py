"""Independent, read-only MQTT 5 subscriber, with automatic reconnect."""
import getpass, json, os, uuid
from pathlib import Path

class Subscriber:
    def __init__(self,state,cfg,root):
        self.state=state;self.cfg=cfg;self.root=Path(root);self.client=None;self.closing=False
    def start(self,password=None):
        try:import paho.mqtt.client as mqtt
        except ImportError:self.state.connection('ERROR','Paho MQTT missing: install requirements.txt');return
        cfg=self.cfg;prefix=cfg['prefix'].strip('/')
        if cfg.get('username') and not password:password=os.environ.get(cfg.get('password_env','IIOT_APPLICATION_MQTT_PASSWORD'))
        if cfg.get('username') and not password:self.state.connection('ERROR','MQTT application password is missing');return
        # Separate instances must not disconnect each other. No historical storage subscription.
        c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=cfg.get('client_id','factory01-application')+'-'+uuid.uuid4().hex[:12],protocol=mqtt.MQTTv5)
        if cfg.get('username'):c.username_pw_set(cfg['username'],password)
        if cfg.get('tls'):
            ca=cfg.get('ca_file');c.tls_set(ca_certs=str(self.root/ca) if ca else None)
        q=int(cfg.get('subscription_qos',2))
        topics=[(prefix+'/'+x,q) for x in ('telemetry/+/+','system/#','production/#','kpi/#','events/#','alarms/#','incidents/#')]
        def connected(client,userdata,flags,reason,properties):
            if reason.is_failure:self.state.connection('REJECTED',str(reason));return
            self.state.connection('CONNECTING','Connected; waiting for subscription acknowledgement')
            rc,_=client.subscribe(topics)
            if rc!=mqtt.MQTT_ERR_SUCCESS:self.state.connection('ERROR',f'Subscribe failed: {rc}')
        def subscribed(client,userdata,mid,reasons,properties):
            errors=[str(r) for r in reasons if r.is_failure]
            self.state.connection('REJECTED' if errors else 'SUBSCRIBED',', '.join(errors) if errors else 'Subscribed to live factory topics')
            print('MQTT subscription:',self.state.status,self.state.reason,flush=True)
        def disconnected(client,userdata,flags,reason,properties):
            if not self.closing:self.state.connection('DISCONNECTED',str(reason))
        def failed(client,userdata):self.state.connection('CONNECTING','Broker unavailable; retrying')
        def received(client,userdata,message):
            try:
                if not message.topic.startswith(prefix+'/') or len(message.payload)>2*1024*1024:return
                value=json.loads(message.payload,parse_constant=lambda v: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
                self.state.ingest(message.topic[len(prefix)+1:],value,message.retain)
            except Exception:
                self.state.invalid_message()
        c.on_connect=connected;c.on_subscribe=subscribed;c.on_disconnect=disconnected;c.on_connect_fail=failed;c.on_message=received
        c.reconnect_delay_set(1,30);c.connect_async(cfg['host'],int(cfg['port']),keepalive=30,clean_start=True);c.loop_start();self.client=c
    def close(self):
        self.closing=True
        if self.client:self.client.disconnect();self.client.loop_stop()
