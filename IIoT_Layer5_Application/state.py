"""Read-only, bounded live projection of factory MQTT v1. No simulation imports or DB."""
from collections import OrderedDict, deque, defaultdict
from datetime import datetime, timezone
import copy, math, threading, time
from system_errors import SystemErrors

PROCESS_NAMES=['Lithography','Plasma etching','CVD deposition','CMP polishing']
CELLS=[]
for i in range(8):
    p=i<4; x=9+10*(i%4); sign=1 if p else -1; y=20 if p else 8
    CELLS.append(dict(id=('PROCESS' if p else 'STOCK')+f'-{i%4+1:02}',name=PROCESS_NAMES[i] if p else f'Stocker {i-3}',x=x,y=y+sign*5.7,dock=[x,y+sign*1.9,0],robot=[x+.45,y+sign*3.05,0],belt=[x-.95,y+sign*3.25,.90],robot_id=f'ROBOT-{"P" if p else "S"}-{i%4+1:02}',conv_id=f'CONV-{"P" if p else "S"}-{i%4+1:02}'))
BAYS=[dict(id=f'CHG-{i//3+1:02}-B{i%3+1:02}',station=f'CHG-{i//3+1:02}',position=[8+6.4*(i%6),17 if i<6 else 11,0]) for i in range(12)]
FIXED={}
for c in CELLS:
    FIXED[c['id']]=([c['x'],c['y'],0],c['name'])
    FIXED[c['robot_id']]=(c['robot'],c['name'])
    FIXED[c['conv_id']]=(c['belt'],c['name'])
for b in BAYS:FIXED[b['id']]=(b['position'],b['station'])
ENDPOINTS=[(c['id'],c['dock']) for c in CELLS]+[(b['id'],b['position']) for b in BAYS]
EXPECTED={**{c['id']:'process' if i<4 else 'stocker' for i,c in enumerate(CELLS)},**{c['robot_id']:'robot' for c in CELLS},**{c['conv_id']:'conveyor' for c in CELLS},**{b['id']:'charging' for b in BAYS},**{f'AGV-{i:02}':'agv' for i in range(1,11)}}

def number(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def ts(s):
    try:return datetime.fromisoformat(str(s).replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError,OverflowError):return 0

def dest(v):
    if isinstance(v,(tuple,list)) and len(v)==2 and type(v[1]) is int:
        a=CELLS if v[0]=='cell' else BAYS if v[0]=='bay' else []
        if 0<=v[1]<len(a):return a[v[1]]['id']
    return None

def endpoint(pos,threshold=.35):
    if not isinstance(pos,list) or len(pos)<2 or not all(number(x) for x in pos[:2]):return None
    a,d=min(((k,math.hypot(pos[0]-v[0],pos[1]-v[1])) for k,v in ENDPOINTS),key=lambda z:z[1]);return a if d<=threshold else None

def bounded_put(d,k,v,limit):
    d[k]=v;d.move_to_end(k)
    while len(d)>limit:d.popitem(last=False)

class LiveState:
    def __init__(self,cfg,system_errors=None):
        self.system_errors=system_errors or SystemErrors();self.cfg=cfg;self.lock=threading.RLock();self.status='CONNECTING';self.reason='Starting MQTT subscriber';self.connected_at=None;self.last_any=None;self.last_live=None;self.total=0;self.ignored=0;self.duplicates=0;self.invalid=0;self.old_runs=deque(maxlen=128);self.run=None;self.run_wall=0;self.max_wall=0;self.edge_online=None;self.edge_connection_at=None;self.last_nonretained=None;self.disconnects=0;self._clear_run()
    def _clear_run(self):
        self.alarm_synced_at=None;self.alarm_floor=-1;self.assets={};self.retired=OrderedDict();self.tombstones=OrderedDict();self.events=deque(maxlen=self.cfg['recent_event_limit']);self.seen=OrderedDict();self.alarms=OrderedDict();self.incidents=OrderedDict();self.prod={};self.prod_seq={};self.hours=OrderedDict();self.utc_hours=OrderedDict();self.days=OrderedDict();self.run_status='UNKNOWN';self.sim=0;self.latest_utc=None;self.last_live=None;self.last_nonretained=None;self.started=False;self.gaps=0;self.agv_stops={};self.ownership=OrderedDict();self.carrier_steps=OrderedDict();self.completions=OrderedDict();self.cycle_sum=0.;self.cycle_n=0;self.proc_starts={};self.proc_stats=defaultdict(lambda:[0.,0]);self.robot_counts=defaultdict(lambda:{'carrier_lift':0,'carrier_release':0});self.bay_sessions={};self.trends=deque(maxlen=self.cfg['trend_points']);self.last_trend=-1e30;self.asset_trends={}
    def connection(self,status,reason=''):
        with self.lock:
            if status=='SUBSCRIBED':self.connected_at=time.monotonic()
            if self.status=='SUBSCRIBED' and status!='SUBSCRIBED':
                self.disconnects+=1;self.system_errors.observe('Alarm synchronization',True,'MQTT connection interrupted; awaiting fresh snapshot',self.run)
            if status!='SUBSCRIBED':self.alarm_synced_at=None
            if status=='SUBSCRIBED':self.system_errors.observe('MQTT connection',False)
            elif status in ('DISCONNECTED','REJECTED','ERROR') or (status=='CONNECTING' and 'unavailable' in reason.lower()):self.system_errors.observe('MQTT connection',True,reason,self.run)
            self.status=status;self.reason=reason
    def _select_run(self,run,wall,topic,d,retained):
        if not isinstance(run,str) or not run:return False
        if run==self.run:return True
        if run in self.old_runs:return False
        # Only live telemetry, heartbeat or explicit run state can supersede a known run.
        fresh=topic.startswith('telemetry/') or topic=='system/heartbeat' or (topic=='system/run' and d.get('status')=='STARTED')
        if self.run and (not fresh or not wall or wall<self.max_wall):return False
        if self.run:self.old_runs.append(self.run)
        self._clear_run();self.run=run;self.run_wall=wall;self.max_wall=wall;return True
    def _prod(self,d,seq):
        for k in ('completed','deliveries','session_completed','wip','raw','inventory','arrivals','retired','historical_completed'):
            v=d.get('run_completed') if k=='completed' and 'run_completed' in d else d.get(k)
            if number(v) and seq>=self.prod_seq.get(k,-1):self.prod[k]=v;self.prod_seq[k]=seq
    def _event(self,raw,seq,t):
        ev=raw.get('event');asset=raw.get('asset');carrier=raw.get('carrier');d=raw.get('data') or {};row={'event':ev,'asset':asset,'carrier':carrier,'transfer':raw.get('transfer'),'data':d,'sim_s':t,'utc':raw.get('utc'),'sequence':seq};self.events.append(row)
        if carrier:
            h=self.carrier_steps.get(carrier,[]);h.append(row);h.sort(key=lambda r:r['sequence']);bounded_put(self.carrier_steps,carrier,h[-40:],self.cfg['recent_carrier_limit'])
        if ev=='ownership' and carrier:
            old=self.ownership.get(carrier)
            if not old or seq>old['sequence']:bounded_put(self.ownership,carrier,{'previous':d.get('previous'),'owner':d.get('owner'),'sequence':seq},self.cfg['recent_carrier_limit']+100)
        elif ev=='carrier_retired' and carrier:
            prev=self.assets.get(carrier)
            if not prev or prev['sequence']<=seq:
                self.assets.pop(carrier,None);self.asset_trends.pop(carrier,None)
                r=dict(prev or {},asset_id=carrier,type='carrier',status='RETIRED',owner=asset,retired_s=t,sequence=seq,completed_s=d.get('completed_s'),cycle_s=d.get('cycle_s'))
                bounded_put(self.retired,carrier,r,self.cfg['recent_carrier_limit']);bounded_put(self.tombstones,carrier,seq,4096)
        elif ev=='production_complete':
            self._prod(d,seq)
            if carrier and carrier not in self.completions and number(d.get('cycle_s')):
                bounded_put(self.completions,carrier,d['cycle_s'],4096);self.cycle_sum+=d['cycle_s'];self.cycle_n+=1
        elif ev=='process_start' and carrier and asset:
            self.proc_starts[(asset,carrier)]=t
            if len(self.proc_starts)>256:self.proc_starts.pop(next(iter(self.proc_starts)))
        elif ev=='process_complete' and carrier and asset:
            start=self.proc_starts.pop((asset,carrier),None)
            if start is not None and t>=start:self.proc_stats[asset][0]+=t-start;self.proc_stats[asset][1]+=1
        elif ev in ('carrier_lift','carrier_release') and isinstance(asset,str) and asset.startswith('ROBOT-'):
            self.robot_counts[asset][ev]+=1
        elif ev=='run_start' and not self.started:self.started=True
    def _asset(self,d,m,seq,t,now):
        aid=d.get('asset_id');typ=d.get('type')
        if not isinstance(aid,str) or typ not in ('agv','robot','conveyor','process','stocker','charging','carrier'):return
        if typ!='carrier' and EXPECTED.get(aid)!=typ:return
        if typ=='carrier' and (not aid.startswith('CARRIER-') or aid in self.tombstones):return
        old=self.assets.get(aid)
        if old and seq<=old['sequence']:return
        if len(self.assets)>=256 and not old:return
        r=dict(d,sequence=seq,simulation_time_s=t,timestamp_utc=m.get('timestamp_utc'),source=m.get('source'),quality=m.get('quality'),_received=now)
        if aid in FIXED:r['base_position_m'],r['zone']=FIXED[aid]
        if typ=='agv':
            target=dest(d.get('destination'));r['next_destination']=target
            stop=endpoint(d.get('position_m'));oldstop=self.agv_stops.get(aid,{}).copy()
            if stop and d.get('state') in ('PARKED','DOCKED','TRANSFERRING'):
                oldstop['at']=stop
            if target and oldstop.get('at') and (not old or old.get('next_destination')!=target or old.get('state') in ('PARKED','DOCKED','TRANSFERRING')):
                if oldstop['at']!=target:oldstop['from']=oldstop['at']
            self.agv_stops[aid]=oldstop
            r['previous_stop']=oldstop.get('from');r['current_stop']=stop;r['zone']=stop or ('Transport loop / spur' if d.get('position_m') else None)
            if old and number(d.get('heading_deg')) and number(old.get('heading_deg')) and t>old['simulation_time_s']:
                delta=t-old['simulation_time_s'];r['angular_velocity_deg_s_est']=((d['heading_deg']-old['heading_deg']+180)%360-180)/delta
        elif typ=='robot':
            a=d.get('joint_deg');b=old.get('joint_deg') if old else None
            if old and isinstance(a,list) and isinstance(b,list) and len(a)==len(b)==6 and all(number(x) for x in a+b) and t>old['simulation_time_s'] and old.get('source')==r.get('source') and r.get('quality')=='good' and old.get('quality')=='good':
                r['joint_velocity_deg_s_est']=[((x-y+180)%360-180)/(t-old['simulation_time_s']) for x,y in zip(a,b)]
        elif typ=='charging':
            agv=d.get('agv_id') if d.get('occupied') else None;session=self.bay_sessions.get(aid,{'agv':None,'count':0,'since':None,'partial':False})
            if agv!=session['agv']:
                session={'agv':agv,'count':session['count']+(1 if agv and old is not None else 0),'since':t if agv else None,'partial':bool(agv and old is None)}
            self.bay_sessions[aid]=session
        self.assets[aid]=r
        if typ!='carrier':
            q=self.asset_trends.setdefault(aid,deque(maxlen=self.cfg['trend_points']))
            if not q or t-q[-1]['t']>=self.cfg['trend_interval_sim_s']:
                vals={k:v for k,v in d.items() if k not in ('asset_id','type') and number(v)}
                if isinstance(d.get('synthetic_process_signals'),dict):vals.update({k:v for k,v in d['synthetic_process_signals'].items() if number(v)})
                if isinstance(d.get('joint_deg'),list):vals.update({f'joint_{i+1}_deg':v for i,v in enumerate(d['joint_deg']) if number(v)})
                q.append({'t':t,**vals})
        self.last_live=now
    def ingest(self,topic,msg,retained=False):
        now=time.monotonic()
        with self.lock:
            if not isinstance(msg,dict):self.invalid_message();return
            self.last_any=now;self.total+=1
            if topic=='system/connection':
                if isinstance(msg.get('online'),bool):
                    self.edge_online=msg['online'];self.edge_connection_at=now
                    if not self.edge_online:
                        self.alarm_synced_at=None;self.system_errors.observe('Alarm synchronization',True,'Edge publisher offline; awaiting fresh snapshot',self.run)
                    self.system_errors.observe('Edge connection',not self.edge_online,'Edge publisher offline',self.run)
                return
            if msg.get('schema_version')!=1 or not isinstance(msg.get('data'),dict) or type(msg.get('sequence')) is not int or not number(msg.get('simulation_time_s')):
                self.invalid_message();return
            d=msg['data'];run=msg.get('run_id');seq=msg['sequence'];t=msg['simulation_time_s'];wall=ts(msg.get('timestamp_utc'))
            if topic=='system/alarm_snapshot' and retained:return
            if not self._select_run(run,wall,topic,d,retained):self.ignored+=1;return
            if topic=='system/alarm_snapshot':
                if not retained and wall>0:self._alarm_snapshot(d,seq,now)
                return
            if not topic.startswith('telemetry/'):
                mid=str(msg.get('message_id') or (run,seq,topic))
                if mid in self.seen:self.duplicates+=1;return
                bounded_put(self.seen,mid,True,30000)
            if wall>=self.max_wall:self.max_wall=wall;self.latest_utc=msg.get('timestamp_utc')
            self.sim=max(self.sim,t)
            if not retained:self.last_nonretained=now
            if topic.startswith('telemetry/'):
                self._asset(d,msg,seq,t,now)
            elif topic.startswith('events/'):
                if isinstance(d.get('event'),str):self._event(d,seq,t)
            elif topic=='system/run':
                if seq>=self.prod_seq.get('_run_status',-1):self.run_status=d.get('status','UNKNOWN');self.prod_seq['_run_status']=seq
                if d.get('status')=='STARTED' and not retained:self.started=True
                self._prod(d,seq)
            elif topic=='system/heartbeat' or topic=='production/realtime':self._prod(d,seq)
            elif topic=='kpi/factory':
                if isinstance(d.get('production'),dict):self._prod(d['production'],seq)
            elif topic.startswith('alarms/'):
                aid=d.get('alarm_id')
                if seq<=self.alarm_floor and (d.get('status')!='CLEARED' or aid in self.alarms):return
                if isinstance(aid,str):
                    old=self.alarms.get(aid)
                    if not old or seq>=old['sequence']:
                        self.alarms[aid]=dict(d,sequence=seq);self.alarms.move_to_end(aid)
                        # Never silently evict active alarms; bounded cleared cache.
                        while len(self.alarms)>self.cfg['recent_alarm_limit']:
                            k=next((k for k,a in self.alarms.items() if a.get('status')=='CLEARED'),None)
                            if k is None:break
                            del self.alarms[k]
            elif topic.startswith('incidents/'):
                if seq<=self.alarm_floor:return
                iid=d.get('incident_id');old=self.incidents.get(iid)
                if iid and (not old or seq>=old['sequence']):bounded_put(self.incidents,iid,dict(d,sequence=seq,state=topic.split('/')[-1].upper()),self.cfg['recent_alarm_limit'])
            elif topic=='system/data_gap':
                self.gaps+=1;self.system_errors.occurrence('Edge sequence gap',f"Expected {d.get('expected')}, received {d.get('received')}; historical coverage may be incomplete",self.run)
            elif topic in ('production/simulation_hourly','production/hourly','production/daily'):
                bag,k=(self.hours,'simulation_hour') if 'simulation' in topic else (self.utc_hours,'utc_hour') if topic.endswith('hourly') else (self.days,'utc_day')
                key=d.get(k);old=bag.get(key)
                if key is not None and number(d.get('completed')) and (not old or seq>=old['sequence']):bounded_put(bag,key,dict(d,sequence=seq),168)
    def _alarm_snapshot(self,d,seq,now):
        alarms=d.get('active_alarms');incidents=d.get('active_incidents')
        if seq<self.alarm_floor:return
        if not isinstance(alarms,list) or not isinstance(incidents,list) or any(not isinstance(a,dict) or not isinstance(a.get('alarm_id'),str) or not isinstance(a.get('incident_id'),str) or a.get('status')!='ACTIVE' for a in alarms) or any(not isinstance(i,dict) or not isinstance(i.get('incident_id'),str) or not isinstance(i.get('alarm_ids'),list) for i in incidents):
            self.invalid+=1;self.system_errors.observe('Alarm synchronization',True,'Invalid authoritative snapshot',self.run);self.alarm_synced_at=None;return
        ids={a['alarm_id'] for a in alarms};groups={}
        for a in alarms:groups.setdefault(a['incident_id'],set()).add(a['alarm_id'])
        if len(ids)!=len(alarms) or len(incidents)!=len(groups) or {i['incident_id'] for i in incidents}!=set(groups) or any(not all(isinstance(x,str) for x in i['alarm_ids']) or set(i['alarm_ids'])!=groups.get(i['incident_id']) for i in incidents):
            self.invalid+=1;self.alarm_synced_at=None;self.system_errors.observe('Alarm synchronization',True,'Inconsistent snapshot',self.run);return
        for aid,a in list(self.alarms.items()):
            if a['sequence']<=seq and a.get('status')=='ACTIVE' and aid not in ids:del self.alarms[aid] # unknown clearance time: do not invent
        for a in alarms:
            if self.alarms.get(a['alarm_id'],{}).get('sequence',-1)<=seq:self.alarms[a['alarm_id']]=dict(a,sequence=seq)
        incids={i['incident_id'] for i in incidents}
        for iid,i in list(self.incidents.items()):
            if i['sequence']<=seq and iid not in incids and i.get('state')!='CLOSED':del self.incidents[iid]
        for i in incidents:
            if self.incidents.get(i['incident_id'],{}).get('sequence',-1)<=seq:self.incidents[i['incident_id']]=dict(i,sequence=seq,state='OPENED')
        self.alarm_floor=seq;self.alarm_synced_at=now;self.system_errors.observe('Alarm synchronization',False)
    def invalid_message(self):
        with self.lock:
            self.invalid+=1;self.system_errors.occurrence('Invalid MQTT message','Invalid or unsupported message received',self.run)
    def snapshot(self,detail=False):
        now=time.monotonic()
        with self.lock:
            synced=self.status=='SUBSCRIBED' and self.edge_online is not False and self.alarm_synced_at is not None and now-self.alarm_synced_at<=15
            if not synced and self.connected_at is not None and now-self.connected_at>15:self.system_errors.observe('Alarm synchronization',True,'Waiting for fresh authoritative alarm snapshot',self.run)
            age=None if self.last_nonretained is None else max(0,now-self.last_nonretained);live_age=None if self.last_live is None else max(0,now-self.last_live)
            fresh=self.status=='SUBSCRIBED' and live_age is not None and live_age<=self.cfg['stale_after_s']
            assets=[]
            # Expire missing carriers only after live simulation advances, not when paused.
            for aid,r in list(self.assets.items()):
                if r['type']=='carrier' and fresh and self.sim-r['simulation_time_s']>max(60,3*self.cfg['asset_stale_sim_s']):
                    del self.assets[aid];continue
                a={k:v for k,v in r.items() if k!='_received'};a['age_s']=round(now-r['_received'],1);a['stale']=not fresh or a['age_s']>self.cfg['stale_after_s'] or self.sim-r['simulation_time_s']>self.cfg['asset_stale_sim_s']
                if a['type']=='carrier':
                    own=self.ownership.get(aid,{});a['previous_owner']=own.get('previous');a['recent_events']=self.carrier_steps.get(aid,[])[-12:]
                    stage=a.get('stage');owner=self.assets.get(a.get('owner'),{})
                    a['next_destination']=owner.get('next_destination') or (CELLS[stage]['id'] if isinstance(stage,int) and 0<=stage<4 else 'Finished stocker (not assigned)' if stage==4 else None)
                    end=a.get('completed_s') if number(a.get('completed_s')) else self.sim
                    if number(a.get('created_s')):a['cycle_s']=max(0,end-a['created_s'])
                elif a['type']=='robot':a['observed_counts']=dict(self.robot_counts.get(aid,{}))
                elif a['type']=='charging':
                    b=self.bay_sessions.get(aid,{});a['observed_sessions']=b.get('count');a['observed_charge_s']=max(0,self.sim-b['since']) if b.get('since') is not None else None;a['session_partial']=b.get('partial')
                assets.append(a)
            by={a['asset_id']:a for a in assets};active=[a for a in self.alarms.values() if a.get('status')=='ACTIVE'];active_ids={a.get('incident_id') for a in active}
            good=[a for a in assets if not a['stale']];process=[a for a in good if a['type']=='process' and number(a.get('utilization'))];agvs=[a for a in good if a['type']=='agv'];carriers=[a for a in good if a['type']=='carrier'];util=sum(a['utilization'] for a in process)/len(process) if len(process)==4 else None
            completed=self.prod.get('completed');throughput=completed*3600/self.sim if number(completed) and self.sim>0 else None
            kpi={'completed':completed,'throughput':throughput,'wip':self.prod.get('wip'),'inventory':self.prod.get('inventory'),'utilization':util,'cycle_s':self.cycle_sum/self.cycle_n if self.cycle_n else None,'cycle_count':self.cycle_n,'agvs_observed':len(agvs),'agvs_faulted':sum(bool(a.get('fault_active')) for a in agvs),'agvs_parked':sum(a.get('state')=='PARKED' for a in agvs),'faulted_assets':sum(bool(a.get('fault_active')) for a in good if a['type']!='carrier'),'active_alarms':len(active),'active_incidents':len(active_ids-{None}),'alarm_classes':{c:sum(a.get('classification')==c for a in active) for c in ('ACTUAL','RESULTANT','UNRESOLVED','DATA_QUALITY')}}
            if fresh and self.sim-self.last_trend>=self.cfg['trend_interval_sim_s']:
                self.trends.append({'t':self.sim,'completed':completed,'throughput':throughput,'wip':kpi['wip'],'utilization':util,'battery':sum(a['battery_percent'] for a in agvs if number(a.get('battery_percent')))/len([a for a in agvs if number(a.get('battery_percent'))]) if any(number(a.get('battery_percent')) for a in agvs) else None});self.last_trend=self.sim
            result={'meta':{'alarm_synchronized':synced,'broker_status':self.status,'broker_reason':self.reason,'edge_online':self.edge_online,'fresh':fresh,'run_id':self.run,'run_status':self.run_status,'simulation_time_s':self.sim if self.run else None,'latest_utc':self.latest_utc,'last_live_age_s':live_age,'last_message_age_s':age,'messages':self.total,'duplicates':self.duplicates,'ignored':self.ignored,'invalid':self.invalid,'data_gaps':self.gaps,'disconnects':self.disconnects,'run_start_observed':self.started,'expected_assets':len(EXPECTED),'observed_fixed_assets':sum(a['asset_id'] in EXPECTED for a in good)},'system_errors':self.system_errors.snapshot(),'assets':assets,'retired_carriers':[dict(r,recent_events=self.carrier_steps.get(k,[])[-12:]) for k,r in self.retired.items()],'production':dict(self.prod),'kpi':kpi,'alarms':list(self.alarms.values()),'incidents':list(self.incidents.values()),'events':list(self.events)[-60:],'trend':list(self.trends),'simulation_hours':sorted(self.hours.values(),key=lambda r:r['simulation_hour']),'utc_hours':sorted(self.utc_hours.values(),key=lambda r:r['utc_hour']),'utc_days':sorted(self.days.values(),key=lambda r:r['utc_day']),'process_stats':{k:{'average_s':v[0]/v[1] if v[1] else None,'count':v[1]} for k,v in self.proc_stats.items()}}
            return copy.deepcopy(result)
    def asset_detail(self,asset_id):
        with self.lock:return {'asset_id':asset_id,'trend':list(self.asset_trends.get(asset_id,[])),'events':[e for e in self.events if e.get('asset')==asset_id or e.get('carrier')==asset_id][-80:]}
