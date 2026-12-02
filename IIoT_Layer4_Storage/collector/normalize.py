"""Convert existing edge envelopes to selective historical rows; no synthetic values."""
import math, hashlib, json
from datetime import datetime, timezone
DATASETS={'telemetry','production','alarms','incidents','carriers','transfers','sensor_events','kpis','charging','system_errors'}
def utc(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('timestamp must include timezone')
    return d.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def record(env,dataset,data,tag='',asset=None):
    a=asset or data.get('asset_id') or env.get('asset_id') or 'FACTORY-01'
    row={**data,'timestamp_utc':utc(env['timestamp_utc']),'run_id':str(env['run_id']),'asset_id':str(a),'simulation_time_s':env.get('simulation_time_s'),'sequence':env.get('sequence'),'source':data.get('source',env.get('source')),'quality':data.get('quality',env.get('quality'))}
    row.pop('message_id',None)
    row['message_id']=str(env['message_id']); row['record_id']=digest(dataset+'|'+row['message_id']+'|'+tag+'|'+str(a)); row['dataset']=dataset
    return row
FIELDS={'state','status','type','destination','carrier_id','owner','stage','created_s','completed_s','battery_percent','velocity_mps','heading_deg','distance_m','wait_reason','deliveries','operating_s','idle_s','blocked_s','downtime_s','utilization','received','dispatched','processed','capacity','occupied','available','reservation','remaining_s','progress','fault_code','fault_active','station','agv_id','belt_running','belt_speed_mps','entry_sensor','pickup_sensor','carriers_transported','gripper_closed','cycles','transfer_id','source','quality'}
def selected(a):
    d={k:v for k,v in a.items() if k in FIELDS}
    if isinstance(a.get('slots'),list): d['occupied_slots']=sum(x is not None for x in a['slots'])
    p=a.get('position_m')
    if isinstance(p,list):
        for k,v in zip(('position_x_m','position_y_m','position_z_m') if len(p)==3 else ('position_x_m','position_z_m'),p):d[k]=v
    return d
def normalize(topic,e,check):
    """check(key, time, signature, period) persists sampling state in the same spool transaction."""
    if not isinstance(e,dict) or e.get('schema_version')!=1 or not all(k in e for k in ('message_id','run_id','timestamp_utc','data')):return []
    d=e['data']; t=e.get('simulation_time_s'); out=[]
    if not isinstance(d,dict):return out
    def add(ds,dd,tag='',asset=None,env=e):out.append(record(env,ds,dd,tag,asset))
    if topic=='system/error_audit':add('system_errors',d)
    elif topic.startswith('alarms/'):add('alarms',d,asset=d.get('asset_id'))
    elif topic.startswith('incidents/'):add('incidents',{**d,'lifecycle_action':topic.split('/')[-1].upper()})
    elif topic=='system/run':add('kpis',{**d,'event':'run_'+str(d.get('status','')).lower()},'run')
    elif topic=='system/data_gap':add('kpis',{**d,'event':'data_gap'})
    elif topic.startswith('production/'):add('production',{**d,'record_kind':topic.split('/')[-1]})
    elif topic=='kpi/factory':add('kpis',{**d.get('production',{}),'record_kind':'edge_summary'})
    elif topic.startswith('events/'):
        ev=d.get('event',''); detail=d.get('data',{}); detail=detail if isinstance(detail,dict) else {}
        v={**detail,'event':ev,'carrier_id':d.get('carrier'),'transfer_id':d.get('transfer')}
        if topic=='events/sensor':add('sensor_events',v)
        if v['carrier_id']:add('carriers',v)
        if v['transfer_id']:add('transfers',v)
        if topic=='events/production':add('production',{**v,'record_kind':'event'})
        if not v['carrier_id'] and not v['transfer_id'] and topic not in ('events/sensor','events/production') and ev not in ('heartbeat','run_start','run_end'):add('telemetry',v)
    elif topic=='history/telemetry':
        for s in d.get('samples',[]):
            if not isinstance(s,dict) or not isinstance(s.get('data'),dict):continue
            se={**e,'message_id':f"{e['run_id']}:sample:{s['seq']}",'sequence':s['seq'],'simulation_time_s':s['sim_s'],'timestamp_utc':s['utc'],'source':s.get('source'),'quality':s.get('quality')}; st=float(s['sim_s']); sd=s['data']
            if not math.isfinite(st):raise ValueError('invalid simulation time')
            if check(f"{e['run_id']}|factory",st,None,10):
                add('kpis',{**sd.get('production',{}),'record_kind':'sample'},env=se,asset='FACTORY-01')
                add('production',{**sd.get('production',{}),'record_kind':'sample'},env=se,asset='FACTORY-01')
            for a in sd.get('assets',[]):
                typ=a.get('type'); aid=a.get('asset_id')
                if not aid or typ not in ('agv','robot','conveyor','process','stocker','charging','carrier'):continue
                v=selected(a)
                if typ=='carrier':v['carrier_id']=aid
                sig=json.dumps([a.get(k) for k in ('state','status','destination','owner','stage','occupied','agv_id','fault_code','belt_running','gripper_closed')],sort_keys=True)
                if check(f"{e['run_id']}|{aid}",st,sig,5 if typ=='agv' else 10):
                    add('charging' if typ=='charging' else 'carriers' if typ=='carrier' else 'telemetry',v,asset=aid,env=se)
    return out
