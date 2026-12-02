"""Self-contained contract, ordering, projection, API and WebSocket tests."""
import json, os, sys, time, threading, unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from state import LiveState, dest, EXPECTED
from server import create_app, config
from history import HistoryClient, HistoryError

WEB=config('web.json');MQTT=config('mqtt.json');HIST=config('history.json')

def msg(seq,d,run='run-a',t=None,wall=None):
    return {'schema_version':1,'message_id':f'{run}:{seq}:{d.get("asset_id",d.get("event",""))}:{d.get("alarm_id","")}','run_id':run,'sequence':seq,'timestamp_utc':wall or '2026-01-01T00:00:00+00:00','simulation_time_s':float(seq if t is None else t),'source':'simulated','quality':'good','data':d}
def agv(**kw):return {'asset_id':'AGV-01','type':'agv','state':'PARKED','position_m':[8,17,0],'destination':None,'heading_deg':0,'battery_percent':90,'fault_active':False,**kw}
def event(seq,ev,asset,carrier=None,data=None,run='run-a',t=None):return msg(seq,{'event':ev,'asset':asset,'carrier':carrier,'transfer':None,'data':data or {}},run,t)

class StateTests(unittest.TestCase):
    def setUp(self):self.s=LiveState(dict(WEB));self.s.connection('SUBSCRIBED')
    def test_destination_mapping(self):
        self.assertEqual(dest(['cell',0]),'PROCESS-01');self.assertEqual(dest(['cell',7]),'STOCK-04');self.assertEqual(dest(['bay',11]),'CHG-04-B03');self.assertIsNone(dest(['cell',8]))
    def test_live_origin_and_stale_sequence(self):
        self.s.ingest('telemetry/agv/AGV-01',msg(1,agv()))
        self.s.ingest('telemetry/agv/AGV-01',msg(2,agv(state='EXITING',destination=['cell',4])))
        self.s.ingest('telemetry/agv/AGV-01',msg(1,agv(battery_percent=10)))
        a=self.s.snapshot()['assets'][0];self.assertEqual(a['previous_stop'],'CHG-01-B01');self.assertEqual(a['next_destination'],'STOCK-01');self.assertEqual(a['battery_percent'],90)
    def test_midroute_origin_not_invented(self):
        self.s.ingest('telemetry/agv/AGV-01',msg(1,agv(state='TRAVEL',position_m=[20,20,0],destination=['cell',2])))
        self.assertIsNone(self.s.snapshot()['assets'][0]['previous_stop'])
    def test_alarm_lifecycle_and_out_of_order(self):
        a={'alarm_id':'a','asset_id':'AGV-01','classification':'ACTUAL','incident_id':'i','status':'ACTIVE','onset_s':1}
        self.s.ingest('alarms/actual',msg(3,{**a,'status':'CLEARED','clearance_s':3}));self.s.ingest('alarms/actual',msg(1,a));self.s.ingest('alarms/actual',msg(1,a));r=self.s.snapshot();self.assertEqual(r['kpi']['active_alarms'],0);self.assertEqual(r['alarms'][0]['status'],'CLEARED');self.assertEqual(r['meta']['duplicates'],1)
    def test_run_switch_ignores_old_reliable(self):
        self.s.ingest('telemetry/agv/AGV-01',msg(9,agv()));self.s.ingest('system/run',msg(1,{'status':'STARTED'},run='run-b',wall='2026-01-01T00:01:00+00:00'));self.s.ingest('system/heartbeat',msg(10,{'completed':99}));r=self.s.snapshot();self.assertEqual(r['meta']['run_id'],'run-b');self.assertFalse(r['assets']);self.assertNotIn('completed',r['production'])
    def test_carrier_retire_tombstone(self):
        d={'asset_id':'CARRIER-0001','type':'carrier','status':'COMPLETE','stage':5,'owner':'STOCK-01','position_m':[9,2,1]};self.s.ingest('telemetry/carrier/CARRIER-0001',msg(1,d));self.s.ingest('events/equipment',event(2,'carrier_retired','STOCK-01','CARRIER-0001',{'cycle_s':25}));self.s.ingest('telemetry/carrier/CARRIER-0001',msg(1,d));r=self.s.snapshot();self.assertFalse(r['assets']);self.assertEqual(r['retired_carriers'][0]['status'],'RETIRED')
    def test_completion_dedupe_and_bucket(self):
        m=event(10,'production_complete','STOCK-01','CARRIER-0001',{'cycle_s':120,'run_completed':1});self.s.ingest('events/production',m);self.s.ingest('events/production',m);self.s.ingest('production/simulation_hourly',msg(11,{'simulation_hour':0,'completed':1}));r=self.s.snapshot();self.assertEqual(r['kpi']['cycle_count'],1);self.assertEqual(r['kpi']['cycle_s'],120);self.assertEqual(r['simulation_hours'][0]['completed'],1)
    def test_summary_field_sequence_independence(self):
        self.s.ingest('system/heartbeat',msg(100,{'completed':5,'deliveries':22}));self.s.ingest('production/realtime',msg(90,{'completed':4,'wip':10}));self.assertEqual(self.s.snapshot()['production'],{'completed':5,'deliveries':22,'wip':10})
    def test_connection_stale_and_missing_data(self):
        self.s.ingest('system/connection',{'online':True},True);self.assertFalse(self.s.snapshot()['meta']['fresh']);self.s.ingest('telemetry/agv/AGV-01',msg(1,agv()));self.assertTrue(self.s.snapshot()['meta']['fresh']);self.s.connection('DISCONNECTED');self.assertTrue(self.s.snapshot()['assets'][0]['stale'])
    def test_joint_estimate_and_missing_orientation(self):
        r={'asset_id':'ROBOT-P-01','type':'robot','joint_deg':[0]*6};self.s.ingest('telemetry/robot/ROBOT-P-01',msg(1,r));self.s.ingest('telemetry/robot/ROBOT-P-01',msg(2,{**r,'joint_deg':[10]*6}));a=self.s.snapshot()['assets'][0];self.assertEqual(a['joint_velocity_deg_s_est'],[10]*6);self.assertNotIn('orientation',a)
    def test_bounded_trend(self):
        s=LiveState({**WEB,'trend_points':3,'trend_interval_sim_s':1});s.connection('SUBSCRIBED')
        for i in range(1,10):s.ingest('telemetry/agv/AGV-01',msg(i,agv()));s.snapshot()
        self.assertEqual(len(s.asset_detail('AGV-01')['trend']),3);self.assertEqual(len(s.snapshot()['trend']),3)
    def test_malformed_and_wrong_asset(self):
        self.s.ingest('telemetry/agv/AGV-01',{'data':{}});self.s.ingest('telemetry/agv/X',msg(1,agv(asset_id='X')));r=self.s.snapshot();self.assertEqual(r['meta']['invalid'],1);self.assertFalse(r['assets'])

class ApiTests(unittest.TestCase):
    def test_live_and_websocket(self):
        s=LiveState(WEB);s.connection('SUBSCRIBED');s.ingest('telemetry/agv/AGV-01',msg(1,agv()))
        with TestClient(create_app(s,WEB,MQTT,HIST)) as c:
            self.assertEqual(c.get('/').status_code,200);self.assertEqual(c.get('/static/app.js').status_code,200);self.assertEqual(c.get('/api/settings').json()['layout']['expected']['AGV-01'],'agv');self.assertEqual(c.get('/api/history/runs').status_code,503);self.assertEqual(c.get('/api/live').json()['assets'][0]['asset_id'],'AGV-01')
            with c.websocket_connect('/ws') as ws:self.assertEqual(ws.receive_json()['assets'][0]['asset_id'],'AGV-01')
    def test_optional_auth(self):
        with TestClient(create_app(LiveState(WEB),{**WEB,'require_login':True},MQTT,HIST,password='test-secret')) as c:
            self.assertEqual(c.get('/').status_code,401);self.assertEqual(c.get('/',auth=('viewer','test-secret')).status_code,200)
    def test_history_contract_http(self):
        class Stub(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                if self.path.startswith('/api/v1/history/runs?'):out={'schema_version':1,'runs':[{'run_id':'r1','started_utc':'2026-01-01T00:00:00Z'}]}
                elif self.path.startswith('/api/v1/history/query?') and 'dataset=telemetry' in self.path and 'asset_id=AGV-01' in self.path:out={'schema_version':1,'columns':[{'key':'simulation_time_s','label':'Simulation time','type':'number','unit':'s'},{'key':'battery_percent','label':'Battery','type':'number','unit':'%'}],'rows':[{'simulation_time_s':0,'battery_percent':90},{'simulation_time_s':10,'battery_percent':89}],'next_cursor':None}
                else:self.send_error(400);return
                b=json.dumps(out).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
        h=ThreadingHTTPServer(('127.0.0.1',0),Stub);threading.Thread(target=h.serve_forever,daemon=True).start()
        try:
            cfg={**HIST,'enabled':True,'base_url':f'http://127.0.0.1:{h.server_port}'}
            with TestClient(create_app(LiveState(WEB),WEB,MQTT,cfg)) as c:
                self.assertTrue(c.get('/api/settings').json()['history_enabled']);self.assertEqual(c.get('/api/history/runs').json()['runs'][0]['run_id'],'r1');v=c.get('/api/history/query?dataset=telemetry&asset_id=AGV-01');self.assertEqual(v.status_code,200,v.text);self.assertEqual(len(v.json()['rows']),2);self.assertEqual(c.get('/api/history/query?dataset=bad').status_code,400)
        finally:h.shutdown();h.server_close()
if __name__=='__main__':unittest.main(verbosity=2)
