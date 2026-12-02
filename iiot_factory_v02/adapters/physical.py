"""Read-only canonical telemetry adapter. No physical command path.
Not wired into material ownership: commissioning is required before live control of virtual cell.
"""
import time,json,queue,datetime,math
ASSETS={'CONV-P-01':('belt_running','pickup_present','drive_fault'),'ROBOT-P-01':('robot_busy','cycle_complete','robot_fault')}
class CellSource:
 def __init__(self,stale_s=3):self.stale_s=stale_s;self.latest={};self.seq={};self.received={};self.completions=0;self.invalid=0
 def accept(self,m,now=None):
  now=time.monotonic() if now is None else now
  try:
   a=m['asset_id'];seq=m['source_seq'];data=m['data'];assert a in ASSETS and type(seq)==int and seq>=0 and all(type(data.get(k))==bool for k in ASSETS[a]);assert seq>self.seq.get(a,-1)
   if 'joint_deg' in data:assert len(data['joint_deg'])==6 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in data['joint_deg'])
   if m.get('retained') or m.get('old'):return False
  except (KeyError,TypeError,AssertionError,ValueError):self.invalid+=1;return False
  prev=self.latest.get(a,{});self.seq[a]=seq;self.latest[a]=data;self.received[a]=now
  if a=='ROBOT-P-01' and prev.get('cycle_complete') is False and data['cycle_complete']:self.completions+=1
  return True
 def coherent(self,now=None):
  now=time.monotonic() if now is None else now
  return all(a in self.received and now-self.received[a]<=self.stale_s for a in ASSETS)
 def stale_assets(self,now=None):
  now=time.monotonic() if now is None else now
  return [a for a in ASSETS if a not in self.received or now-self.received[a]>self.stale_s]
class ReplayCellSource:
 def __init__(self,path):self.records=[json.loads(l) for l in open(path)];self.index=0
 def poll(self,elapsed):
  out=[]
  while self.index<len(self.records) and self.records[self.index]['at_s']<=elapsed:out.append(self.records[self.index]);self.index+=1
  return out
class MqttCellSource:
 def __init__(self,host,port,topics):
  import paho.mqtt.client as mqtt
  self.q=queue.Queue(maxsize=1000);self.dropped=0;self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,protocol=mqtt.MQTTv5)
  def connected(c,u,flags,reason,props):
   if reason==0:
    for t in topics:c.subscribe(t,qos=1)
  def message(c,u,m):
   try:
    d=json.loads(m.payload);d['retained']=m.retain;self.q.put_nowait(d)
   except (ValueError,queue.Full):self.dropped+=1
  self.client.on_connect=connected;self.client.on_message=message;self.client.connect_async(host,port);self.client.loop_start()
 def poll(self):
  out=[]
  while True:
   try:out.append(self.q.get_nowait())
   except queue.Empty:return out
 def close(self):self.client.disconnect();self.client.loop_stop()
