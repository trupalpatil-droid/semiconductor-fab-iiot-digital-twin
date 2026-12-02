import sys,pathlib,math,itertools,json,threading,time,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from simulation import Engine,dist
from shared import config,ROOT
from edge_processor import Edge,Server,Handler
from transport import Journal
from adapters.physical import CellSource,ReplayCellSource

def test_production_clearance_and_reset():
 for seed in (5,11,19):
  cfg=config('factory.json');cfg['seed']=seed;cfg['continuous_mode']=False;e=Engine(cfg);run=e.run;minimum=100
  for i in range(89999):
   e.step();minimum=min(minimum,min(dist(a['pos'],b['pos']) for a,b in itertools.combinations(e.agvs,2)))
   assert len(e.carriers)==20
   assert len({a['cell'] for a in e.agvs if a['cell'] is not None})==sum(a['cell'] is not None for a in e.agvs)
   assert len({a['bay'] for a in e.agvs if a['bay'] is not None})==sum(a['bay'] is not None for a in e.agvs)
  assert minimum>=1.65 and e.completed>0 and all(c['processed']>0 for c in e.cells[:4]);print(seed,e.completed,e.deliveries,minimum)
  total=e.total;e.step();assert e.run!=run and e.t==0 and e.total==total and not e.faults and not e.transfers

def test_fault_replay_restart(tmp_path):
 rows=[json.loads(l) for l in (ROOT/'fixtures/fault_scenario.jsonl').read_text().splitlines()];path=tmp_path/'edge.db';e=Edge(path,quiet=True)
 for r in rows[:6]:e.process(r)
 e.db.close();e=Edge(path,quiet=True)
 for r in rows:e.process(r)
 alarms=[json.loads(r[0]) for r in e.db.execute('select payload from alarms')];assert len(alarms)==3
 root=next(a for a in alarms if a['asset_id']=='CONV-P-01');res=next(a for a in alarms if a['classification']=='RESULTANT');other=next(a for a in alarms if a['asset_id']=='STOCK-03');assert res['parent_alarm_id']==root['alarm_id'] and res['incident_id']==root['incident_id']!=other['incident_id'];assert all(a['status']=='CLEARED' for a in alarms);assert res['onset_s']==90 and res['clearance_s']==99;assert e.db.execute('select count(*) from raw').fetchone()[0]==len(rows);assert e.db.execute('select count(*) from alarm_history').fetchone()[0]==6

def test_late_edge_start(tmp_path):
 import socket
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();j=Journal(tmp_path/'sim.db',port=port);cfg=config('factory.json');cfg['continuous_mode']=False;e=Engine(cfg,emit=j.emit);time.sleep(.2);edge=Edge(tmp_path/'edge.db',quiet=True)
 with Server(('127.0.0.1',port),Handler) as srv:
  srv.edge=edge;threading.Thread(target=srv.serve_forever,daemon=True).start();deadline=time.monotonic()+5
  while time.monotonic()<deadline:
   with edge.lock:
    if edge.db.execute('select count(*) from raw').fetchone()[0]==1:break
   time.sleep(.05)
  else:raise AssertionError('journal replay failed')
  j.close();srv.shutdown()

def test_replay_source():
 src=CellSource();r=ReplayCellSource(ROOT/'fixtures/physical_replay.jsonl')
 for x in r.poll(2.2):src.accept(x,x['at_s'])
 assert src.completions==1 and src.invalid==2 and src.coherent(2.2) and not src.coherent(5)
 for x in r.poll(6):src.accept(x,x['at_s'])
 assert src.coherent(6) and src.completions==1

def test_engine_fault_holds_carrier():
 events=[];e=Engine(emit=events.append)
 for _ in range(30000):
  e.step();tr=next((t for t in e.transfers.values() if t['phase']=='BELT_OUT'),None)
  if tr:break
 else:raise AssertionError('no pickup')
 c=e.cells[tr['cell']];p=e.carriers[tr['cid']]['pos'][:];e.fault(c['conv_id'],'MOTOR_FAILURE')
 for _ in range(1300):e.step()
 assert e.carriers[tr['cid']]['pos']==p
 e.fault(c['conv_id']);
 for _ in range(1000):e.step()
 assert tr['id'] not in e.transfers
 edge=Edge(':memory:',quiet=True)
 for x in events:edge.process(x)
 assert edge.db.execute("select count(*) from alarms where class='ACTUAL'").fetchone()[0]==1
 assert edge.db.execute("select count(*) from alarms where class='RESULTANT'").fetchone()[0]>=1

def test_telemetry_batch_and_production_dedup(tmp_path):
 from telemetry import capture
 ev=[];e=Engine(emit=ev.append);edge=Edge(tmp_path/'edge.db',quiet=True)
 for _ in range(10):
  for _ in range(5):e.step()
  e.event('telemetry',data=capture(e))
 e.event('production_complete','STOCK-01','CARRIER-0001',data={'cycle_s':10})
 for x in ev:edge.process(x)
 for x in ev:assert edge.process(x) is False
 r=edge.db.execute("select payload,qos from outbox where topic like '%/history/telemetry'").fetchone();assert r[1]==1
 d=json.loads(r[0])['data']['samples'];assert len(d)==10 and len(d[0]['data']['assets'])==66
 assert edge.db.execute('select count(*) from completions').fetchone()[0]==1

def test_websocket_commands(tmp_path,monkeypatch):
 from fastapi.testclient import TestClient
 from factory_simulation import Runtime,app_for
 import factory_simulation
 real=Journal
 monkeypatch.setattr(factory_simulation,'Journal',lambda port:real(tmp_path/'web.db',port=port))
 rt=Runtime(config('factory.json'),65530)
 try:
  with TestClient(app_for(rt)) as client:
   assert client.get('/').status_code==200 and client.get('/static/factory.js').status_code==200
   with client.websocket_connect('/ws') as w:
    s=w.receive_json();assert len(s['agvs'])==10
    w.send_json({'cmd':'fault','asset':'CONV-P-01','code':'MOTOR_FAILURE'})
    for _ in range(10):
     if w.receive_json()['faults'].get('CONV-P-01')=='MOTOR_FAILURE':break
    else:raise AssertionError('fault command failed')
    w.send_json({'cmd':'clear','asset':'CONV-P-01'})
    for _ in range(10):
     if not w.receive_json()['faults']:break
    else:raise AssertionError('clear command failed')
 finally:rt.journal.close()

def test_rounded_route_continuity():
 from simulation import loop_pos,LENGTH,CELLS,BAYS
 for i in range(10000):
  a=loop_pos(i*LENGTH/10000);b=loop_pos((i+1)*LENGTH/10000)
  assert dist(a,b)<.011
  assert abs((b[2]-a[2]+180)%360-180)<.3
 for d in CELLS+BAYS:
  p=loop_pos(d['s']);assert abs(p[0]-(d['dock'][0] if 'dock' in d else d['pos'][0]))<1e-8

def test_source_switch_and_hold():
 from adapters.controller import Controller
 e=Engine();s=Controller(e);s.request('replay');s.poll();assert s.mode=='replay' and e.physical_hold
 assert 'observation' in s.status
 for _ in range(1000):e.step()
 assert e.cells[0]['reserved'] is None
 s.request('simulated');s.poll();assert s.mode=='simulated' and not e.physical_hold

def test_continuous_inventory_and_manual_reset():
 cfg=config('factory.json');cfg['seed']=5;cfg['continuous_mode']=True
 seen=set();retired=set();completed=set();ends=[]
 def receive(x):
  cid=x['carrier']
  if x['event']=='carrier_arrived':assert cid not in seen;seen.add(cid)
  if x['event']=='production_complete':assert cid not in completed;completed.add(cid)
  if x['event']=='carrier_retired':assert cid in completed and cid not in retired;retired.add(cid)
  if x['event']=='run_end':ends.append(x['run_id'])
 e=Engine(cfg,receive);run=e.run
 e.fault('CHG-04','CHARGING_FAILURE')
 for i in range(180000):
  e.step()
  if i%50==0:
   assert e.run==run and len(e.carriers)<=20 and e.arrivals-e.retired==len(e.carriers)
   assert len(set(e.carriers))==len(e.carriers)
 assert e.t==3600 and e.completed>0 and e.retired>0 and e.arrivals>20
 assert e.faults['CHG-04']=='CHARGING_FAILURE' and not ends
 assert len(completed)==e.completed and len(retired)==e.retired
 assert set(e.carriers)==seen-retired
 total=e.total;seen.clear();e.reset();assert e.run!=run and e.t==0 and e.total==total and ends==[run] and not e.faults

def test_retired_carrier_live_cache_and_sim_hour():
 events=[];e=Engine(emit=events.append);edge=Edge(':memory:',quiet=True)
 from telemetry import capture
 e.event('telemetry',data=capture(e));cid='CARRIER-0001';topic=edge.cfg['prefix']+'/telemetry/carrier/'+cid
 for event in events:edge.process(event)
 assert topic in edge.live
 e.t=3700;e.event('production_complete','STOCK-01',cid,data={'cycle_s':100});edge.process(events[-1]);e.event('carrier_retired','STOCK-01',cid);edge.process(events[-1]);assert topic not in edge.live
 r=edge.db.execute("select payload from outbox where topic like '%/production/simulation_hourly'").fetchone();assert json.loads(r[0])['data']=={'simulation_hour':1,'completed':1}
