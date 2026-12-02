from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'collector'),str(ROOT/'azure_server'),str(ROOT.parent/'IIoT_Layer5_Application')]
from buffer import Buffer,Full
from system_error_archive import Archive
from system_errors import SystemErrors
from server import normalize_row,columns
import pytest

def test_archive_lifecycle_and_replay(tmp_path):
    j=SystemErrors(tmp_path/'app.sqlite');b=Buffer(tmp_path/'spool.sqlite');a=Archive(b,tmp_path/'app.sqlite')
    j.observe('MQTT connection',True,'offline','run-a');assert a.poll()==1;assert a.poll()==0
    j.observe('MQTT connection',False);j.reset();assert a.poll()==2
    rows=[r for _,r in b.batch()];assert len(rows)==3;assert {r['lifecycle_action'] for r in rows}=={'OPEN','RECOVERED','ACKNOWLEDGED'};assert len({r['system_error_id'] for r in rows})==1
    for r in rows:assert normalize_row(r)[1]=='system_errors'
    assert columns([], 'system_errors')
    with b.db:b.db.execute('delete from system_audit_cursor')
    assert a.poll()==3;assert len(b.batch())==3
    j.db.close();b.db.close()
def test_full_spool_does_not_advance_cursor(tmp_path):
    j=SystemErrors(tmp_path/'app.sqlite');j.occurrence('test','observed');b=Buffer(tmp_path/'spool.sqlite',1);a=Archive(b,tmp_path/'app.sqlite')
    with pytest.raises(Full):a.poll()
    assert b.stats()==(0,0);b.limit=1024*1024;assert a.poll()==1
    j.db.close();b.db.close()
