"""Optional, read-only lithography source controller; never writes to a PLC.
Live/replay are observation modes until physical carrier identity is commissioned.
"""
import time, copy, datetime
from shared import ROOT,config
from .physical import ASSETS,CellSource,MqttCellSource,ReplayCellSource
class Controller:
 def __init__(self,e):
  self.e=e;self.cfg=config('physical_tag_mapping.json');self.mode='simulated';self.requested='simulated';self.status='Simulated';self.adapter=None;self.cell=CellSource(self.cfg['stale_s']);self.stale=set();self.faults={};self.start=0;self.saved=None;self.last_data={};self.error=None;self.retry_at=0
 def request(self,value):
  if value not in ('simulated','mqtt','replay'):raise ValueError('Unknown source')
  self.requested=value;self.e.physical_hold=value!='simulated' or self.mode!='simulated';self.error=None;self.retry_at=0
 def event(self,event,asset,data=None,quality='good'):
  self.e.event(event,asset,data=data,source='physical' if self.mode=='mqtt' else 'replay',quality=quality)
 def close(self):
  if self.adapter and hasattr(self.adapter,'close'):self.adapter.close()
  self.adapter=None
 def reset(self):
  self.stale.clear();self.faults.clear();self.last_data.clear();self.saved=None;self.cell=CellSource(self.cfg['stale_s']);self.close();self.mode='simulated';self.requested='simulated';self.e.physical_hold=False;self.status='Simulated (new run)'
 def poll(self):
  e=self.e;c=e.cells[0];now=time.monotonic()
  if self.requested!=self.mode:
   if c['transfer'] or c['reserved'] or c['gripper'] or any(x in e.faults for x in ASSETS if x not in self.faults):self.status='Source change queued · waiting for idle cell';return
   if self.mode!='simulated':
    for a in self.stale:self.event('telemetry_fresh',a,{'reason':'source deselected'})
    for a,code in self.faults.items():e.faults.pop(a,None);self.event('fault_off',a,{'code':code,'reason':'source deselected'})
    if self.saved:c.update(copy.deepcopy(self.saved))
   self.close();self.stale.clear();self.faults.clear();self.last_data.clear();self.cell=CellSource(self.cfg['stale_s']);self.mode=self.requested;self.saved=None;self.start=now
   if self.mode=='simulated':e.physical_hold=False;self.status='Simulated';return
   self.saved={k:copy.deepcopy(c[k]) for k in ('joint_deg','tool','belt_running','pickup','entry','gripper')};e.physical_hold=True
   self.event('source_changed',c['id'],{'mode':self.mode,'ownership':'held pending commissioning'})
  if self.mode=='simulated':return
  if not self.adapter and now>=self.retry_at:
   try:
    self.adapter=MqttCellSource(self.cfg['host'],self.cfg['port'],list(self.cfg['topics'])) if self.mode=='mqtt' else ReplayCellSource(ROOT/'fixtures/physical_replay.jsonl');self.error=None
   except Exception as ex:self.error=str(ex);self.retry_at=now+5
  rows=self.adapter.poll() if self.mode=='mqtt' and self.adapter else self.adapter.poll(now-self.start) if self.adapter else []
  for m in rows:
   if self.mode=='mqtt':
    try:
     ts=datetime.datetime.fromisoformat(m['timestamp'].replace('Z','+00:00'));age=(datetime.datetime.now(datetime.timezone.utc)-ts).total_seconds()
     if not -1<=age<=self.cfg['stale_s']:continue
    except (KeyError,ValueError,TypeError,AttributeError):continue
   if self.cell.accept(m,now):
    a=m['asset_id'];d=self.cell.latest[a];self.event('physical_telemetry',a,{'signals':d,'source_seq':m['source_seq'],'timestamp':m.get('timestamp')});self.last_data[a]=copy.deepcopy(d)
  stale=set(self.cell.stale_assets(now))
  for a in stale-self.stale:self.event('telemetry_stale',a,{'last_receipt_monotonic':self.cell.received.get(a)},'unknown')
  for a in self.stale-stale:self.event('telemetry_fresh',a)
  self.stale=stale
  for a in ASSETS:
   if a in stale:continue
   d=self.cell.latest[a];flag=d['drive_fault'] if a.startswith('CONV') else d['robot_fault'];code='PHYSICAL_DRIVE_FAULT' if a.startswith('CONV') else 'PHYSICAL_ROBOT_FAULT'
   if flag and a not in self.faults:self.faults[a]=code;e.faults[a]=code;self.event('fault_on',a,{'code':code})
   if not flag and a in self.faults:self.faults.pop(a);e.faults.pop(a,None);self.event('fault_off',a,{'code':code})
  c['belt_running']=False;c['pickup']=False;c['entry']=False
  if not stale:
   d=self.cell.latest['CONV-P-01'];r=self.cell.latest['ROBOT-P-01'];c['belt_running']=d['belt_running'] and not d['drive_fault'];c['pickup']=d['pickup_present'];
   if 'joint_deg' in r:c['joint_deg']=[r['joint_deg'][i]+v for i,v in zip(self.cfg['joint_order'],self.cfg['joint_offsets_deg'])]
   if 'gripper_closed' in r:c['gripper']=r['gripper_closed']
   self.status=('Live MQTT' if self.mode=='mqtt' else 'Replay')+' · observation / carrier hold'
  else:self.status='Waiting / stale: '+', '.join(sorted(stale))
  if self.error:self.status='MQTT unavailable: '+self.error
 def metadata(self):return {'source':self.mode,'requested_source':self.requested,'source_status':self.status,'physical_stale':sorted(self.stale),'physical_signals':copy.deepcopy(self.last_data)}
