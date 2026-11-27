BEGIN;
CREATE TABLE IF NOT EXISTS public.assets (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 inventory_code text NOT NULL UNIQUE,
 name text NOT NULL,
 description text,
 active boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.asset_tags (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 asset_id bigint NOT NULL REFERENCES public.assets(id),
 epc text NOT NULL CHECK (epc <> '' AND epc ~ '^[0-9A-F]+$'),
 assigned_at timestamptz NOT NULL DEFAULT now(),
 unassigned_at timestamptz,
 CHECK (unassigned_at IS NULL OR unassigned_at > assigned_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS asset_tags_active_epc_idx
 ON public.asset_tags (epc) WHERE unassigned_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS asset_tags_active_asset_idx
 ON public.asset_tags (asset_id) WHERE unassigned_at IS NULL;
CREATE INDEX IF NOT EXISTS asset_tags_asset_time_idx ON public.asset_tags (asset_id, assigned_at);
CREATE INDEX IF NOT EXISTS asset_tags_epc_time_idx ON public.asset_tags (epc, assigned_at);
GRANT SELECT, INSERT, UPDATE ON public.assets, public.asset_tags TO rfid_web;
GRANT USAGE, SELECT ON SEQUENCE public.assets_id_seq, public.asset_tags_id_seq TO rfid_web;
COMMIT;
