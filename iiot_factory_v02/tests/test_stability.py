import json, socket, threading, time
from edge_processor import Edge, Handler, Server
from transport import Journal
from shared import config
from simulation import Engine
from telemetry import capture

def wait_for(predicate, timeout=20):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  if predicate():return
  time.sleep(.02)
 raise AssertionError('timeout waiting for pipeline')

def test_tcp_trial_reclamation_and_reconnect(tmp_path):
 cfg=config('mqtt.json');cfg.update(trial_mode=True,enabled=False)
 edge=Edge(tmp_path/'edge.sqlite',cfg,quiet=True)
 server=Server(('127.0.0.1',0),Handler);server.edge=edge
 thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
 journal=Journal(tmp_path/'sim.sqlite',port=server.server_address[1]);engine=Engine(emit=journal.emit)
 try:
  for i in range(1000):
   engine.step()
   if i%5==0:engine.event('telemetry',data=capture(engine))
  def drained():
   with edge.lock:return edge.state(engine.run)['seq']==engine.seq
  wait_for(drained)
  import sqlite3
  def empty():
   with sqlite3.connect(journal.path) as db:return db.execute('select count(*) from journal').fetchone()[0]==0
  wait_for(empty)
  with edge.lock:
   assert edge.db.execute('select count(*) from raw').fetchone()[0]==0
   assert edge.db.execute('select count(*) from outbox').fetchone()[0]==0
  # Duplicate after raw deletion still deduplicated by committed sequence.
  assert edge.process({'run_id':engine.run,'seq':1,'sim_s':0,'utc':'x','asset':'x','event':'x','source':'simulated','quality':'good','data':{}}) is False
  # Drop TCP before reading reply; server must survive and accept subsequent traffic.
  with socket.create_connection(server.server_address) as sock:sock.sendall(b'{"bad":true}\n')
  engine.event('heartbeat',data={});wait_for(drained);wait_for(empty)
 finally:
  journal.close();server.shutdown();server.server_close();edge.db.close()

def test_trial_history_backlog_limit(tmp_path):
 cfg=config('mqtt.json');cfg.update(trial_mode=True,enabled=True,trial_history_pending_batches=2)
 edge=Edge(tmp_path/'edge.sqlite',cfg,quiet=True);edge.status='CONNECTED'
 events=[];e=Engine(emit=events.append)
 for i in range(40):e.event('telemetry',data=capture(e))
 for event in events:edge.process(event)
 assert edge.db.execute("select count(*) from outbox where topic like '%/history/telemetry'").fetchone()[0]==2
 assert edge.dropped_history==2
 assert edge.db.execute('select count(*) from raw').fetchone()[0]==0
 edge.db.close()
