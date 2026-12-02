import sqlite3,json,threading,time
from normalize import normalize
from observations import update
class Full(Exception):pass
class Buffer:
    def __init__(self,path,limit=512*1024*1024):
        self.db=sqlite3.connect(path,timeout=30,check_same_thread=False);self.lock=threading.RLock();self.limit=limit
        self.db.executescript('''pragma journal_mode=WAL; pragma synchronous=FULL; pragma busy_timeout=30000;
        create table if not exists pending(id text primary key,payload text not null,nbytes integer not null,priority integer not null);
        create table if not exists sampling(key text primary key,t real,sig text,updated real);
        create table if not exists observations(key text primary key,payload text,updated real);
        create table if not exists stats(id integer primary key check(id=1),bytes integer not null); insert or ignore into stats values(1,0);
        create trigger if not exists addbytes after insert on pending begin update stats set bytes=bytes+new.nbytes where id=1;end;
        create trigger if not exists subbytes after delete on pending begin update stats set bytes=bytes-old.nbytes where id=1;end;
        create index if not exists priority_idx on pending(priority);''')
    def put(self,topic,msg):
        with self.lock,self.db:
            def check(key,t,sig,period):
                r=self.db.execute('select t,sig from sampling where key=?',(key,)).fetchone()
                if r and t<r[0]:return False
                if r and t==r[0]:return False
                if r and t-r[0]<period-1e-6 and r[1]==sig:return False
                self.db.execute('insert or replace into sampling values(?,?,?,?)',(key,t,sig,time.time()));return True
            rows=normalize(topic,msg,check)
            for r in rows:
                if r.get('type') in ('agv','charging') and r['dataset'] in ('telemetry','charging') and r.get('simulation_time_s') is not None:
                    key=r['run_id']+'|'+r['asset_id'];prev=self.db.execute('select payload from observations where key=?',(key,)).fetchone()
                    new=update(r,json.loads(prev[0]) if prev else None)
                    self.db.execute('insert or replace into observations values(?,?,?)',(key,json.dumps(new,allow_nan=False),time.time()))
                p=json.dumps(r,separators=(',',':'),allow_nan=False); n=len(p.encode())
                if n>65536:raise ValueError('record exceeds 64 KiB')
                self.db.execute('insert or ignore into pending values(?,?,?,?)',(r['record_id'],p,n,0 if r['dataset'] in ('alarms','incidents','production','system_errors') else 1))
            if self.db.execute('select bytes from stats').fetchone()[0]>self.limit:raise Full('local spool full; withholding MQTT acknowledgement')
            return len(rows)
    def batch(self):
        with self.lock:
            rows=self.db.execute('select id,payload,nbytes from pending order by priority,rowid limit 500').fetchall();out=[];n=0
            for r in rows:
                if n+r[2]>3*1024*1024:break
                out.append((r[0],json.loads(r[1])));n+=r[2]
            return out
    def done(self,ids):
        with self.lock,self.db:self.db.executemany('delete from pending where id=?',[(x,) for x in ids])
    def stats(self):
        with self.lock:return self.db.execute('select count(*),coalesce(sum(nbytes),0) from pending').fetchone()
    def maintenance(self):
        with self.lock,self.db:
            for table in ('sampling','observations'):self.db.execute(f'delete from {table} where updated<?',(time.time()-10*86400,))
        with self.lock:self.db.execute('pragma wal_checkpoint(PASSIVE)')
