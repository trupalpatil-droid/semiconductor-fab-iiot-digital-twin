"""Deterministic material handling model; X/Y floor, Z up. All distances in metres."""
import math, random, copy
from shared import utc, uid, config
NAMES=['Lithography','Plasma etching','CVD deposition','CMP polishing']
FAULTS={'process':['PROCESS_INTERRUPTED','STAGE_FAULT','PRESSURE_FAULT','POWER_FAULT','TEMPERATURE_FAULT','FLOW_FAULT','PLATEN_FAULT'], 'stocker':['STORAGE_FAILURE','SLOT_SENSOR_FAILURE'], 'conveyor':['MOTOR_FAILURE','BELT_JAM','PICKUP_SENSOR_FAILURE'], 'robot':['GRIPPER_FAILURE','JOINT_FAULT','MOTION_TIMEOUT'], 'agv':['DRIVE_FAILURE','NAVIGATION_FAULT','LOW_BATTERY'], 'charging':['CHARGING_FAILURE','CONNECTION_FAILURE']}
# Rounded clockwise loop: 2.5 m radius, arc-length parameterization.
RADIUS=2.5
ARC=math.pi*RADIUS/2
LONG=40-2*RADIUS
SHORT=12-2*RADIUS
LENGTH=2*(LONG+SHORT)+4*ARC
SOUTH_START=LONG+2*ARC+SHORT

def lane_s(x,north):
 return x-(4+RADIUS) if north else SOUTH_START+(44-RADIUS)-x

def loop_pos(s):
 s%=LENGTH
 if s<LONG:return (4+RADIUS+s,20,0)
 s-=LONG
 if s<ARC:
  a=s/RADIUS;return (44-RADIUS+RADIUS*math.sin(a),20-RADIUS+RADIUS*math.cos(a),-math.degrees(a))
 s-=ARC
 if s<SHORT:return (44,20-RADIUS-s,-90)
 s-=SHORT
 if s<ARC:
  a=s/RADIUS;return (44-RADIUS+RADIUS*math.cos(a),8+RADIUS-RADIUS*math.sin(a),-90-math.degrees(a))
 s-=ARC
 if s<LONG:return (44-RADIUS-s,8,180)
 s-=LONG
 if s<ARC:
  a=s/RADIUS;return (4+RADIUS-RADIUS*math.sin(a),8+RADIUS-RADIUS*math.cos(a),-180-math.degrees(a))
 s-=ARC
 if s<SHORT:return (4,8+RADIUS+s,90)
 s-=SHORT
 a=s/RADIUS;return (4+RADIUS-RADIUS*math.cos(a),20-RADIUS+RADIUS*math.sin(a),90-math.degrees(a))

def dist(a,b):return math.hypot(a[0]-b[0],a[1]-b[1])
def lerp(a,b,t):return [x+(y-x)*t for x,y in zip(a,b)]
def smooth(t):return t*t*(3-2*t)
def turn_towards(a,target,dt):
 delta=(target-a['heading']+180)%360-180
 a['heading']+=max(-90*dt,min(90*dt,delta))
 return abs(delta)<=90*dt

def cell_geometry(i):
 north=i<4; x=9+10*(i%4); sign=1 if north else -1; y=20 if north else 8
 return {'id':('PROCESS' if north else 'STOCK')+f'-{i%4+1:02}', 'name':NAMES[i] if north else f'Stocker {i-3}', 'x':x,'y':y+sign*5.7,'sign':sign,'s':lane_s(x,north),'dock':[x,y+sign*1.9,.65], 'belt':[x-.95,y+sign*3.25,.90], 'robot':[x+.45,y+sign*3.05,0], 'machine':[x,y+sign*5.7,0]}
CELLS=[cell_geometry(i) for i in range(8)]
# Bays inside loop: six each row, separated by 3.3m. Four banks of three.
BAYS=[]
for i in range(12):
 north=i<6;x=8+6.4*(i%6);y=20 if north else 8;sign=-1 if north else 1
 BAYS.append({'id':f'CHG-{i//3+1:02}-B{i%3+1:02}','station':f'CHG-{i//3+1:02}','s':lane_s(x,north),'pos':[x,y+sign*3.0,0]})

class Engine:
 def __init__(self,cfg=None,emit=None):
  self.cfg=cfg or config('factory.json');self.sink=emit or (lambda x:None);self.rng=random.Random(self.cfg['seed']);self.total=0;self.physical_hold=False;self.reset()
 def event(self,event,asset='FACTORY-01',carrier=None,transfer=None,data=None,source='simulated',quality='good'):
  self.seq+=1;self.sink({'v':1,'run_id':self.run,'seq':self.seq,'sim_s':round(self.t,4),'utc':utc(),'asset':asset,'event':event,'source':source,'quality':quality,'carrier':carrier,'transfer':transfer,'data':copy.deepcopy(data or {})})
 def reset(self):
  if hasattr(self,'run'):
   self.event('run_end',data={'completed':self.completed,'interrupted':[c['id'] for c in self.carriers.values() if c['stage']<5]})
  self.run=uid();self.seq=0;self.t=0.;self.tick=0;self.completed=0;self.deliveries=0;self.faults={};self.cells=[];self.agvs=[];self.carriers={};self.transfers={};self.violations=[];self.spur=None;self.pending={};self.next_transfer=0;self.next_carrier=0;self.arrivals=0;self.retired=0;self.next_arrival=0
  for i,g in enumerate(CELLS):
   suffix=('P' if i<4 else 'S')+f'-{i%4+1:02}'
   self.cells.append(dict(g,robot_id='ROBOT-'+suffix,conv_id='CONV-'+suffix,slots=[None]*(1 if i<4 else self.cfg['stock_capacity']),reserved=None,transfer=None,state='IDLE',dwell=0,processed=0,received=0,dispatched=0,robot_cycles=0,belt_count=0,operating_s=0.,idle_s=0.,blocked_s=0.,fault_s=0.,joint_deg=[0]*6,tool=[g['robot'][0]-.2,g['robot'][1],1.8],gripper=False,belt_running=False,pickup=False,entry=False))
  for c in self.cells:c['joint_deg']=self.ik(c,c['tool'])
  for i in range(10):
   b=BAYS[i];self.agvs.append(dict(id=f'AGV-{i+1:02}',s=b['s'],pos=b['pos'][:],heading=0.,velocity=0.,acceleration=0.,distance=0.,state='PARKED',bay=i,cell=None,target=None,carrier=None,job=None,battery=self.rng.uniform(*self.cfg['initial_battery_percent']),deliveries=0,operating_s=0.,idle_s=0.,wait_reason=None,path=None))
  for i in range(self.cfg['initial_carriers']):
   self.add_carrier(4+i%4,announce=False)
  self.next_arrival=self.rng.uniform(*self.cfg.get('carrier_arrival_interval_s',[35,55]))
  self.event('run_start',data={'seed':self.cfg['seed'],'inventory':len(self.carriers),'continuous_mode':self.cfg.get('continuous_mode',False)})
  if self.cfg.get('continuous_mode',False):
   for car in self.carriers.values():self.event('carrier_arrived',car['owner'],car['id'],data={'slot':car['slot'],'initial':True})
 def add_carrier(self,i,announce=True):
  c=self.cells[i];slot=c['slots'].index(None);self.next_carrier+=1;cid=f'CARRIER-{self.next_carrier:04}';c['slots'][slot]=cid;self.carriers[cid]={'id':cid,'owner':c['id'],'cell':i,'slot':slot,'stage':0,'status':'RAW','pos':self.slot_pos(c,slot),'created_s':None,'completed_s':None,'history':[],'reserved':False};self.arrivals+=1
  if announce:self.event('carrier_arrived',c['id'],cid,data={'slot':slot,'initial':False})
 def inventory_step(self):
  for cid,car in list(self.carriers.items()):
   if car['status']!='COMPLETE' or car['reserved'] or self.t-car['completed_s']<self.cfg.get('completed_carrier_retention_s',60):continue
   c=self.cells[car['cell']]
   if c['transfer'] or c['reserved'] or c['id'] in self.faults:continue
   assert c['slots'][car['slot']]==cid
   self.event('carrier_retired',c['id'],cid,data={'slot':car['slot'],'completed_s':car['completed_s'],'cycle_s':car['completed_s']-car['created_s']});c['slots'][car['slot']]=None;del self.carriers[cid];self.retired+=1
  if self.t>=self.next_arrival:
   if len(self.carriers)<self.cfg.get('max_active_carriers',20):
    options=[i for i in range(4,8) if self.cells[i]['reserved'] is None and self.cells[i]['transfer'] is None and self.cells[i]['id'] not in self.faults and self.cells[i]['slots'].count(None)>1]
    if options:self.add_carrier(min(options,key=lambda i:(sum(x is not None for x in self.cells[i]['slots']),i)))
   self.next_arrival=self.t+self.rng.uniform(*self.cfg.get('carrier_arrival_interval_s',[35,55]))
 def slot_pos(self,c,k):
  if c['sign']==1:return [c['x'],c['y'],1.0]
  return [c['x']-1.5+(k%4)*.9,c['y']-c['sign']*1.35,.65+(k//4)*.7]
 def fault(self,asset,code=None):
  if asset not in self.asset_types():raise ValueError('unknown asset')
  if code is None:
   if asset in self.faults:self.event('fault_off',asset,data={'code':self.faults.pop(asset)})
  elif code not in FAULTS[self.asset_types()[asset]]:raise ValueError('invalid fault code')
  elif asset not in self.faults:self.faults[asset]=code;self.event('fault_on',asset,data={'code':code})
 def asset_types(self):
  d={}
  for c in self.cells:d.update({c['id']:'process' if c['sign']==1 else 'stocker',c['robot_id']:'robot',c['conv_id']:'conveyor'})
  d.update({a['id']:'agv' for a in self.agvs});d.update({b['station']:'charging' for b in BAYS});return d
 def occupied_bays(self):return {a['bay'] for a in self.agvs if a['bay'] is not None}
 def available_dest(self,car):
  stage=car['stage']
  if stage<4: options=[stage]
  else:options=list(range(4,8))
  return next((i for i in options if not (i==0 and self.physical_hold) and self.cells[i]['reserved'] is None and self.cells[i]['transfer'] is None and None in self.cells[i]['slots'] and self.cells[i]['id'] not in self.faults),None)
 def dispatch(self):
  for a in self.agvs:
   if a['state'] not in ('PARKED','DOCKED') or a['job'] or a['carrier'] or a['id'] in self.faults:continue
   if a['battery']<self.cfg['low_battery_percent'] or (a['state']=='PARKED' and a['battery']<self.cfg['charge_target_percent'] and a.get('charging_required')):
    a['charging_required']=True
    if a['state']=='DOCKED':self.park(a)
    continue
   a['charging_required']=False
   candidates=[]
   for car in self.carriers.values():
    if car['stage']>=5 or car['reserved'] or car['cell'] is None:continue
    src=car['cell'];c=self.cells[src]
    if src==0 and self.physical_hold:continue
    if c['reserved'] is not None or c['transfer'] is not None or c['id'] in self.faults:continue
    if src<4 and c['state']!='READY':continue
    dst=self.available_dest(car)
    if dst is None or dst==src:continue
    candidates.append((0 if src<4 else 1,int(car['id'].split('-')[-1]),src,dst))
   if not candidates:
    if a['state']=='DOCKED':self.park(a)
    continue
   _,num,src,dst=min(candidates);cid=f'CARRIER-{num:04}';car=self.carriers[cid];self.cells[src]['reserved']=a['id'];self.cells[dst]['reserved']=a['id'];car['reserved']=True
   a['job']={'carrier':cid,'src':src,'dst':dst,'phase':'pickup'};a['target']=('cell',src)
   if car['created_s'] is None:car['created_s']=self.t;car['status']='WIP';self.event('carrier_released',self.cells[src]['id'],cid)
   if a['state']=='DOCKED' and a['cell']==src:self.start_transfer(a)
   else:a['state']='EXITING'
 def park(self,a):
  available=[i for i in range(12) if i not in self.occupied_bays()]
  if available:
   a['bay']=available[0];a['target']=('bay',a['bay']);a['state']='EXITING'
 def target_s(self,a):
  kind,i=a['target'];return (self.cells[i] if kind=='cell' else BAYS[i])['s']
 def endpoint(self,kind,i):return (self.cells[i]['dock'][:2]+[0] if kind=='cell' else BAYS[i]['pos'][:])
 def free_at(self,a,p,margin=1.65):return all(b is a or dist(p,b['pos'])>=margin for b in self.agvs)
 def start_spur(self,a,enter):
  if self.spur not in (None,a['id']):return False
  if enter:kind,i=a['target'];end=self.endpoint(kind,i);s=self.target_s(a)
  else:
   kind,i=('cell',a['cell']) if a['cell'] is not None else ('bay',a['bay']);s=(self.cells[i] if kind=='cell' else BAYS[i])['s'];end=list(loop_pos(s)[:2])+[0]
  # Exclusive spur plus full clearance along swept corridor. Main loop vehicles stop upstream.
  start=a['pos'][:]
  if not all(self.free_at(a,lerp(start,end,k/10),1.8) for k in range(11)):return False
  self.spur=a['id'];a['path']={'start':start,'end':end,'u':0.,'enter':enter,'kind':kind,'i':i,'s':s};a['state']='SPUR';return True
 def move_agvs(self,dt):
  for a in self.agvs:
   old=a['velocity'];a['wait_reason']=None
   if a['id'] in self.faults:a['velocity']=0.;a['wait_reason']='FAULT';continue
   if a['state']=='PARKED':
    a['velocity']=0.;b=BAYS[a['bay']];
    if b['station'] not in self.faults:a['battery']=min(100,a['battery']+self.cfg['charge_rate_percent_s']*dt)
   elif a['state']=='EXITING':
    a['velocity']=0.
    if not self.start_spur(a,False):a['wait_reason']='MERGE_RESERVED'
   elif a['state']=='SPUR':
    p=a['path'];length=dist(p['start'],p['end']);target_heading=math.degrees(math.atan2(p['end'][1]-p['start'][1],p['end'][0]-p['start'][0]));
    if not turn_towards(a,target_heading,dt):a['velocity']=0.;a['wait_reason']='ALIGNING';continue
    v=min(self.cfg['agv_speed_mps'],old+self.cfg['agv_accel_mps2']*dt,math.sqrt(max(0,2*self.cfg['agv_accel_mps2']*(1-p['u'])*length))+.03);u=min(1,p['u']+v*dt/length);np=lerp(p['start'],p['end'],u)
    if self.free_at(a,np):
     a['distance']+=dist(a['pos'],np);a['pos']=np;p['u']=u;a['velocity']=v;a['heading']=math.degrees(math.atan2(p['end'][1]-p['start'][1],p['end'][0]-p['start'][0]))
     if u>=1-1e-9:
      a['velocity']=0.;self.spur=None;a['path']=None
      if p['enter']:
       if p['kind']=='bay':a['state']='PARKED';a['cell']=None;a['target']=None
       else:a['state']='DOCKED';a['cell']=p['i'];a['target']=None;self.start_transfer(a)
      else:
       if p['kind']=='bay' and (not a['target'] or a['target'][0]!='bay'):a['bay']=None
       a['cell']=None;a['s']=p['s'];a['state']='TRAVEL'
    else:a['velocity']=0.;a['wait_reason']='CLEARANCE'
   elif a['state']=='TRAVEL':
    if not turn_towards(a,loop_pos(a['s'])[2],dt):a['velocity']=0.;a['wait_reason']='ALIGNING';continue
    remain=(self.target_s(a)-a['s'])%LENGTH
    if remain<.015:
     a['velocity']=0.
     if not self.start_spur(a,True):a['wait_reason']='DOCK_RESERVED'
    else:
     gap=min(((b['s']-a['s'])%LENGTH for b in self.agvs if b is not a and b['state']=='TRAVEL'),default=LENGTH)
     corner=LENGTH
     curve=abs(((loop_pos(a['s']+.3)[2]-loop_pos(a['s'])[2]+180)%360)-180)>0.1
     v=min(self.cfg['agv_speed_mps']*(.65 if curve else 1),old+self.cfg['agv_accel_mps2']*dt,math.sqrt(max(0,2*self.cfg['agv_accel_mps2']*(gap-2.1))),math.sqrt(2*self.cfg['agv_accel_mps2']*remain)+.02,math.sqrt(2*self.cfg['agv_accel_mps2']*corner)+.05)
     ds=min(remain,corner,v*dt);ns=(a['s']+ds)%LENGTH;x,y,h=loop_pos(ns);np=[x,y,0]
     # Block traffic approaching any reserved spur corridor.
     blocked=False
     if self.spur and self.spur!=a['id']:
      b=next(b for b in self.agvs if b['id']==self.spur);p=b['path']
      if p and min(dist(np,lerp(p['start'],p['end'],k/10)) for k in range(11))<1.8:blocked=True
     if not blocked and self.free_at(a,np):
      a['pos']=np;a['s']=ns;a['heading']=h;a['distance']+=ds;a['velocity']=ds/dt
      if ds<1e-8:a['wait_reason']='FOLLOWING_GAP'
     else:a['velocity']=0.;a['wait_reason']='TRAFFIC'
   else:a['velocity']=0.
   a['acceleration']=(a['velocity']-old)/dt
   if a['velocity']>0:a['battery']=max(0,a['battery']-self.cfg['battery_drain_percent_s']*dt);a['operating_s']+=dt
   else:a['idle_s']+=dt
 def start_transfer(self,a):
  job=a['job'];
  if not job:return
  i=a['cell'];c=self.cells[i];cid=job['carrier'];car=self.carriers[cid];pickup=job['phase']=='pickup';self.next_transfer+=1;tid=f'T-{self.next_transfer:06}'
  slot=car['slot'] if pickup else c['slots'].index(None)
  tr={'id':tid,'cid':cid,'agv':a['id'],'cell':i,'pickup':pickup,'slot':slot,'phase':'BELT_OUT' if pickup else 'ARM','elapsed':0.,'deadline':self.t+12,'blocked':None,'lifted':False,'released':False}
  c['transfer']=tid;self.transfers[tid]=tr;a['state']='TRANSFERRING';c['state']='UNLOADING' if pickup else 'LOADING';self.event('transfer_expected',c['robot_id'],cid,tid,{'provider':c['conv_id'] if pickup else a['id'],'consumer':c['robot_id'],'deadline':tr['deadline'],'condition':'at_pickup' if pickup else 'carrier_release'})
  self.event('transfer_expected',a['id'],cid,tid+'-AGV',{'provider':c['robot_id'],'consumer':a['id'],'deadline':self.t+20,'condition':'carrier_release' if pickup else 'transfer_complete','linked_transfer':tid})
 def owner(self,car,asset,tid):
  if car['owner']!=asset:
   old=car['owner'];car['owner']=asset;car['history'].append({'t':round(self.t,3),'owner':asset});self.event('ownership',asset,car['id'],tid,{'previous':old,'owner':asset})
 def transfers_step(self,dt):
  for tid,tr in list(self.transfers.items()):
   c=self.cells[tr['cell']];a=next(a for a in self.agvs if a['id']==tr['agv']);car=self.carriers[tr['cid']];pickup=tr['pickup'];phase=tr['phase'];c['belt_running']=False
   relevant=[c['id'],c['conv_id']] if phase.startswith('BELT') else [c['robot_id'],a['id']]
   bad=next((x for x in relevant if x in self.faults),None)
   if bad!=tr['blocked']:
    if bad:
     self.event('transfer_blocked',c['robot_id'],car['id'],tid,{'provider':bad,'consumer':c['robot_id'],'condition':'transfer_complete'})
     self.event('transfer_blocked',a['id'],car['id'],tid+'-AGV',{'provider':bad,'consumer':a['id'],'via':c['robot_id'],'condition':'transfer_complete'})
    elif tr['blocked']:
     self.event('transfer_unblocked',c['robot_id'],car['id'],tid,{'provider':tr['blocked']})
     self.event('transfer_unblocked',a['id'],car['id'],tid+'-AGV',{'provider':tr['blocked']})
    tr['blocked']=bad
   if bad:continue
   tr['elapsed']+=dt
   if phase.startswith('BELT'):
    c['belt_running']=True;duration=1.2/self.cfg['belt_speed_mps'];u=min(1,tr['elapsed']/duration)
    if phase=='BELT_OUT':
     if car['owner']!=c['conv_id']:self.owner(car,c['conv_id'],tid);self.event('belt_start',c['conv_id'],car['id'],tid)
     car['pos']=lerp(self.slot_pos(c,tr['slot']),c['belt'],u);c['entry']=u<.2;c['pickup']=u>=1
     if u>=1:tr.update(phase='ARM',elapsed=0.);c['belt_running']=False;c['belt_count']+=1;self.event('at_pickup',c['conv_id'],car['id'],tid);self.event('transfer_expected',c['robot_id'],car['id'],tid,{'provider':c['robot_id'],'consumer':c['robot_id'],'deadline':self.t+duration+10,'condition':'carrier_release'})
    else:
     car['pos']=lerp(c['belt'],self.slot_pos(c,tr['slot']),u);c['pickup']=u<.2;c['entry']=u>.8
     if u>=1:
      self.owner(car,c['id'],tid);c['slots'][tr['slot']]=car['id'];car.update(cell=tr['cell'],slot=tr['slot']);c['received']+=1;c['belt_count']+=1;c['belt_running']=False;c['pickup']=False;c['entry']=False
      if tr['cell']<4:c['state']='PROCESSING';c['dwell']=self.rng.uniform(*self.cfg['process_dwell_s']);c['process_duration']=c['dwell'];self.event('process_start',c['id'],car['id'],tid)
      else:
       car.update(stage=5,status='COMPLETE',completed_s=self.t);self.completed+=1;self.total+=1;c['state']='IDLE';self.event('production_complete',c['id'],car['id'],tid,{'cycle_s':self.t-car['created_s'],'run_completed':self.completed,'session_completed':self.total})
      self.finish(tr,c,a,car)
   else:
    duration=self.cfg['robot_transfer_s'];u=min(1,tr['elapsed']/duration);start=c['belt'] if pickup else c['dock'];end=c['dock'] if pickup else c['belt'];start=[*start[:2],start[2]+.37];end=[*end[:2],end[2]+.37];home=[c['robot'][0]-.20,c['robot'][1],1.8];high1=[*start[:2],1.85];high2=[*end[:2],1.85];points=[home,high1,start,high1,high2,end,high2,home];k=min(6,int(u*7));f=smooth(min(1,u*7-k));tool=lerp(points[k],points[k+1],f);c['tool']=tool;c['joint_deg']=self.ik(c,tool);c['gripper']=2/7<=u<5/7
    if u>=2/7 and not tr['lifted']:
     tr['lifted']=True;self.owner(car,c['robot_id'],tid);self.event('carrier_lift',c['robot_id'],car['id'],tid)
     if pickup:c['slots'][tr['slot']]=None;c['pickup']=False;car['cell']=None
     else:a['carrier']=None
    if tr['lifted'] and not tr['released']:car['pos']=[tool[0],tool[1],tool[2]-.37]
    if u>=5/7 and not tr['released']:
     tr['released']=True;self.owner(car,a['id'] if pickup else c['conv_id'],tid);car['pos']=c['dock'][:] if pickup else c['belt'][:];self.event('carrier_release',c['robot_id'],car['id'],tid)
     if pickup:
      a['carrier']=car['id'];self.event('carrier_release',a['id'],car['id'],tid+'-AGV')
    if u>=1:
     c['robot_cycles']+=1;c['gripper']=False
     if pickup:c['state']='IDLE';c['dispatched']+=1;self.finish(tr,c,a,car)
     else:tr.update(phase='BELT_IN',elapsed=0.);self.event('belt_start',c['conv_id'],car['id'],tid)
 def ik(self,c,p):
  # yaw + two-link planar arm, wrist counter-rotates to keep tool vertical. Geometry matches web model.
  dx=p[0]-c['robot'][0];dy=p[1]-c['robot'][1];r=math.hypot(dx,dy);z=p[2]-.55+.17;l1=1.15;l2=1.15;cos=max(-1,min(1,(r*r+z*z-l1*l1-l2*l2)/(2*l1*l2)));q2=math.acos(cos);q1=math.atan2(z,r)-math.atan2(l2*math.sin(q2),l1+l2*math.cos(q2));return [math.degrees(math.atan2(dy,dx)),math.degrees(q1),math.degrees(q2),0,-90-math.degrees(q1+q2),math.degrees(math.atan2(dy,dx))+90]
 def finish(self,tr,c,a,car):
  tid=tr['id'];self.event('transfer_complete',c['id'],car['id'],tid,{'pickup':tr['pickup']});self.event('transfer_complete',a['id'],car['id'],tid+'-AGV');c['transfer']=None;c['reserved']=None;del self.transfers[tid]
  if tr['pickup']:a['job']['phase']='drop';a['target']=('cell',a['job']['dst']);a['state']='EXITING'
  else:a['deliveries']+=1;self.deliveries+=1;self.event('delivery_complete',a['id'],car['id'],tid);a['job']=None;car['reserved']=False;a['state']='DOCKED'
 def step(self):
  dt=self.cfg['tick_s'];self.tick+=1;self.t=self.tick*dt
  for c in self.cells:
   if c['id'] in self.faults:c['fault_s']+=dt
   elif c['state']=='PROCESSING':
    c['operating_s']+=dt;c['dwell']-=dt
    if c['dwell']<=0:
     c['state']='READY';c['processed']+=1;cid=c['slots'][0];self.carriers[cid]['stage']+=1;self.event('process_complete',c['id'],cid,data={'stage':self.carriers[cid]['stage']})
   elif c['state']=='READY':c['blocked_s']+=dt
   else:c['idle_s']+=dt
  if self.tick%10==0:
   if self.cfg.get('continuous_mode',False):self.inventory_step()
   self.dispatch()
  self.move_agvs(dt);self.transfers_step(dt)
  for a in self.agvs:
   if a['carrier'] and self.carriers[a['carrier']]['owner']==a['id']:self.carriers[a['carrier']]['pos']=[*a['pos'][:2],.65]
  if self.tick%max(1,round(1/dt))==0:self.event('heartbeat',data={'completed':self.completed,'deliveries':self.deliveries,'session_completed':self.total})
  if not self.cfg.get('continuous_mode',False) and self.t>=self.cfg['run_s']-1e-8:self.reset()
 def snapshot(self):
  return copy.deepcopy({'run_id':self.run,'sim_s':round(self.t,3),'cells':self.cells,'agvs':self.agvs,'carriers':list(self.carriers.values()),'bays':BAYS,'faults':self.faults,'completed':self.completed,'deliveries':self.deliveries,'session_completed':self.total,'source':'simulated','transfers':list(self.transfers.values()),'loop_points':[list(loop_pos(LENGTH*i/256)[:2]) for i in range(256)]})
