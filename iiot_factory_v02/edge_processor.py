"""Standalone TCP receiver, persistent classification and MQTT 5 publisher."""
import argparse, socketserver, sqlite3, threading, time, json, os, collections, datetime, uuid
from shared import ROOT,config,encode,utc

class Edge:
 def __init__(self,path=None,mqtt=None,quiet=False):
  self.path=str(path or ROOT/'logs'/'edge.sqlite');self.cfg=mqtt or config('mqtt.json');self.quiet=quiet;self.lock=threading.RLock();self.db=sqlite3.connect(self.path,check_same_thread=False,timeout=30);self.db.row_factory=sqlite3.Row
  self.db.executescript('''pragma journal_mode=WAL;
   create table if not exists raw(run text,seq integer,payload text,primary key(run,seq));
   create table if not exists run_state(run text primary key,payload text);
   create table if not exists alarms(id text primary key,run text,incident text,asset text,class text,parent text,opened real,closed real,payload text);
   create table if not exists alarm_history(id text primary key,payload text);
   create table if not exists outbox(id text primary key,topic text,qos integer,retain integer,payload text,priority integer,sent integer default 0);
   create table if not exists completions(run text,carrier text,utc text,sim_s real,cycle_s real,primary key(run,carrier));
   create table if not exists meta(key text primary key,value text);''');self.db.commit();self.db.execute('create index if not exists outbox_pending on outbox(sent,priority)');self.db.execute('create index if not exists completions_utc on completions(utc)');self.db.execute('create index if not exists outbox_topic on outbox(topic,sent)');self.db.commit();self.live={};self.stop=threading.Event();self.status='DISABLED';self.last_error=None;self.last_capacity_check=0;self.trial=bool(self.cfg.get("trial_mode",False));self.last_warning=0;self.dropped_history=0;self.last_drop_notice=0;self.history_limit=int(self.cfg.get("trial_history_pending_batches",200))
  if self.trial:
   with self.db:self.db.execute("delete from outbox where sent=1");self.db.execute("delete from raw")
 def state(self,run):
  row=self.db.execute('select payload from run_state where run=?',(run,)).fetchone()
  return json.loads(row[0]) if row else {'faults':{},'pending':{},'stale':{},'seq':0,'batch':[],'last_summary':-60,'incidents':{},'started_utc':None}
 def queue(self,e,topic,data,qos=None,retain=False,priority=0,suffix=''):
  if self.trial and not self.cfg['enabled']:return
  if self.trial and topic=='history/telemetry':
   if self.status!='CONNECTED' or self.db.execute("select count(*) from outbox where sent=0 and topic=?",(self.cfg['prefix']+'/history/telemetry',)).fetchone()[0]>=self.history_limit:
    self.dropped_history+=1
    if time.monotonic()-self.last_drop_notice>60:
     self.last_drop_notice=time.monotonic();print(f'Trial mode: skipped {self.dropped_history} historical batches (MQTT offline or backlog full)',flush=True)
    return
  mid=f"{e['run_id']}:{e['seq']}:{topic}:{suffix}";msg={'schema_version':1,'message_id':mid,'factory_id':'FACTORY-01','run_id':e['run_id'],'sequence':e['seq'],'timestamp_utc':e['utc'],'simulation_time_s':e['sim_s'],'asset_id':e['asset'],'source':e['source'],'quality':e['quality'],'data':data}
  self.db.execute('insert or ignore into outbox(id,topic,qos,retain,payload,priority) values(?,?,?,?,?,?)',(mid,self.cfg['prefix']+'/'+topic,self.cfg['event_qos'] if qos is None else qos,int(retain),encode(msg),priority))
 def live_update(self,e,asset):
  topic=self.cfg['prefix']+'/telemetry/'+asset['type']+'/'+asset['asset_id'];self.live[topic]=encode({'schema_version':1,'message_id':f"{e['run_id']}:{e['seq']}:{asset['asset_id']}",'run_id':e['run_id'],'sequence':e['seq'],'timestamp_utc':e['utc'],'simulation_time_s':e['sim_s'],'asset_id':asset['asset_id'],'source':asset.get('source',e['source']),'quality':asset.get('quality',e['quality']),'data':asset})
 def alarm(self,e,s,cls,asset,condition,parent=None,carrier=None,transfer=None,extra=None):
  aid=f"{e['run_id']}:A:{e['seq']}:{asset}:{cls}:{transfer or condition}";incident=parent['incident_id'] if parent else aid.replace(':A:',':I:');a={'alarm_id':aid,'incident_id':incident,'parent_alarm_id':parent['alarm_id'] if parent else None,'root_cause_asset':parent['root_cause_asset'] if parent else (asset if cls=='ACTUAL' else None),'asset_id':asset,'classification':cls,'condition':condition,'carrier_id':carrier,'transfer_id':transfer,'onset_s':e['sim_s'],'onset_utc':e['utc'],'clearance_s':None,'source':e['source'],'evidence_seq':e['seq'],'status':'ACTIVE','severity':'ERROR' if cls=='ACTUAL' else 'WARNING',**(extra or {})}
  self.db.execute('insert or ignore into alarms values(?,?,?,?,?,?,?,?,?)',(aid,e['run_id'],incident,asset,cls,a['parent_alarm_id'],e['sim_s'],None,encode(a)));self.alarm_record(e,a,'OPEN');s['incidents'].setdefault(incident,[]).append(aid)
  self.queue(e,'incidents/'+('opened' if len(s['incidents'][incident])==1 else 'updated'),{'incident_id':incident,'alarm_ids':s['incidents'][incident]},priority=10,suffix=aid)
  return a
 def alarm_record(self,e,a,action):
  record=dict(a,lifecycle_action=action,record_utc=e['utc'],record_sim_s=e['sim_s']);key=a['alarm_id']+':'+action
  self.db.execute('insert or ignore into alarm_history values(?,?)',(key,encode(record)));self.queue(e,'alarms/'+a['classification'].lower(),record,qos=self.cfg['critical_qos'],priority=20,suffix=key)
  if not self.quiet:print(f"{e['sim_s']:8.2f} {a['severity']:7} {a['asset_id']:14} {a['classification']:12} {action:5} {a['incident_id'][-45:]}",flush=True)
 def clear(self,e,s,a,reason):
  if not a or a.get('status')!='ACTIVE':return
  a.update(status='CLEARED',clearance_s=e['sim_s'],clearance_utc=e['utc'],duration_s=max(0,e['sim_s']-a['onset_s']),clear_reason=reason);self.db.execute('update alarms set closed=?,payload=? where id=?',(e['sim_s'],encode(a),a['alarm_id']));self.alarm_record(e,a,'CLEAR')
  incident=a['incident_id'];open_count=self.db.execute('select count(*) from alarms where incident=? and closed is null',(incident,)).fetchone()[0]
  if not open_count:self.queue(e,'incidents/closed',{'incident_id':incident,'reason':reason},priority=10,suffix=incident);s['incidents'].pop(incident,None)
 def flush_batch(self,e,s):
  if s['batch']:
   self.queue(e,'history/telemetry',{'samples':s['batch']},qos=self.cfg['history_qos'],priority=0,suffix=str(s['batch'][0]['seq']));s['batch']=[]
 def process(self,e):
  for k in ('run_id','seq','sim_s','utc','asset','event','source','quality','data'):
   if k not in e:raise ValueError('missing '+k)
  if not isinstance(e['seq'],int) or e['seq']<1:raise ValueError('invalid sequence')
  if time.monotonic()-self.last_capacity_check>60:
   self.last_capacity_check=time.monotonic()
   if self.path!=':memory:':
    with self.lock:
     used=(self.db.execute('pragma page_count').fetchone()[0]-self.db.execute('pragma freelist_count').fetchone()[0])*self.db.execute('pragma page_size').fetchone()[0]
    if used>self.cfg.get('max_outbox_bytes',2000000000):
     self.last_error='Local database used pages exceed warning limit; check pending MQTT records and disk space';print(self.last_error,flush=True)
  run=e['run_id'];ev=e['event'];asset=e['asset'];d=e['data'];tid=e.get('transfer');carrier=e.get('carrier');t=e['sim_s']
  with self.lock,self.db:
   s=self.state(run)
   if e['seq']<=s['seq']:return False
   if e['seq']!=s['seq']+1:self.queue(e,'system/data_gap',{'expected':s['seq']+1,'received':e['seq']},priority=20)
   if e['seq']<=s['seq']:raise ValueError('out of order sequence')
   s['seq']=e['seq']
   if not self.trial:self.db.execute('insert into raw values(?,?,?)',(run,e['seq'],encode(e)))
   if ev=='telemetry':
    sample={'seq':e['seq'],'sim_s':t,'utc':e['utc'],'source':e['source'],'quality':e['quality'],'data':d};s['batch'].append(sample)
    for a in d['assets']:self.live_update(e,a)
    if len(s['batch'])>=10:self.flush_batch(e,s)
    if t-s['last_summary']>=60:
     self.queue(e,'production/realtime',d['production'],retain=True,priority=5);self.queue(e,'kpi/factory',{'production':d['production'],'assets':[a for a in d['assets'] if a['type'] in ('process','agv','robot')]});s['last_summary']=t
   else:
    category=('sensor' if ev=='sensor_change' else 'fault' if 'fault' in ev else 'production' if 'production' in ev or ev.startswith('process') else 'transfer' if tid else 'equipment')
    self.queue(e,'events/'+category,e,priority=10)
   if ev=='carrier_retired':self.live.pop(self.cfg['prefix']+'/telemetry/carrier/'+str(carrier),None)
   if ev=='run_start':
    for topic in list(self.live):
     if '/telemetry/carrier/' in topic:self.live.pop(topic,None)
   if ev=='run_start':s['started_utc']=e['utc'];self.queue(e,'system/run',{'status':'STARTED',**d},retain=True,priority=10)
   elif ev=='fault_on' or ev.endswith('_fault_on'):
    if asset not in s['faults']:s['faults'][asset]=self.alarm(e,s,'ACTUAL',asset,d.get('code','EQUIPMENT_FAULT'),carrier=carrier,transfer=tid)
   elif ev=='fault_off' or ev.endswith('_fault_off'):
    self.clear(e,s,s['faults'].pop(asset,None),'explicit recovery')
   elif ev=='transfer_expected':s['pending'][tid]={'carrier':carrier,'consumer':d['consumer'],'provider':d['provider'],'deadline':d['deadline'],'condition':d.get('condition','transfer_complete'),'blocked':None,'evidence':None,'alarm':None,'last_t':t}
   elif ev=='transfer_blocked' and tid in s['pending']:
    p=s['pending'][tid]
    if p['carrier']==carrier and p['consumer']==d.get('consumer',asset):
     p['blocked']=d['provider'];p['evidence']=e['seq'];p['parent']=s['faults'].get(d['provider'])
   elif ev=='transfer_unblocked' and tid in s['pending']:s['pending'][tid]['blocked']=None
   elif ev in ('at_pickup','carrier_release','transfer_complete','transfer_cancelled') and tid in s['pending']:
    p=s['pending'][tid]
    if ev in (p['condition'],'transfer_complete','transfer_cancelled'):
     self.clear(e,s,p['alarm'],ev);s['pending'].pop(tid,None)
   elif ev=='telemetry_stale':
    if asset not in s['stale']:s['stale'][asset]=self.alarm(e,s,'DATA_QUALITY',asset,'STALE_TELEMETRY')
   elif ev=='telemetry_fresh':self.clear(e,s,s['stale'].pop(asset,None),'fresh telemetry')
   elif ev=='production_complete':
    self.db.execute('insert or ignore into completions values(?,?,?,?,?)',(run,carrier,e['utc'],t,d.get('cycle_s')))
    count=self.db.execute('select count(*) from completions').fetchone()[0];self.queue(e,'production/realtime',{**d,'historical_completed':count},retain=True,priority=10)
    hour=e['utc'][:13];hc=self.db.execute('select count(*) from completions where substr(utc,1,13)=?',(hour,)).fetchone()[0];self.queue(e,'production/hourly',{'utc_hour':hour,'completed':hc},priority=10)
    sim_hour=int(t//3600);sc=self.db.execute('select count(*) from completions where run=? and sim_s>=? and sim_s<?',(run,sim_hour*3600,(sim_hour+1)*3600)).fetchone()[0];self.queue(e,'production/simulation_hourly',{'simulation_hour':sim_hour,'completed':sc},priority=10)
    day=e['utc'][:10];dc=self.db.execute('select count(*) from completions where substr(utc,1,10)=?',(day,)).fetchone()[0];self.queue(e,'production/daily',{'utc_day':day,'completed':dc},priority=10)
   for k,p in list(s['pending'].items()):
    delta=max(0,t-p['last_t']);p['last_t']=t
    if any(x in s['stale'] for x in (p['consumer'],p['provider'],p['blocked'])):p['deadline']+=delta;continue
    if t>=p['deadline'] and p['alarm'] is None:
     parent=s['faults'].get(p['blocked']) if p['blocked'] else None
     # Explicit matching block evidence is required, not merely any concurrent fault.
     if parent and parent['asset_id']==p['consumer']:continue
     cls='RESULTANT' if parent and p['evidence'] else 'UNRESOLVED';p['alarm']=self.alarm(e,s,cls,p['consumer'],'TRANSFER_TIMEOUT',parent,p['carrier'],k,{'block_evidence_seq':p['evidence'],'required_provider':p['provider']})
   if ev=='heartbeat':self.queue(e,'system/heartbeat',d,retain=True)
   if ev=='run_end':
    self.flush_batch(e,s)
    for p in s['pending'].values():self.clear(e,s,p['alarm'],'run ended')
    for a in list(s['faults'].values())+list(s['stale'].values()):self.clear(e,s,a,'run ended')
    s['pending']={};s['faults']={};s['stale']={};self.queue(e,'system/run',{'status':'ENDED',**d},retain=True,priority=10)
   self.db.execute('insert or replace into run_state values(?,?)',(run,encode(s)))
   self.db.execute('insert or replace into meta values(?,?)',('alarm_snapshot_context',encode({k:e[k] for k in ('run_id','seq','sim_s','utc')})))
  return True
 def alarm_snapshot(self):
  # A consistent read of the authoritative open-alarm register and sequence watermark.
  with self.lock:
   row=self.db.execute("select value from meta where key='alarm_snapshot_context'").fetchone()
   if not row:return None
   e=json.loads(row[0]);run=e['run_id'];alarms=[json.loads(r[0]) for r in self.db.execute('select payload from alarms where run=? and closed is null',(run,))]
   groups={}
   for a in alarms:groups.setdefault(a['incident_id'],[]).append(a['alarm_id'])
   return encode({'schema_version':1,'message_id':str(uuid.uuid4()),'factory_id':'FACTORY-01','run_id':run,'sequence':e['seq'],'timestamp_utc':e['utc'],'simulation_time_s':e['sim_s'],'asset_id':'FACTORY-01','source':'edge','quality':'good','data':{'active_alarms':alarms,'active_incidents':[{'incident_id':k,'alarm_ids':v} for k,v in groups.items()]}})
 def export(self,folder):
  folder.mkdir(parents=True,exist_ok=True)
  for table,name in [('raw','raw_events'),('alarm_history','classified_alarms')]:
   with (folder/(name+'.jsonl')).open('w') as f:
    for r in self.db.execute(f'select payload from {table} order by rowid'):f.write(r[0]+'\n')
 def publish_loop(self):
  if not self.cfg['enabled']:return
  try:import paho.mqtt.client as mqtt
  except ImportError:self.status='MISSING_PAHO';print('MQTT unavailable: install requirements',flush=True);return
  cfg=self.cfg
  if cfg.get('username') and not os.getenv(cfg.get('password_env','IIOT_MQTT_PASSWORD')):self.status='MISSING_PASSWORD';print('MQTT password environment variable missing; local processing continues',flush=True);return
  client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=cfg['client_id'],protocol=mqtt.MQTTv5);ready=threading.Event();self.status='CONNECTING'
  def on_connect(c,u,flags,reason,properties):
   if reason==0:
    ready.set();self.status='CONNECTED';print(f'MQTT connected to {cfg["host"]}:{cfg["port"]}',flush=True);c.publish(cfg['prefix']+'/system/connection','{"online":true}',qos=1,retain=True)
   else:self.status='CONNECT_FAILED';print(f'MQTT connection rejected: {reason}',flush=True)
  def on_disconnect(*args):ready.clear();self.status='DISCONNECTED'
  client.on_connect=on_connect;client.on_disconnect=on_disconnect;client.will_set(cfg['prefix']+'/system/connection','{"online":false}',qos=1,retain=True)
  if cfg.get('username'):client.username_pw_set(cfg['username'],os.getenv(cfg['password_env']))
  if cfg.get('tls'):client.tls_set(ca_certs=cfg.get('ca_file'))
  props=mqtt.Properties(mqtt.PacketTypes.CONNECT);props.SessionExpiryInterval=3600
  client.max_inflight_messages_set(40);client.max_queued_messages_set(2000);client.reconnect_delay_set(1,30);client.connect_async(cfg['host'],cfg['port'],keepalive=30,clean_start=mqtt.MQTT_CLEAN_START_FIRST_ONLY,properties=props);client.loop_start()
  snapshot_at=0; snapshot_info=None
  try:
   while not self.stop.is_set():
    if not ready.wait(.2):continue
    with self.lock:
     rows=self.db.execute('select * from outbox where sent=0 order by priority desc,rowid limit 100').fetchall();live=self.live.copy();self.live.clear()
    for topic,payload in live.items():
     if ready.is_set():client.publish(topic,payload,qos=cfg['live_qos'])
    inflight=[]
    for r in rows:
     if self.stop.is_set() or not ready.is_set():break
     try:
      info=client.publish(r['topic'],r['payload'],qos=r['qos'],retain=bool(r['retain']))
      if info.rc!=mqtt.MQTT_ERR_SUCCESS:break
      inflight.append((r['id'],info))
     except Exception as ex:self.last_error=str(ex);break
    delivered=[]
    for mid,info in inflight:
     try:
      info.wait_for_publish(timeout=3)
      if info.is_published():delivered.append((mid,))
      else:break
     except Exception as ex:self.last_error=str(ex);break
    if delivered:
     with self.lock,self.db:self.db.executemany('delete from outbox where id=?' if self.trial else 'update outbox set sent=1 where id=?',delivered)
    if time.monotonic()-snapshot_at>=3 and ready.is_set() and (snapshot_info is None or snapshot_info.is_published()):
     payload=self.alarm_snapshot()
     if payload is not None:
      snapshot_info=client.publish(cfg['prefix']+'/system/alarm_snapshot',payload,qos=1,retain=True)
      if snapshot_info.rc!=mqtt.MQTT_ERR_SUCCESS:snapshot_info=None
     snapshot_at=time.monotonic()
    self.stop.wait(.01 if rows else .1)
  finally:
   if ready.is_set():client.publish(cfg['prefix']+'/system/connection','{"online":false}',qos=1,retain=True)
   client.disconnect();client.loop_stop()

class Handler(socketserver.StreamRequestHandler):
 def handle(self):
  for line in self.rfile:
   try:
    self.server.edge.process(json.loads(line))
   except Exception as exc:
    print('Rejected event:',exc,flush=True)
    try:self.wfile.write(b'ERROR\n')
    except OSError:pass
    break
   try:self.wfile.write(b'OK\n');self.wfile.flush()
   except OSError:break
class Server(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True

def main():
 p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8765);p.add_argument('--mqtt',action='store_true');p.add_argument('--replay');p.add_argument('--db');p.add_argument('--export',action='store_true');args=p.parse_args();cfg=config('mqtt.json');cfg['enabled']=cfg['enabled'] or args.mqtt;cfg.setdefault('trial_mode',True);edge=Edge(args.db,cfg)
 if args.replay:
  for line in open(args.replay):edge.process(json.loads(line))
  edge.export(ROOT/'logs');return
 if args.export:edge.export(ROOT/'logs');return
 worker=threading.Thread(target=edge.publish_loop,daemon=True);worker.start()
 try:
  with Server(('127.0.0.1',args.port),Handler) as s:s.edge=edge;print(f'Edge listening on 127.0.0.1:{args.port}; MQTT {"enabled" if cfg["enabled"] else "disabled"}',flush=True);s.serve_forever()
 except KeyboardInterrupt:pass
 finally:
  edge.stop.set();worker.join(5)
  if not edge.trial:edge.export(ROOT/'logs')
if __name__=='__main__':main()
