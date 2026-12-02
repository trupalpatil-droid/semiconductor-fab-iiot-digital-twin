"""Optional regression against the existing updated Layers 1/2 and Layer 5 checkout.
Usage: python tests/verify_existing_edge.py /path/to/iiot_factory_v02 /path/to/IIoT_Layer5_Application
Runs an accelerated engine and consumes its actual serialized MQTT outbox (no broker).
"""
import sys, pathlib, tempfile, json, collections, importlib.util, os
from unittest.mock import patch
root=pathlib.Path(__file__).resolve().parents[1];base=pathlib.Path(sys.argv[1]).resolve();l5=pathlib.Path(sys.argv[2]).resolve()
sys.path[:0]=[str(base),str(root/'collector'),str(root/'azure_server'),str(root/'tests')]
from simulation import Engine
from telemetry import capture
from edge_processor import Edge
from shared import config
from buffer import Buffer
from server import create_app,normalize_row
from test_storage import MemoryDB
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as t:
    cfg=config('mqtt.json');cfg.update(enabled=True,trial_mode=False);edge=Edge(str(pathlib.Path(t)/'edge.db'),cfg,quiet=True);spool=Buffer(pathlib.Path(t)/'spool.db');engine=Engine(emit=edge.process);messages=0;counts=collections.Counter();db=MemoryDB()
    def drain():
        global messages
        for topic,payload in edge.db.execute('select topic,payload from outbox order by rowid'):
            spool.put(topic.removeprefix(cfg['prefix']+'/'),json.loads(payload));messages+=1
        with edge.db:edge.db.execute('delete from outbox')
        while rows:=spool.batch():
            db.ingest([normalize_row(r) for _,r in rows]);counts.update(r['dataset'] for _,r in rows);spool.done([i for i,_ in rows])
    # 30 simulated minutes, exact 20 ms engine tick; sample every simulated second for this regression.
    for i in range(90000):
        engine.step()
        if i%50==0:engine.event('telemetry',data=capture(engine))
        if i==5000:engine.fault('CONV-P-01','MOTOR_FAILURE')
        if i==5500:engine.fault('CONV-P-01')
        if i%500==0:drain()
    drain()
    assert engine.completed>0,engine.completed
    assert all(counts[d]>0 for d in ('alarms','production','carriers','transfers','telemetry','kpis','charging','incidents')),counts
    assert any(r[-1].get('lifecycle_action')=='CLEAR' for r in db.records.values())
    assert any(r[-1].get('event')=='production_complete' for r in db.records.values())
    assert spool.stats()==(0,0)
    # Exercise the actual unchanged Layer 5 HistoryClient over an in-process HTTP transport.
    spec=importlib.util.spec_from_file_location('existing_history',l5/'history.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    client=TestClient(create_app(db,'read-token','write-token',False))
    class Reply:
        def __init__(self,content):self.content=content
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def read(self,n):return self.content[:n]
    class Opener:
        def open(self,req,timeout):
            import urllib.parse
            url=urllib.parse.urlsplit(req.full_url);r=client.get(url.path+'?'+url.query,headers=dict(req.header_items()));r.raise_for_status();return Reply(r.content)
    with patch.dict(os.environ,{'IIOT_HISTORY_TOKEN':'read-token'}),patch.object(mod.urllib.request,'build_opener',return_value=Opener()):
        h=mod.HistoryClient({'enabled':True,'base_url':'https://example.invalid','token_env':'IIOT_HISTORY_TOKEN','verify_tls':True})
        runs=h.get('runs',{'limit':100});assert runs['runs'][0]['run_id']==engine.run
        p={'dataset':'carriers','limit':10,'run_id':engine.run};first=h.get('query',p);assert len(first['rows'])==10 and first['next_cursor'];second=h.get('query',{**p,'cursor':first['next_cursor']});assert first['rows']!=second['rows']
        for ds in mod.DATASETS:assert h.get('query',{'dataset':ds,'limit':10})['schema_version']==1
    print('Existing edge outbox messages:',messages,'; completed carriers:',engine.completed)
    print('Historical rows by dataset:',dict(sorted(counts.items())))
    print('Unchanged Layer 5 HistoryClient: runs, all nine datasets, pagination PASS (in-process HTTP adapter; no TLS/network test).')
