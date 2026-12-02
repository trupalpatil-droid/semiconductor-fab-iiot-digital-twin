import sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from edge_processor import Edge

def test_snapshot_tracks_active_fault_and_recovery(tmp_path):
    edge=Edge(tmp_path/'edge.sqlite',quiet=True)
    def ev(seq,event,data):return dict(run_id='r',seq=seq,sim_s=seq,utc='2026-11-30T19:00:00Z',asset='AGV-01',event=event,source='simulated',quality='good',data=data)
    assert edge.alarm_snapshot() is None
    edge.process(ev(1,'fault_on',{'code':'TEST'}));s=json.loads(edge.alarm_snapshot());assert s['sequence']==1 and len(s['data']['active_alarms'])==1 and len(s['data']['active_incidents'])==1
    edge.process(ev(2,'fault_off',{}));s=json.loads(edge.alarm_snapshot());assert s['sequence']==2 and not s['data']['active_alarms'] and not s['data']['active_incidents']
    edge.db.close();edge=Edge(tmp_path/'edge.sqlite',quiet=True);assert json.loads(edge.alarm_snapshot())['sequence']==2;edge.db.close()
