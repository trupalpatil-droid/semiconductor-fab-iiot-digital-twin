"""One ordered historical sample per sampling tick; discrete events remain independent."""
import math
from simulation import BAYS

def capture(e,source=None):
 assets=[];t=e.t
 for a in e.agvs:
  assets.append({'asset_id':a['id'],'type':'agv','position_m':a['pos'],'heading_deg':a['heading'],'velocity_mps':a['velocity'],'acceleration_mps2':a['acceleration'],'distance_m':a['distance'],'battery_percent':a['battery'],'state':a['state'],'destination':a['target'],'carrier_id':a['carrier'],'wait_reason':a['wait_reason'],'deliveries':a['deliveries'],'operating_s':a['operating_s'],'idle_s':a['idle_s']})
 for c in e.cells:
  assets.append({'asset_id':c['robot_id'],'type':'robot','joint_deg':c['joint_deg'],'tool_position_m':c['tool'],'gripper_closed':c['gripper'],'transfer_id':c['transfer'],'cycles':c['robot_cycles'],'state':'ACTIVE' if c['transfer'] else 'IDLE'})
  assets.append({'asset_id':c['conv_id'],'type':'conveyor','belt_running':c['belt_running'],'belt_speed_mps':e.cfg['belt_speed_mps'] if c['belt_running'] else 0,'entry_sensor':c['entry'],'pickup_sensor':c['pickup'],'carriers_transported':c['belt_count'],'transfer_id':c['transfer']})
  typ='process' if c['sign']==1 else 'stocker';data={'asset_id':c['id'],'type':typ,'state':c['state'],'slots':c['slots'],'reservation':c['reserved'],'received':c['received'],'dispatched':c['dispatched'],'processed':c['processed'],'operating_s':c['operating_s'],'idle_s':c['idle_s'],'blocked_s':c['blocked_s'],'downtime_s':c['fault_s'],'remaining_s':max(0,c['dwell']),'utilization':c['operating_s']/max(t,.001)}
  if typ=='process':
   data['progress']=max(0,min(1,1-c['dwell']/max(c.get('process_duration',1),.001))) if c['state']=='PROCESSING' else (1 if c['state']=='READY' else 0)
   # Synthetic, illustrative signals only; not a physical process recipe.
   n=int(c['id'][-2:]);w=math.sin(t*.37+n);active=c['state']=='PROCESSING' and c['id'] not in e.faults
   data['synthetic_process_signals']=[{'stage_position_mm':10*w,'exposure_relative':.8+.03*w},{'chamber_pressure_relative':.5+.03*w,'rf_power_relative':.7+.02*w,'gas_flow_relative':.6},{'temperature_relative':.7+.02*w,'pressure_relative':.4,'gas_flow_relative':.6,'deposition_rate_relative':.5},{'platen_rpm':60+2*w,'pressure_relative':.5,'slurry_flow_relative':.4}][n-1] if active else None
  else:data.update(capacity=len(c['slots']),occupied=sum(x is not None for x in c['slots']),available=sum(x is None for x in c['slots']))
  assets.append(data)
 for i,b in enumerate(BAYS):
  a=next((a for a in e.agvs if a['bay']==i and a['state']=='PARKED'),None);assets.append({'asset_id':b['id'],'type':'charging','station':b['station'],'occupied':bool(a),'agv_id':a['id'] if a else None,'battery_percent':a['battery'] if a else None,'fault_code':e.faults.get(b['station'])})
 for c in e.carriers.values():assets.append({'asset_id':c['id'],'type':'carrier','position_m':c['pos'],'owner':c['owner'],'stage':c['stage'],'status':c['status'],'created_s':c['created_s'],'completed_s':c['completed_s']})
 for a in assets:a['fault_code']=a.get('fault_code') or e.faults.get(a['asset_id']);a['fault_active']=bool(a['fault_code'])
 if source and source.mode!='simulated':
  for a in assets:
   if a['asset_id'] in ('CONV-P-01','ROBOT-P-01'):
    raw=source.last_data.get(a['asset_id'],{});a.update(source='physical' if source.mode=='mqtt' else 'replay',quality='unknown' if a['asset_id'] in source.stale else 'good',observed_signals=raw)
    for k in ('joint_deg','tool_position_m','gripper_closed','belt_speed_mps','belt_running','entry_sensor','pickup_sensor'):
     if k in a:
      field={'pickup_sensor':'pickup_present'}.get(k,k);a[k]=raw.get(field) if a['quality']=='good' else None
 return {'assets':assets,'production':{'completed':e.completed,'deliveries':e.deliveries,'session_completed':e.total,'wip':sum(c['status']=='WIP' for c in e.carriers.values()),'raw':sum(c['status']=='RAW' for c in e.carriers.values()),'inventory':len(e.carriers),'arrivals':e.arrivals,'retired':e.retired},'transfers':list(e.transfers.values())}
