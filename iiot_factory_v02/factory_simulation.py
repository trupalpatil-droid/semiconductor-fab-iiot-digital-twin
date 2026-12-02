"""Run the factory locally: python factory_simulation.py --seed 5."""
import argparse, asyncio, threading, time, webbrowser, copy, traceback
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uvicorn
from shared import ROOT,config
from simulation import Engine,FAULTS
from telemetry import capture
from transport import Journal
from adapters.controller import Controller

class Runtime:
 def __init__(self,cfg,port):
  self.journal=Journal(port=port);self.engine=Engine(cfg,self.journal.emit);self.lock=threading.RLock();self.paused=False;self.speed=1;self.stop=False;self.error=None;self.previous_sensors={};self.source=Controller(self.engine);self.snapshot=self.engine.snapshot()
 def run(self):
  deadline=time.monotonic();last=0
  while not self.stop:
   try:
    with self.lock:
     e=self.engine
     if not self.paused:
      for _ in range(self.speed):
       oldrun=e.run;e.step()
       if oldrun!=e.run:self.source.reset()
       if e.tick%max(1,round(1/e.cfg['tick_s']/e.cfg['telemetry_hz']))==0:e.event('telemetry',data=capture(e,self.source))
       for c in e.cells:
        for key in ('entry','pickup','belt_running','gripper'):
         k=(c['id'],key);v=c[key]
         if c['id']=='PROCESS-01' and self.source.mode!='simulated':continue
         if self.previous_sensors.get(k)!=v:
          self.previous_sensors[k]=v;e.event('sensor_change',c['robot_id'] if key=='gripper' else c['conv_id'],data={'signal':key,'value':v})
     self.source.poll()
     if time.monotonic()-last>=1/e.cfg['browser_hz']:
      self.snapshot=e.snapshot();last=time.monotonic()
    deadline+=e.cfg['tick_s'];time.sleep(max(0,deadline-time.monotonic()))
    if time.monotonic()-deadline>.5:deadline=time.monotonic()
   except Exception as ex:
    self.error=f"{type(ex).__name__}: {ex}";self.paused=True;traceback.print_exc();time.sleep(.2)
 def state(self):
  with self.lock:return dict(self.snapshot,paused=self.paused,speed=self.speed,edge_connected=self.journal.connected,error=self.error or self.journal.fatal or (self.journal.error if not self.journal.connected else None),asset_types=self.engine.asset_types(),fault_options=FAULTS,**{k:v for k,v in self.source.metadata().items() if k!='source'}) | {'source':self.source.mode}
 def command(self,m):
  with self.lock:
   cmd=m.get('cmd');e=self.engine
   if cmd in ('fault','clear') and self.source.mode!='simulated' and m.get('asset') in ('CONV-P-01','ROBOT-P-01'):raise ValueError('Physical telemetry is read only')
   if cmd=='source':self.source.request(m['value'])
   elif cmd=='fault':e.fault(m['asset'],m['code'])
   elif cmd=='clear':e.fault(m['asset'])
   elif cmd=='clear_all':
    protected={'CONV-P-01','ROBOT-P-01'} if self.source.mode!='simulated' else set()
    for asset in list(e.faults):
     if asset not in protected:e.fault(asset)
   elif cmd=='pause':self.paused=not self.paused
   elif cmd=='speed':
    if m['value'] not in (1,2,5,10):raise ValueError('invalid speed')
    self.speed=m['value']
   elif cmd=='reset':e.reset();self.source.reset();self.previous_sensors.clear()
   else:raise ValueError('unknown command')
   self.error=None;self.snapshot=e.snapshot()

def app_for(rt):
 app=FastAPI();app.mount('/static',StaticFiles(directory=ROOT/'web'),name='static')
 @app.get('/')
 def home():return FileResponse(ROOT/'web'/'index.html')
 @app.websocket('/ws')
 async def ws(w:WebSocket):
  await w.accept()
  async def send():
   while True:await w.send_json(rt.state());await asyncio.sleep(.05)
  async def receive():
   while True:
    m=await w.receive_json()
    try:rt.command(m)
    except (ValueError,KeyError) as ex:rt.error=str(ex)
  tasks=[asyncio.create_task(send()),asyncio.create_task(receive())]
  try:await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
  finally:
   for task in tasks:task.cancel()
   await asyncio.gather(*tasks,return_exceptions=True)
 return app

def main():
 p=argparse.ArgumentParser();p.add_argument('--seed',type=int,default=5);p.add_argument('--port',type=int,default=8000);p.add_argument('--edge-port',type=int,default=8765);p.add_argument('--no-browser',action='store_true');p.add_argument('--headless',type=float,help='run N simulation seconds, no browser');args=p.parse_args();cfg=config('factory.json');cfg['seed']=args.seed
 if args.headless:
  e=Engine(cfg);n=round(args.headless/cfg['tick_s'])
  for _ in range(n):e.step()
  print('Completed across runs:',e.total,'current run:',e.completed,'deliveries:',e.deliveries);return
 rt=Runtime(cfg,args.edge_port);threading.Thread(target=rt.run,daemon=True).start()
 if not args.no_browser:threading.Timer(1,lambda:webbrowser.open(f'http://127.0.0.1:{args.port}')).start()
 try:uvicorn.run(app_for(rt),host='127.0.0.1',port=args.port,log_level='warning')
 finally:rt.stop=True;rt.source.close();rt.journal.close()
if __name__=='__main__':main()
