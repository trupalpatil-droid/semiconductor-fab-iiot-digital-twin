"""Version 1 read contract and authenticated transactional ingestion."""
import os, json, hmac, hashlib, base64, math, shutil, logging, asyncio
from datetime import datetime,timezone,timedelta
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, Query
from fastapi.responses import Response
DATASETS={'telemetry','production','alarms','incidents','carriers','transfers','sensor_events','kpis','charging','system_errors'}
MAX_RESPONSE=7*1024*1024
log=logging.getLogger('iiot')
def timestamp(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('timezone required')
    return d.astimezone(timezone.utc)
def iso(d):return d.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
def enc(x):return json.dumps(x,separators=(',',':'),allow_nan=False,ensure_ascii=False).encode()
def signature(key,raw):return hmac.new(key.encode(),raw,hashlib.sha256).digest()
def cursor_encode(key,filters,ts,rid):
    raw=enc([hashlib.sha256(enc(filters)).hexdigest(),iso(ts),rid]);return base64.urlsafe_b64encode(raw+signature(key,raw)).decode().rstrip('=')
def cursor_decode(key,filters,c):
    try:
        raw=base64.urlsafe_b64decode(c+'='*(-len(c)%4));body,sig=raw[:-32],raw[-32:];f,t,r=json.loads(body)
        if not hmac.compare_digest(sig,signature(key,body)) or f!=hashlib.sha256(enc(filters)).hexdigest() or not isinstance(r,str):raise ValueError()
        return timestamp(t),r
    except Exception:raise HTTPException(400,'Invalid cursor or changed filters')
def normalize_row(r):
    if not isinstance(r,dict):raise ValueError('record must be object')
    for k in ('record_id','dataset','timestamp_utc','run_id','asset_id','message_id'):
        if not isinstance(r.get(k),str) or not r[k] or len(r[k])>1024:raise ValueError('invalid '+k)
    if r['dataset'] not in DATASETS or len(r['record_id'])!=64:raise ValueError('invalid identity or dataset')
    if any(c not in '0123456789abcdef' for c in r['record_id']):raise ValueError('invalid record ID')
    if len(enc(r))>65536:raise ValueError('record too large')
    ts=timestamp(r['timestamp_utc']);s=r.get('simulation_time_s')
    if s is not None and (isinstance(s,bool) or not isinstance(s,(float,int)) or not math.isfinite(s)):raise ValueError('invalid simulation time')
    related=sorted({r[k] for k in ('carrier_id','owner','previous','destination','provider','consumer','root_cause_asset','agv_id','station','incident_id','transfer_id','destination_id','previous_stop_observed','current_stop_observed','ended_agv_id') if isinstance(r.get(k),str)})
    return r['record_id'],r['dataset'],ts,r['run_id'],r['asset_id'],related,r
BASE_COLS=['timestamp_utc','simulation_time_s','run_id','asset_id','event','record_kind']
HIDE={'dataset','record_id'}
UNITS={'simulation_time_s':'s','battery_percent':'%','cycle_s':'s','duration_s':'s','velocity_mps':'m/s','heading_deg':'deg','distance_m':'m','position_x_m':'m','position_y_m':'m','position_z_m':'m','utilization':'fraction'}
NUMERIC={'simulation_time_s','sequence','battery_percent','cycle_s','duration_s','onset_s','clearance_s','record_sim_s','velocity_mps','heading_deg','distance_m','position_x_m','position_y_m','position_z_m','utilization','completed','run_completed','session_completed','historical_completed','wip','deliveries','operating_s','idle_s','downtime_s','occupied','available','capacity','stage','progress','arrivals','retired','inventory','raw','simulation_hour'}
DEFAULT={'system_errors':['event','system_error_id','detail','lifecycle_action'],'alarms':['alarm_id','incident_id','parent_alarm_id','classification','severity','condition','root_cause_asset','status','lifecycle_action','duration_s'],'production':['event','record_kind','carrier_id','completed','run_completed','cycle_s'],'carriers':['carrier_id','owner','stage','status','event'],'incidents':['incident_id','lifecycle_action','alarm_ids'],'telemetry':['type','state','battery_percent','utilization'],'charging':['station','agv_id','occupied','battery_percent'],'transfers':['transfer_id','carrier_id','event'],'sensor_events':['event'],'kpis':['completed','wip','deliveries']}
def columns(rows,dataset):
    keys=set().union(*(r.keys() for r in rows)) if rows else set(BASE_COLS[:4]+DEFAULT[dataset]);keys-=HIDE
    ordered=[k for k in BASE_COLS if k in keys]+sorted(keys-set(BASE_COLS));result=[]
    for k in ordered:
        values=[r[k] for r in rows if r.get(k) is not None]
        if k.endswith('_utc'):typ='datetime' if all(isinstance(v,str) for v in values) else 'string'
        elif values and all(isinstance(v,bool) for v in values):typ='boolean'
        elif values and all(isinstance(v,(int,float)) and not isinstance(v,bool) for v in values) or not values and k in NUMERIC:typ='number'
        elif any(isinstance(v,(list,dict)) for v in values):typ='json'
        else:typ='string'
        col={'key':k,'label':k.replace('_',' ').title(),'type':typ}
        if k in UNITS:col['unit']=UNITS[k]
        result.append(col)
    return result
class Database:
    def __init__(self,dsn):self.dsn=dsn
    def conn(self):
        import psycopg
        return psycopg.connect(self.dsn,connect_timeout=5,options='-c statement_timeout=20000')
    def ingest(self,records):
        from psycopg.types.json import Jsonb
        with self.conn() as c,c.cursor() as q:
            q.executemany('INSERT INTO records(id,dataset,ts,run_id,asset_id,related,payload) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING',[(*r[:-1],Jsonb(r[-1])) for r in records])
        # Context exit commits before receipt.
    def runs(self,limit):
        with self.conn() as c,c.cursor() as q:
            q.execute('''SELECT run_id, min(ts) FILTER (WHERE dataset='kpis' AND payload->>'event'='run_started'), max(ts) FILTER (WHERE dataset='kpis' AND payload->>'event'='run_ended'), max(ts) FROM records WHERE ts>=now()-interval '10 days' GROUP BY run_id ORDER BY coalesce(min(ts) FILTER (WHERE dataset='kpis' AND payload->>'event'='run_started'),max(ts)) DESC,run_id LIMIT %s''',(limit,))
            return [{'run_id':r,'started_utc':iso(s) if s else None,'ended_utc':iso(e) if e else None,'status':'ENDED' if e else 'STARTED' if s else 'UNKNOWN'} for r,s,e,_ in q.fetchall()]
    def query(self,filters,after,limit):
        ds,run,asset,fr,to=filters;where=['dataset=%s',"ts>=now()-interval '10 days'"];args=[ds]
        if run:where.append('run_id=%s');args.append(run)
        if asset:where.append('(asset_id=%s OR related @> ARRAY[%s]::text[])');args.extend([asset,asset])
        if fr:where.append('ts >= %s');args.append(timestamp(fr))
        if to:where.append('ts < %s');args.append(timestamp(to))
        if after:where.append('(ts,id) > (%s,%s)');args.extend(after)
        with self.conn() as c,c.cursor() as q:
            q.execute('SELECT ts,id,payload FROM records WHERE '+' AND '.join(where)+' ORDER BY ts,id LIMIT %s',args+[limit]);return q.fetchall()
    def health(self):
        with self.conn() as c,c.cursor() as q:
            q.execute('SELECT 1 FROM records LIMIT 1')
            q.fetchone()
    def assets(self,dataset,run_id,search,limit):
        where=["dataset=%s", "ts>=now()-interval '10 days'"]; args=[dataset]
        if run_id:where.append('run_id=%s');args.append(run_id)
        # Include actual carrier IDs from lifecycle/transfer/production events, even if the primary asset is a machine.
        source="CROSS JOIN LATERAL (VALUES (asset_id), (CASE WHEN dataset IN ('carriers','transfers','production') THEN payload->>'carrier_id' ELSE NULL END)) AS candidate(value)"
        where.extend(["candidate.value IS NOT NULL", "candidate.value <> ''"])
        if search:where.append('strpos(lower(candidate.value),lower(%s))>0');args.append(search)
        with self.conn() as c,c.cursor() as q:
            q.execute('SELECT DISTINCT candidate.value FROM records '+source+' WHERE '+' AND '.join(where)+' ORDER BY candidate.value LIMIT %s',args+[limit+1]);return [r[0] for r in q.fetchall()]
    def retention(self):
        # Small transactions avoid huge locks/WAL spikes. Reuse released pages through autovacuum.
        while True:
            with self.conn() as c,c.cursor() as q:
                q.execute("DELETE FROM records WHERE id IN (SELECT id FROM records WHERE ts<now()-interval '10 days' LIMIT 10000)");n=q.rowcount
            if n<10000:break

def create_app(db,read_token,write_token,maintenance=True):
    if not read_token or not write_token or read_token==write_token:raise ValueError('distinct nonempty API tokens required')
    @asynccontextmanager
    async def lifespan(app):
        async def job():
            while True:
                try:await asyncio.to_thread(db.retention)
                except Exception:log.exception('Retention maintenance failed')
                await asyncio.sleep(3600)
        task=asyncio.create_task(job()) if maintenance else None
        try:yield
        finally:
            if task:task.cancel()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    def auth(req,token):
        if not hmac.compare_digest(req.headers.get('authorization','').encode(),('Bearer '+token).encode()):raise HTTPException(401,'Unauthorized')
    @app.get('/healthz')
    def health():return {'service':'iiot-history','schema_version':1}
    @app.post('/api/v1/ingest')
    async def ingest(req:Request):
        auth(req,write_token);raw=bytearray()
        async for chunk in req.stream():
            raw.extend(chunk)
            if len(raw)>4*1024*1024:raise HTTPException(413,'Batch too large')
        try:
            obj=json.loads(raw);rows=obj['records']
            if not isinstance(rows,list) or not 1<=len(rows)<=500:raise ValueError('batch size')
            records=[normalize_row(r) for r in rows]
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):raise HTTPException(400,'Invalid records')
        disk=shutil.disk_usage('/')
        if disk.used/disk.total>=.85:raise HTTPException(503,'Disk threshold reached; collector must retry')
        if disk.used/disk.total>=.70:log.warning('Disk utilization above 70 percent')
        try:await asyncio.to_thread(db.ingest,records)
        except Exception:log.exception('Database ingestion failed');raise HTTPException(503,'Database unavailable')
        return {'schema_version':1,'accepted':len(records)}
    @app.get('/api/v1/history/status')
    def status(req:Request):
        auth(req,read_token)
        try:db.health()
        except Exception:log.exception('Database health check failed');raise HTTPException(503,'Database unavailable')
        return {'schema_version':1,'status':'connected'}
    @app.get('/api/v1/history/assets')
    def assets(req:Request,dataset:str,run_id:str='',search:str='',limit:int=Query(300,ge=1,le=500)):
        auth(req,read_token)
        if dataset not in DATASETS or len(run_id)>512 or len(search)>128:raise HTTPException(400,'Invalid asset filters')
        try:values=db.assets(dataset,run_id,search,limit)
        except Exception:log.exception('Asset query failed');raise HTTPException(503,'Database unavailable')
        return {'schema_version':1,'assets':values[:limit],'has_more':len(values)>limit}
    @app.get('/api/v1/history/runs')
    def runs(req:Request,limit:int=Query(100,ge=1,le=1000)):
        auth(req,read_token)
        try:return {'schema_version':1,'runs':db.runs(limit)}
        except Exception:log.exception('Run query failed');raise HTTPException(503,'Database unavailable')
    @app.get('/api/v1/history/query')
    def query(req:Request,dataset:str,run_id:str='',asset_id:str='',from_utc:str='',to_utc:str='',limit:int=Query(200,ge=1,le=1000),cursor:str=''):
        auth(req,read_token)
        if dataset not in DATASETS or any(len(x)>512 for x in (run_id,asset_id,from_utc,to_utc)) or len(cursor)>4096:raise HTTPException(400,'Invalid filters')
        try:
            fr=iso(timestamp(from_utc)) if from_utc else '';to=iso(timestamp(to_utc)) if to_utc else ''
            if fr and to and timestamp(fr)>=timestamp(to):raise ValueError()
        except (ValueError,AttributeError):raise HTTPException(400,'Invalid UTC interval')
        filters=[dataset,run_id,asset_id,fr,to];after=cursor_decode(read_token,filters,cursor) if cursor else None
        try:result=db.query(filters,after,limit+1)
        except Exception:log.exception('Historical query failed');raise HTTPException(503,'Database unavailable')
        rows=[];n=0
        for ts,rid,p in result[:limit]:
            p={k:v for k,v in p.items() if k not in HIDE};size=len(enc(p))
            if n+size>MAX_RESPONSE-512*1024:break
            rows.append(p);n+=size
        def response():
            next_c=cursor_encode(read_token,filters,result[len(rows)-1][0],result[len(rows)-1][1]) if rows and len(result)>len(rows) else None
            return enc({'schema_version':1,'columns':columns(rows,dataset),'rows':rows,'next_cursor':next_c})
        body=response()
        while len(body)>MAX_RESPONSE and rows:rows.pop();body=response()
        return Response(body,media_type='application/json')
    return app

def main():
    import uvicorn
    app=create_app(Database(os.environ['IIOT_DB_DSN']),os.environ['IIOT_HISTORY_TOKEN'],os.environ['IIOT_INGEST_TOKEN']);uvicorn.run(app,host='127.0.0.1',port=8090,log_level='info')
if __name__=='__main__':main()
