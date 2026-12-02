"""Durable operator register; acknowledgement never deletes records."""
import sqlite3, threading, uuid
from datetime import datetime, timezone

def utc():return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
class SystemErrors:
    def __init__(self,path=':memory:'):
        self.lock=threading.RLock();self.db=sqlite3.connect(str(path),check_same_thread=False,timeout=10);self.db.row_factory=sqlite3.Row
        self.db.executescript('''pragma journal_mode=WAL;
        create table if not exists errors(id integer primary key,kind text not null,detail text not null,opened_utc text not null,recovered_utc text,acknowledged_utc text,run_id text);
        create unique index if not exists one_active on errors(kind) where recovered_utc is null;
        create table if not exists audit(id integer primary key autoincrement,error_id integer not null,action text not null,timestamp_utc text not null,kind text not null,detail text not null,run_id text);
        create table if not exists identity(key text primary key,value text not null);
        create trigger if not exists audit_open after insert on errors begin
          insert into audit(error_id,action,timestamp_utc,kind,detail,run_id) values(new.id,case when new.recovered_utc is null then 'OPEN' else 'OBSERVED' end,new.opened_utc,new.kind,new.detail,new.run_id);
        end;
        create trigger if not exists audit_recovery after update of recovered_utc on errors when old.recovered_utc is null and new.recovered_utc is not null begin
          insert into audit(error_id,action,timestamp_utc,kind,detail,run_id) values(new.id,'RECOVERED',new.recovered_utc,new.kind,new.detail,new.run_id);
        end;
        create trigger if not exists audit_ack after update of acknowledged_utc on errors when old.acknowledged_utc is null and new.acknowledged_utc is not null begin
          insert into audit(error_id,action,timestamp_utc,kind,detail,run_id) values(new.id,'ACKNOWLEDGED',new.acknowledged_utc,new.kind,new.detail,new.run_id);
        end;''')
        with self.db:self.db.execute("insert or ignore into identity values('source_id',?)",(str(uuid.uuid4()),))
    def observe(self,kind,failed,detail='',run=None):
        with self.lock,self.db:
            active=self.db.execute('select id from errors where kind=? and recovered_utc is null',(kind,)).fetchone()
            if failed and not active:self.db.execute('insert into errors(kind,detail,opened_utc,run_id) values(?,?,?,?)',(kind,str(detail)[:500],utc(),run))
            elif not failed and active:self.db.execute('update errors set recovered_utc=? where id=?',(utc(),active[0]))
    def occurrence(self,kind,detail,run=None):
        with self.lock,self.db:
            now=utc();self.db.execute('insert into errors(kind,detail,opened_utc,recovered_utc,run_id) values(?,?,?,?,?)',(kind,str(detail)[:500],now,now,run))
    def reset(self):
        with self.lock,self.db:
            return self.db.execute('update errors set acknowledged_utc=? where recovered_utc is not null and acknowledged_utc is null',(utc(),)).rowcount
    def snapshot(self):
        with self.lock:
            rows=[dict(r) for r in self.db.execute('select * from errors order by recovered_utc is null desc,id desc limit 200')];count=self.db.execute('select count(*) from errors where acknowledged_utc is null').fetchone()[0]
            gaps=self.db.execute("select count(*) from errors where kind='Edge sequence gap' and acknowledged_utc is null").fetchone()[0]
            return {'rows':rows,'unacknowledged':count,'unacknowledged_gaps':gaps}
