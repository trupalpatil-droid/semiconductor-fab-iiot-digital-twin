"""Stable v1 read-only contract between Layer 5 and Layer 4."""
import json, os, ssl, urllib.parse, urllib.request

DATASETS={'telemetry':'Equipment telemetry','production':'Production records','alarms':'Alarm lifecycle','incidents':'Incident records','carriers':'Carrier lifecycle','transfers':'Material transfers','sensor_events':'Sensor events','kpis':'Equipment & factory KPIs','charging':'Charging sessions','system_errors':'System communication errors'}

class HistoryError(Exception):pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class HistoryClient:
    def __init__(self,cfg):self.cfg=cfg
    def get(self,endpoint,params):
        if not self.cfg.get('enabled'):raise HistoryError('Historical storage is not connected. Enable config/history.json after Layer 4 is ready.')
        base=self.cfg.get('base_url','').rstrip('/');url=urllib.parse.urlsplit(base)
        if url.scheme not in ('http','https') or not url.hostname or url.username or url.password or url.query or url.fragment:raise HistoryError('Invalid historical base URL')
        token=os.environ.get(self.cfg.get('token_env','IIOT_HISTORY_TOKEN'));headers={'Accept':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        req=urllib.request.Request(base+'/api/v1/history/'+endpoint+'?'+urllib.parse.urlencode(params),headers=headers)
        context=ssl.create_default_context() if self.cfg.get('verify_tls',True) else ssl._create_unverified_context()
        opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=context))
        try:
            with opener.open(req,timeout=float(self.cfg.get('timeout_s',8))) as r:
                raw=r.read(8*1024*1024+1)
                if len(raw)>8*1024*1024:raise HistoryError('Historical response too large')
                data=json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
        except (OSError,ValueError) as e:raise HistoryError(f'Historical server unavailable or invalid response ({type(e).__name__})') from e
        if not isinstance(data,dict) or data.get('schema_version')!=1:raise HistoryError('Historical API schema version 1 required')
        if endpoint=='status':
            if data.get('status')!='connected':raise HistoryError('Cloud database unavailable')
        elif endpoint=='assets':
            if not isinstance(data.get('assets'),list) or len(data['assets'])>500 or any(not isinstance(x,str) or len(x)>1024 for x in data['assets']) or not isinstance(data.get('has_more'),bool):raise HistoryError('Invalid asset response')
        elif endpoint=='runs':
            if not isinstance(data.get('runs'),list) or any(not isinstance(x,dict) or not isinstance(x.get('run_id'),str) for x in data['runs']):raise HistoryError('Invalid runs response')
        elif endpoint=='query':
            if not isinstance(data.get('columns'),list) or not isinstance(data.get('rows'),list) or len(data['rows'])>1000:raise HistoryError('Invalid historical query response')
            if any(not isinstance(c,dict) or not isinstance(c.get('key'),str) or not isinstance(c.get('label'),str) for c in data['columns']) or any(not isinstance(r,dict) for r in data['rows']):raise HistoryError('Invalid historical columns or rows')
            if data.get('next_cursor') is not None and not isinstance(data.get('next_cursor'),str):raise HistoryError('Invalid pagination cursor')
        return data
