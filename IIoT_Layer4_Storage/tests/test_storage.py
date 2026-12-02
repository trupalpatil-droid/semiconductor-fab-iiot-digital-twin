import sys, pathlib, json, os, threading, socket, time, tempfile
from datetime import datetime, timezone
from contextlib import contextmanager
from unittest.mock import patch
from fastapi.testclient import TestClient
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'collector'),str(ROOT/'azure_server')]
from buffer import Buffer,Full
from normalize import normalize
from server import create_app,normalize_row,columns,cursor_encode,timestamp
import pytest
NOW=datetime.now(timezone.utc).isoformat()
def envelope(topic='alarms/actual',seq=1,d=None):return {'schema_version':1,'run_id':'run1','message_id':f'run1:{seq}:{topic}','sequence':seq,'timestamp_utc':NOW,'simulation_time_s':seq,'asset_id':'AGV-01','source':'simulated','quality':'good','data':d or {'asset_id':'CONV-P-01','classification':'ACTUAL','status':'ACTIVE','alarm_id':'a','incident_id':'i','lifecycle_action':'OPEN'}}
def samples(times):return envelope('history/telemetry',max(times)+10,{'samples':[{'seq':i+1,'sim_s':t,'utc':NOW,'source':'simulated','quality':'good','data':{'production':{'completed':i,'wip':2},'assets':[{'asset_id':'AGV-01','type':'agv','position_m':[1,2,0],'battery_percent':85,'state':'TRAVEL','joint_deg':[5]*6},{'asset_id':'ROBOT-P-01','type':'robot','state':'ACTIVE','joint_deg':[3]*6},{'asset_id':'CHG-01-B01','type':'charging','occupied':True,'agv_id':'AGV-01'},{'asset_id':'CARRIER-0001','type':'carrier','owner':'AGV-01','stage':1,'status':'WIP'}]}} for i,t in enumerate(times)]})
class MemoryDB:
    def __init__(self):self.records={};self.fail=False
    def ingest(self,rows):
        if self.fail:raise RuntimeError('failed commit')
        for r in rows:self.records.setdefault(r[0],r)
    def runs(self,limit):return [{'run_id':r,'started_utc':None,'ended_utc':None,'status':'UNKNOWN'} for r in sorted({r[3] for r in self.records.values()})][:limit]
    def query(self,f,after,limit):
        ds,run,asset,fr,to=f;out=[]
        for rid,d,t,r,a,rel,p in self.records.values():
            if d!=ds or (run and r!=run) or (asset and asset!=a and asset not in rel) or (fr and t<timestamp(fr)) or (to and t>=timestamp(to)) or (after and (t,rid)<=after):continue
            out.append((t,rid,p))
        return sorted(out)[:limit]
@pytest.fixture
def spool(tmp_path):return Buffer(tmp_path/'spool.sqlite')
@pytest.fixture
def api():
    db=MemoryDB();return db,TestClient(create_app(db,'read','write',False))
def test_alarm_replay(spool):
    msg=envelope();spool.put('alarms/actual',msg);spool.put('alarms/actual',msg)
    rows=spool.batch();assert len(rows)==1 and rows[0][1]['asset_id']=='CONV-P-01'
    spool.done([rows[0][0]]);assert spool.stats()==(0,0)
def test_snapshot_intervals(spool):
    spool.put('history/telemetry',samples(list(range(21))))
    rows=[r for _,r in spool.batch()];agv=[r for r in rows if r['asset_id']=='AGV-01'];robot=[r for r in rows if r['asset_id']=='ROBOT-P-01'];assert [r['simulation_time_s'] for r in agv]==[0,5,10,15,20];assert [r['simulation_time_s'] for r in robot]==[0,10,20];assert not any('joint_deg' in r for r in rows);assert len([r for r in rows if r['dataset']=='production'])==3
    before=spool.stats();spool.put('history/telemetry',samples(list(range(21))));assert spool.stats()==before
def test_capacity_rollback(tmp_path):
    b=Buffer(tmp_path/'small.sqlite',limit=10)
    with pytest.raises(Full):b.put('history/telemetry',samples([0]))
    assert b.stats()==(0,0) and b.db.execute('select count(*) from sampling').fetchone()[0]==0
    b.limit=100000;b.put('history/telemetry',samples([0]));assert b.stats()[0]>0
def test_restart(tmp_path):
    p=tmp_path/'spool.sqlite';b=Buffer(p);b.put('alarms/actual',envelope());b.db.close();b=Buffer(p);assert b.stats()[0]==1

def test_event_datasets(spool):
    msg=envelope('events/production',5,{'event':'production_complete','carrier':'CARRIER-1','transfer':'T1','data':{'cycle_s':34,'run_completed':2}});spool.put('events/production',msg)
    assert {r['dataset'] for _,r in spool.batch()}=={'production','carriers','transfers'}

def test_api_auth_and_commit(api,spool):
    db,c=api;spool.put('alarms/actual',envelope());rows=[r for _,r in spool.batch()];payload={'records':rows}
    assert c.post('/api/v1/ingest',json=payload,headers={'Authorization':'Bearer read'}).status_code==401
    db.fail=True;assert c.post('/api/v1/ingest',json=payload,headers={'Authorization':'Bearer write'}).status_code==503
    db.fail=False
    for _ in range(2):assert c.post('/api/v1/ingest',json=payload,headers={'Authorization':'Bearer write'}).json()['accepted']==1
    assert len(db.records)==1
    assert c.get('/api/v1/history/runs').status_code==401
    assert c.get('/api/v1/history/runs',headers={'Authorization':'Bearer read'}).json()['runs'][0]['run_id']=='run1'
def test_pagination(api,spool):
    db,c=api
    for i in range(1,6):spool.put('alarms/actual',envelope(seq=i))
    db.ingest([normalize_row(r) for _,r in spool.batch()]);headers={'Authorization':'Bearer read'};p={'dataset':'alarms','limit':2,'asset_id':'CONV-P-01'};allrows=[]
    for _ in range(3):
        r=c.get('/api/v1/history/query',params=p,headers=headers).json();allrows+=r['rows'];p['cursor']=r['next_cursor'];
        if p['cursor']:assert len(p['cursor'])<512
    assert len(allrows)==5 and len({r['message_id'] for r in allrows})==5 and p['cursor'] is None
    p['cursor']='tampered';assert c.get('/api/v1/history/query',params=p,headers=headers).status_code==400

def test_filters_and_empty(api):
    db,c=api;h={'Authorization':'Bearer read'}
    for ds in ('alarms','production','telemetry','incidents','carriers','transfers','sensor_events','kpis','charging'):
        data=c.get('/api/v1/history/query',params={'dataset':ds},headers=h).json();assert data['rows']==[] and data['columns'] and data['next_cursor'] is None
    assert c.get('/api/v1/history/query',params={'dataset':'alarms','from_utc':'bad'},headers=h).status_code==400

def test_columns():
    c={x['key']:x for x in columns([{'timestamp_utc':NOW,'battery_percent':85.1,'occupied':True,'alarm_ids':['a']}],'charging')};assert c['battery_percent']['type']=='number' and c['occupied']['type']=='boolean' and c['timestamp_utc']['type']=='datetime' and c['alarm_ids']['type']=='json'
def test_sensor_and_related_asset(spool):
    msg=envelope('events/sensor',6,{'event':'sensor_change','carrier':None,'transfer':None,'data':{'signal':'pickup','value':True}});spool.put('events/sensor',msg)
    r=spool.batch()[0][1];assert r['dataset']=='sensor_events' and r['signal']=='pickup' and r['value'] is True

def test_observed_origin_and_charging():
    from observations import update
    a={'type':'agv','simulation_time_s':0,'state':'PARKED','position_x_m':8,'position_y_m':17,'destination':None};old=update(a,None);assert a['previous_stop_observed'] is None
    b={'type':'agv','simulation_time_s':1,'state':'EXITING','position_x_m':8,'position_y_m':17,'destination':['cell',0]};update(b,old);assert b['destination_id']=='PROCESS-01' and b['previous_stop_observed']=='CHG-01-B01'
    c={'type':'charging','simulation_time_s':0,'agv_id':'AGV-01','occupied':True,'battery_percent':50};s=update(c,None);assert c['current_session_partial'] is True
    d={'type':'charging','simulation_time_s':12,'occupied':False};update(d,s);assert d['observed_session_duration_s']==12 and d['session_partial'] is True
