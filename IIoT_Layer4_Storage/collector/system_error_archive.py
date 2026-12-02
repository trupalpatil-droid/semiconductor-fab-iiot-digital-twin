"""Read local application audit journal without write credentials or MQTT changes.
The existing collector spool supplies HTTPS retry/deduplication. A cursor advances
only after the corresponding record is committed to the spool.
"""
import sqlite3
from contextlib import closing
from pathlib import Path

class Archive:
    def __init__(self,buffer,path):self.buffer=buffer;self.path=Path(path)
    def poll(self):
        if not self.path.is_file():return 0
        b=self.buffer
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as src:
            src.row_factory=sqlite3.Row
            source=src.execute("select value from identity where key='source_id'").fetchone()[0]
            with b.lock,b.db:
                b.db.execute('create table if not exists system_audit_cursor(source text primary key,last_id integer not null)')
                cur=b.db.execute('select last_id from system_audit_cursor where source=?',(source,)).fetchone()
            rows=src.execute('select * from audit where id>? order by id limit 200',(cur[0] if cur else 0,)).fetchall()
        for r in rows:
            env={'schema_version':1,'message_id':f'system-audit:{source}:{r["id"]}','run_id':r['run_id'] or 'SYSTEM-UNASSIGNED','timestamp_utc':r['timestamp_utc'],'simulation_time_s':None,'sequence':r['id'],'asset_id':'APPLICATION','source':'application','quality':'observed','data':{'system_error_id':f'{source}:{r["error_id"]}','event':r['kind'],'detail':r['detail'],'lifecycle_action':r['action']}}
            b.put('system/error_audit',env)
            with b.lock,b.db:b.db.execute('insert or replace into system_audit_cursor values(?,?)',(source,r['id']))
        return len(rows)
