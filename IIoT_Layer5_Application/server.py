"""Layer 5 server: independent MQTT subscriber + local static dashboard + history API."""
import argparse, asyncio, base64, getpass, hmac, json, os, socket
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
import uvicorn
from state import LiveState, EXPECTED, CELLS, BAYS
from system_errors import SystemErrors
from mqtt_subscriber import Subscriber
from history import HistoryClient, HistoryError, DATASETS

ROOT=Path(__file__).resolve().parent

def config(name):return json.loads((ROOT/'config'/name).read_text(encoding='utf-8'))

def create_app(state,web,mqtt,history,subscriber=None,password=None,history_client=None):
    hc=history_client or HistoryClient(history)
    def authorized(header):
        if not web.get('require_login'):return True
        try:
            scheme,encoded=header.split(' ',1)
            if scheme.lower()!='basic':return False
            supplied=base64.b64decode(encoded,validate=True).decode();expected=web.get('username','viewer')+':'+(password or '')
            return bool(password) and hmac.compare_digest(supplied.encode(),expected.encode())
        except (ValueError,TypeError,UnicodeError):return False
    @asynccontextmanager
    async def lifespan(app):
        if subscriber:subscriber.start()
        async def monitor():
            while True:
                await history_status();state.snapshot();await asyncio.sleep(15)
        task=asyncio.create_task(monitor())
        try:yield
        finally:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
            if subscriber:subscriber.close()
    app=FastAPI(title='Semiconductor Fab',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    @app.middleware('http')
    async def protect(request:Request,call_next):
        if not authorized(request.headers.get('authorization','')):return Response(status_code=401,headers={'WWW-Authenticate':'Basic realm="IIoT Dashboard"'})
        response=await call_next(request);response.headers['X-Content-Type-Options']='nosniff';response.headers['Cache-Control']='no-store';response.headers['Referrer-Policy']='no-referrer';response.headers['X-Frame-Options']='DENY';return response
    app.mount('/static',StaticFiles(directory=ROOT/'web'),name='static')
    @app.get('/')
    async def index():return FileResponse(ROOT/'web'/'index.html')
    @app.get('/api/settings')
    async def settings():return {'broker':{'host':mqtt['host'],'port':mqtt['port'],'prefix':mqtt['prefix']},'history_enabled':bool(history.get('enabled')),'history_datasets':DATASETS,'layout':{'cells':CELLS,'bays':BAYS,'expected':EXPECTED},'stale_after_s':web['stale_after_s'],'trend_points':web['trend_points']}
    @app.get('/api/live')
    async def live():return state.snapshot()
    @app.post('/api/system-errors/reset')
    async def reset_system_errors(request:Request):
        # Local operator action; block cross-origin and non-JSON browser requests.
        origin=request.headers.get('origin')
        if not origin or urlsplit(origin).netloc!=request.headers.get('host') or request.headers.get('content-type','').split(';')[0]!='application/json':raise HTTPException(403,'Same-origin JSON request required')
        return {'acknowledged':state.system_errors.reset()}
    @app.get('/api/asset/{asset_id}')
    async def detail(asset_id:str):return state.asset_detail(asset_id)
    # Shared health cache avoids one cloud health query per browser on every refresh.
    health_lock=asyncio.Lock(); health_cache={'at':0.0,'status':'connecting'}
    @app.get('/api/history/status')
    async def history_status():
        if not history.get('enabled'):return {'status':'not_configured'}
        async with health_lock:
            now=asyncio.get_running_loop().time()
            if health_cache['at']==0 or now-health_cache['at']>=10:
                try:await asyncio.to_thread(hc.get,'status',{});health_cache['status']='connected'
                except HistoryError:health_cache['status']='disconnected'
                state.system_errors.observe('Azure history API',health_cache['status']!='connected','Authenticated history status check failed',state.run)
                health_cache['at']=asyncio.get_running_loop().time()
            return {'status':health_cache['status']}
    @app.get('/api/history/assets')
    async def history_assets(dataset:str,run_id:str='',search:str='',limit:int=300):
        if dataset not in DATASETS or len(run_id)>512 or len(search)>128 or not 1<=limit<=500:raise HTTPException(400,'Invalid asset filters')
        try:return await asyncio.to_thread(hc.get,'assets',{'dataset':dataset,'run_id':run_id,'search':search,'limit':limit})
        except HistoryError as e:
            state.system_errors.occurrence('Historical API request failed',str(e),state.run);raise HTTPException(503,str(e))
    @app.get('/api/history/runs')
    async def runs():
        try:return await asyncio.to_thread(hc.get,'runs',{'limit':100})
        except HistoryError as e:
            state.system_errors.occurrence('Historical API request failed',str(e),state.run);raise HTTPException(status_code=503,detail=str(e))
    @app.get('/api/history/query')
    async def query(dataset:str,run_id:str='',asset_id:str='',from_utc:str='',to_utc:str='',limit:int=200,cursor:str=''):
        if dataset not in DATASETS or not 1<=limit<=1000 or any(len(x)>512 for x in (run_id,asset_id,from_utc,to_utc,cursor)):raise HTTPException(400,'Invalid history filters')
        params={k:v for k,v in locals().items() if k in ('dataset','run_id','asset_id','from_utc','to_utc','limit','cursor') and v!=''}
        try:return await asyncio.to_thread(hc.get,'query',params)
        except HistoryError as e:
            state.system_errors.occurrence('Historical API request failed',str(e),state.run);raise HTTPException(status_code=503,detail=str(e))
    @app.websocket('/ws')
    async def ws(w:WebSocket):
        origin=w.headers.get('origin');host=w.headers.get('host')
        if not authorized(w.headers.get('authorization','')) or (origin and urlsplit(origin).netloc!=host):await w.close(code=1008);return
        await w.accept()
        async def sender():
            while True:
                await asyncio.wait_for(w.send_json(state.snapshot()),timeout=5);await asyncio.sleep(web['update_interval_s'])
        async def receiver():
            while True:
                msg=await w.receive()
                if msg['type']=='websocket.disconnect':return
                # No control commands are accepted.
        tasks=[asyncio.create_task(sender()),asyncio.create_task(receiver())]
        try:await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:pass
        finally:
            for task in tasks:task.cancel()
            try:await asyncio.gather(*tasks,return_exceptions=True)
            except asyncio.CancelledError:pass
    return app

def main():
    p=argparse.ArgumentParser(description='Independent Layer 5 application');p.add_argument('--host');p.add_argument('--port',type=int);args=p.parse_args();web=config('web.json');mqtt=config('mqtt.json');history=config('history.json')
    if args.host:web['host']=args.host
    if args.port:web['port']=args.port
    if mqtt.get('username') and not os.environ.get(mqtt['password_env']):os.environ[mqtt['password_env']]=getpass.getpass(f"MQTT password for {mqtt['username']}: ")
    if history.get('enabled') and not os.environ.get(history['token_env']):os.environ[history['token_env']]=getpass.getpass('Cloud history READ token: ')
    password=os.environ.get(web['password_env'])
    if web.get('require_login') and not password:password=getpass.getpass('Dashboard viewer password: ')
    if web.get('require_login') and not password:raise SystemExit('Dashboard password is required.')
    (ROOT/'runtime').mkdir(exist_ok=True)
    state=LiveState(web,SystemErrors(ROOT/'runtime'/'system_errors.sqlite'));sub=Subscriber(state,mqtt,ROOT)
    print(f"Dashboard: http://localhost:{web['port']} | LAN: http://<application-host-IP>:{web['port']}",flush=True)
    print(f"MQTT: {mqtt['host']}:{mqtt['port']} | {mqtt['prefix']} | user {mqtt['username']}",flush=True)
    print('Historical storage:', 'enabled' if history.get('enabled') else 'not connected',flush=True)
    uvicorn.run(create_app(state,web,mqtt,history,sub,password),host=web['host'],port=web['port'],log_level='info',ws_max_size=65536)
if __name__=='__main__':main()
