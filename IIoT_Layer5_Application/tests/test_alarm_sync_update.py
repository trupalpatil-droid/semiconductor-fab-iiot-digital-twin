import pathlib,sys,unittest,tempfile,json,time
from fastapi.testclient import TestClient
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from state import LiveState
from system_errors import SystemErrors
from server import create_app
WEB=json.loads((ROOT/'config/web.json').read_text());MQTT=json.loads((ROOT/'config/mqtt.json').read_text())
def msg(seq,data,run='run-a'):
    return {'schema_version':1,'message_id':str(seq)+str(data),'run_id':run,'sequence':seq,'simulation_time_s':seq,'timestamp_utc':'2026-11-30T19:00:00Z','data':data}
def alarm(a='a',status='ACTIVE'):
    return {'alarm_id':a,'incident_id':'i'+a,'asset_id':'AGV-01','status':status,'classification':'ACTUAL','onset_s':1}
def snap(*alarms):return {'active_alarms':list(alarms),'active_incidents':[{'incident_id':a['incident_id'],'alarm_ids':[a['alarm_id']]} for a in alarms]}
class UpdateTests(unittest.TestCase):
    def setUp(self):self.s=LiveState(WEB);self.s.connection('SUBSCRIBED')
    def test_retained_not_confirmation(self):
        self.s.ingest('system/alarm_snapshot',msg(2,snap(alarm())),True);self.assertFalse(self.s.snapshot()['meta']['alarm_synchronized'])
        self.s.ingest('system/alarm_snapshot',msg(2,snap(alarm())));self.assertTrue(self.s.snapshot()['meta']['alarm_synchronized']);self.assertEqual(len(self.s.alarms),1)
    def test_disconnect_recovery_and_delayed_open(self):
        self.s.ingest('alarms/actual',msg(1,alarm()));self.s.ingest('system/alarm_snapshot',msg(2,snap(alarm())))
        self.s.connection('DISCONNECTED','network');self.assertFalse(self.s.snapshot()['meta']['alarm_synchronized']);self.s.connection('SUBSCRIBED')
        self.s.ingest('system/alarm_snapshot',msg(5,snap()));self.assertFalse(self.s.alarms)
        self.s.ingest('alarms/actual',msg(3,alarm()));self.assertFalse(self.s.alarms)
        self.s.ingest('alarms/actual',msg(4,alarm(status='CLEARED')));self.assertEqual(self.s.alarms['a']['status'],'CLEARED')
        self.assertTrue(self.s.snapshot()['meta']['alarm_synchronized']);self.assertEqual(self.s.system_errors.reset(),2)
    def test_snapshot_does_not_overwrite_newer_event(self):
        self.s.ingest('alarms/actual',msg(8,alarm()));self.s.ingest('system/alarm_snapshot',msg(6,snap()));self.assertEqual(self.s.alarms['a']['status'],'ACTIVE')
    def test_invalid_and_expired_snapshot(self):
        self.s.ingest('system/alarm_snapshot',msg(2,{'active_alarms':[alarm()],'active_incidents':[]}));self.assertFalse(self.s.snapshot()['meta']['alarm_synchronized'])
        self.s.ingest('system/alarm_snapshot',msg(3,snap(alarm())));self.s.alarm_synced_at=time.monotonic()-20;self.assertFalse(self.s.snapshot()['meta']['alarm_synchronized'])
    def test_reset_persistence_and_no_fault_changes(self):
        with tempfile.TemporaryDirectory() as t:
            path=pathlib.Path(t)/'journal.sqlite';j=SystemErrors(path);j.observe('MQTT',True,'down');j.observe('MQTT',True,'down');j.observe('Azure',True,'down');j.observe('MQTT',False)
            self.assertEqual(j.reset(),1);self.assertEqual(j.reset(),0);j.db.close();j=SystemErrors(path);self.assertEqual(j.snapshot()['unacknowledged'],1);self.assertEqual(j.db.execute('select count(*) from audit').fetchone()[0],4);j.db.close()
        self.s.ingest('alarms/actual',msg(1,alarm()));self.s.system_errors.occurrence('test','event');client=TestClient(create_app(self.s,WEB,MQTT,{'enabled':False}));self.assertEqual(client.post('/api/system-errors/reset',json={}).status_code,403);r=client.post('/api/system-errors/reset',json={},headers={'Origin':'http://testserver'});self.assertEqual(r.json()['acknowledged'],1);self.assertEqual(self.s.alarms['a']['status'],'ACTIVE')
if __name__=='__main__':unittest.main()
