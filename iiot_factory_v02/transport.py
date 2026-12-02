"""Ordered durable TCP journal; acknowledged entries are reclaimed."""
import socket, sqlite3, threading, time, queue, os
from shared import ROOT, encode
class Journal:
 def __init__(self,path=None,host='127.0.0.1',port=8765):
  self.path=str(path or ROOT/'logs'/'simulation.sqlite');self.host=host;self.port=port;self.q=queue.Queue(maxsize=1000);self.stop=threading.Event();self.connected=False;self.error=None;self.fatal=None;self.pending=0
  os.makedirs(os.path.dirname(os.path.abspath(self.path)),exist_ok=True)
  db=sqlite3.connect(self.path);db.execute('pragma journal_mode=WAL');db.execute('create table if not exists journal (id integer primary key autoincrement, run text, seq integer, payload text, sent integer default 0, unique(run,seq))');db.execute('delete from journal where sent=1');db.commit();db.close()
  self.writer=threading.Thread(target=self.write,daemon=True);self.sender=threading.Thread(target=self.send,daemon=True);self.writer.start();self.sender.start()
 def emit(self,e):
  while not self.stop.is_set():
   if self.fatal:raise RuntimeError(self.fatal)
   try:self.q.put(e,timeout=.2);return
   except queue.Full:continue
  raise RuntimeError('Journal stopped')
 def write(self):
  db=sqlite3.connect(self.path,timeout=30)
  while not self.stop.is_set() or not self.q.empty():
   try:e=self.q.get(timeout=.1)
   except queue.Empty:continue
   batch=[e]
   while len(batch)<100:
    try:batch.append(self.q.get_nowait())
    except queue.Empty:break
   try:
    db.executemany('insert or ignore into journal(run,seq,payload) values(?,?,?)',[(x['run_id'],x['seq'],encode(x)) for x in batch]);db.commit()
   except Exception as exc:self.fatal='Journal write failed: '+str(exc);self.error=self.fatal;print(self.fatal,flush=True);break
   for _ in batch:self.q.task_done()
  db.close()
 def send(self):
  db=sqlite3.connect(self.path,timeout=30);delay=.2
  while not self.stop.is_set():
   try:
    with socket.create_connection((self.host,self.port),timeout=5) as sock, sock.makefile('rwb') as f:
     sock.settimeout(60);self.connected=True;self.error=None;delay=.2
     while not self.stop.is_set():
      rows=db.execute('select id,run,seq,payload from journal order by id limit 20').fetchall()
      if not rows:self.stop.wait(.05);continue
      # One batch on the wire; no SQLite write lock while waiting for network ACKs.
      f.write(('\n'.join(r[3] for r in rows)+'\n').encode());f.flush()
      ack=[]
      try:
       for rid,run,seq,_ in rows:
        if f.readline()!=b'OK\n':raise OSError('missing commit acknowledgement')
        ack.append((rid,run,seq))
      finally:
       if ack:
        with db:db.executemany('delete from journal where id=? and run=? and seq=?',ack)
   except (OSError,sqlite3.Error) as exc:self.connected=False;self.error=str(exc);self.stop.wait(delay);delay=min(5,delay*2)
  self.connected=False;db.close()
 def close(self):self.stop.set();self.writer.join(35);self.sender.join(2)
