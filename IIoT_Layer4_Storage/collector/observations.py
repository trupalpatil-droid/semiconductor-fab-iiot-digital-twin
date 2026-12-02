"""Derived, explicitly observation-limited fields matching the current factory layout."""
import math
CELLS=[(('PROCESS' if i<4 else 'STOCK')+f'-{i%4+1:02}',[9+10*(i%4),21.9 if i<4 else 6.1]) for i in range(8)]
BAYS=[(f'CHG-{i//3+1:02}-B{i%3+1:02}',[8+6.4*(i%6),17 if i<6 else 11]) for i in range(12)]
def destination(value):
    if isinstance(value,list) and len(value)==2 and type(value[1]) is int:
        a=CELLS if value[0]=='cell' else BAYS if value[0]=='bay' else []
        if 0<=value[1]<len(a):return a[value[1]][0]
    return None
def update(row,old):
    """Return new observation state. Do not infer unknown pre-connection history."""
    t=row['simulation_time_s'];typ=row.get('type');old=dict(old or {});new=dict(old)
    if old.get('t',-1)>t:return old
    if typ=='agv':
        target=destination(row.get('destination'));row['destination_id']=target
        pos=[row.get('position_x_m'),row.get('position_y_m')];stop=None
        if all(isinstance(x,(int,float)) and not isinstance(x,bool) for x in pos):
            k,d=min(((k,math.hypot(pos[0]-v[0],pos[1]-v[1])) for k,v in CELLS+BAYS),key=lambda z:z[1]);stop=k if d<=.35 else None
        if stop and row.get('state') in ('PARKED','DOCKED','TRANSFERRING'):new['at']=stop
        if target and new.get('at') and new['at']!=target and (target!=old.get('target') or old.get('state') in ('PARKED','DOCKED','TRANSFERRING')):new['from']=new['at']
        row['previous_stop_observed']=new.get('from');row['current_stop_observed']=stop;new.update(target=target,state=row.get('state'))
    elif typ=='charging':
        agv=row.get('agv_id') if row.get('occupied') else None
        if agv!=old.get('agv'):
            if old.get('agv') and old.get('since') is not None:
                row['ended_agv_id']=old['agv'];row['observed_session_duration_s']=max(0,t-old['since']);row['session_partial']=bool(old.get('partial'));row['session_start_battery_percent']=old.get('battery');row['last_observed_battery_percent']=old.get('last_battery')
            new.update(agv=agv,since=t if agv else None,partial=bool(agv and not old),battery=row.get('battery_percent'),count=old.get('count',0)+(1 if agv and old else 0))
        if agv:
            row['observed_charge_s']=max(0,t-new.get('since',t));row['current_session_partial']=bool(new.get('partial'));new['last_battery']=row.get('battery_percent')
        row['observed_session_count']=new.get('count',0)
    new['t']=t;return new
