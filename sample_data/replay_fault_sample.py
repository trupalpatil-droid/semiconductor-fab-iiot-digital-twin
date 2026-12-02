"""Replay the bundled fault scenario in an isolated in-memory edge database."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'iiot_factory_v02'))
from edge_processor import Edge
from shared import config


def main():
    cfg = config('mqtt.json')
    cfg.update(enabled=False, trial_mode=False)
    edge = Edge(':memory:', cfg, quiet=True)
    try:
        fixture = ROOT / 'iiot_factory_v02/fixtures/fault_scenario.jsonl'
        for line in fixture.read_text(encoding='utf-8').splitlines():
            edge.process(json.loads(line))
        rows = [json.loads(r[0]) for r in edge.db.execute('SELECT payload FROM alarm_history ORDER BY rowid')]
        fields = ['record_sim_s','record_utc','asset_id','classification','condition','lifecycle_action','status','alarm_id','incident_id','parent_alarm_id','root_cause_asset','duration_s']
        target = Path(__file__).with_name('fault_replay_results.csv')
        with target.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(rows)
        assert len(rows) == 6
        assert sum(r['lifecycle_action'] == 'OPEN' for r in rows) == 3
        assert sum(r['lifecycle_action'] == 'CLEAR' for r in rows) == 3
        print(f'{len(rows)} lifecycle records written to {target.name}')
    finally:
        edge.db.close()


if __name__ == '__main__':
    main()
