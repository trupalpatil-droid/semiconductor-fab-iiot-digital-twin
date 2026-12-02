CREATE TABLE IF NOT EXISTS records (
 id text PRIMARY KEY, dataset text NOT NULL, ts timestamptz NOT NULL,
 run_id text NOT NULL, asset_id text NOT NULL, related text[] NOT NULL,
 payload jsonb NOT NULL, received_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rec_dataset_ts ON records(dataset,ts,id);
CREATE INDEX IF NOT EXISTS rec_dataset_run_ts ON records(dataset,run_id,ts,id);
CREATE INDEX IF NOT EXISTS rec_asset ON records(dataset,asset_id,ts,id);
CREATE INDEX IF NOT EXISTS rec_related ON records USING gin(related);
CREATE INDEX IF NOT EXISTS rec_ts ON records(ts);
CREATE INDEX IF NOT EXISTS rec_runs ON records(run_id,ts);
