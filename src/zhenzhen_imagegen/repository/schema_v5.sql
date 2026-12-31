-- v5. Run under exclusive ownership with foreign_keys OFF and legacy_alter_table ON.
ALTER TABLE remote_tasks RENAME TO old_remote;
ALTER TABLE attempts RENAME TO old_attempts;
ALTER TABLE reference_assets RENAME TO old_assets;
ALTER TABLE image_artifacts RENAME TO old_images;
ALTER TABLE tasks RENAME TO old_tasks;

CREATE TABLE tasks (
 task_id TEXT PRIMARY KEY,
 batch_id TEXT REFERENCES batches ON DELETE RESTRICT,
 idempotency_key TEXT NOT NULL UNIQUE CHECK(length(idempotency_key) BETWEEN 1 AND 128),
 upstream_idempotency_key TEXT UNIQUE,
 provider TEXT NOT NULL, credential_identity TEXT CHECK(length(credential_identity)>0),
 resolved_model TEXT NOT NULL, model_family TEXT, channel TEXT,
 operation TEXT NOT NULL CHECK(operation IN ('text_to_image','image_to_image','animated_gif','vector_svg','layer_decomposition')),
 provider_execution_mode TEXT NOT NULL CHECK(provider_execution_mode IN ('sync','async')),
 contract_version TEXT NOT NULL, snapshot_version INTEGER NOT NULL CHECK(snapshot_version>0),
 digest_version INTEGER NOT NULL CHECK(digest_version>0),
 requested_size TEXT, width INTEGER CHECK(width>0), height INTEGER CHECK(height>0),
 resolution TEXT, output_format TEXT, expected_count INTEGER CHECK(expected_count BETWEEN 1 AND 6),
 input_digest TEXT NOT NULL CHECK(length(input_digest)=64),
 resolved_digest TEXT NOT NULL CHECK(length(resolved_digest)=64),
 snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json) AND json_type(snapshot_json)='object'),
 status TEXT NOT NULL CHECK(status IN ('queued','uploading','submitting','running','retry_wait','materializing','recovery_pending','unknown','succeeded','failed','expired','cancelled','closed')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
 deadline_at INTEGER NOT NULL CHECK(deadline_at=created_at+600000), completed_at INTEGER,
 attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count BETWEEN 0 AND 3),
 next_attempt_at INTEGER, revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
 generation_slot_held INTEGER NOT NULL DEFAULT 0 CHECK(generation_slot_held IN (0,1)),
 slot_acquired_at INTEGER,slot_released_at INTEGER,slot_release_reason TEXT,
 error_category TEXT,error_cause TEXT,error_phase TEXT,error_message TEXT,response_ref TEXT,
 CHECK((width IS NULL)=(height IS NULL)),
 CHECK(status!='retry_wait' OR next_attempt_at IS NOT NULL),
 CHECK(digest_version=1 OR (input_digest NOT GLOB '*[^0-9a-f]*' AND resolved_digest NOT GLOB '*[^0-9a-f]*' AND status!='cancelled')),
 UNIQUE(task_id,provider)
) STRICT;

INSERT INTO tasks(task_id,batch_id,idempotency_key,provider,resolved_model,model_family,channel,
 operation,provider_execution_mode,contract_version,snapshot_version,digest_version,requested_size,
 width,height,output_format,input_digest,resolved_digest,snapshot_json,status,created_at,updated_at,
 deadline_at,attempt_count,next_attempt_at,revision,generation_slot_held,error_category,error_message,response_ref)
SELECT t.task_id,t.batch_id,t.idempotency_key,'aiT8starOrg',t.resolved_model,t.family,t.channel,
 CASE coalesce(f.output_format,json_extract(t.snapshot_json,'$.output_format'))
 WHEN 'gif' THEN 'animated_gif' WHEN 'svg' THEN 'vector_svg'
 ELSE CASE WHEN EXISTS(SELECT 1 FROM old_assets a WHERE a.task_id=t.task_id)
 THEN 'image_to_image' ELSE 'text_to_image' END END,
 CASE WHEN r.task_id IS NOT NULL THEN 'async' ELSE coalesce(json_extract(t.snapshot_json,'$.execution_mode'),'sync') END,
 't8-star-v1',coalesce(f.snapshot_version,json_extract(t.snapshot_json,'$.snapshot_version'),1),1,
 CASE WHEN t.width IS NOT NULL THEN t.width||'x'||t.height ELSE json_extract(t.snapshot_json,'$.size') END,
 t.width,t.height,coalesce(f.output_format,json_extract(t.snapshot_json,'$.output_format')),
 t.input_digest,t.resolved_digest,t.snapshot_json,t.status,t.created_at,t.updated_at,t.deadline_at,
 t.attempt_count,t.next_attempt_at,t.revision,
 CASE WHEN t.status IN ('submitting','unknown') OR (t.status='closed' AND coalesce(c.previous_status,'unknown')='unknown') THEN 1 ELSE 0 END,
 t.error_category,t.error_message,t.response_ref
FROM old_tasks t LEFT JOIN task_format_options f USING(task_id)
 LEFT JOIN old_remote r USING(task_id) LEFT JOIN closure_records c USING(task_id);

CREATE TABLE attempts (
 task_id TEXT NOT NULL REFERENCES tasks ON DELETE RESTRICT,
 attempt_no INTEGER NOT NULL CHECK(attempt_no BETWEEN 1 AND 3),
 attempt_id TEXT UNIQUE,started_at INTEGER NOT NULL,finished_at INTEGER,
 submission_certainty TEXT NOT NULL CHECK(submission_certainty IN ('prepared','not_sent','unknown','response_received','rejected','accepted')),
 http_status INTEGER CHECK(http_status BETWEEN 100 AND 599),error_category TEXT,error_cause TEXT,error_message TEXT,
 response_ref TEXT,header_remote_id TEXT,body_remote_id TEXT,retry_after_ms INTEGER CHECK(retry_after_ms>=0),
 PRIMARY KEY(task_id,attempt_no), UNIQUE(task_id,attempt_id),
 CHECK(finished_at IS NULL OR finished_at>=started_at),
 CHECK(submission_certainty!='accepted' OR attempt_id IS NOT NULL)
) STRICT;
INSERT INTO attempts(task_id,attempt_no,started_at,finished_at,submission_certainty,http_status,error_category,error_message,response_ref)
SELECT task_id,attempt_no,started_at,finished_at,submission_certainty,http_status,error_category,error_message,response_ref FROM old_attempts;

CREATE TABLE remote_tasks (
 task_id TEXT PRIMARY KEY, provider TEXT NOT NULL,credential_identity TEXT CHECK(length(credential_identity)>0),
 remote_id TEXT NOT NULL CHECK(length(trim(remote_id))>0), accepted_attempt_id TEXT,
 remote_status TEXT,normalized_status TEXT CHECK(normalized_status IN ('pending','running','completed','failed','unknown')),
 submitted_at INTEGER,accepted_at INTEGER,updated_at INTEGER NOT NULL,terminal_at INTEGER,
 last_polled_at INTEGER,next_poll_at INTEGER,poll_count INTEGER NOT NULL DEFAULT 0 CHECK(poll_count>=0),
 poll_failure_count INTEGER NOT NULL DEFAULT 0 CHECK(poll_failure_count>=0),last_poll_error TEXT,
 reconciliation_started_at INTEGER,reconciliation_deadline_at INTEGER,reconciliation_count INTEGER NOT NULL DEFAULT 0 CHECK(reconciliation_count>=0),
 polling_paused_reason TEXT,last_response_ref TEXT,failure_reason TEXT,revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
 FOREIGN KEY(task_id,provider) REFERENCES tasks(task_id,provider) ON DELETE RESTRICT,
 FOREIGN KEY(task_id,accepted_attempt_id) REFERENCES attempts(task_id,attempt_id) ON DELETE RESTRICT,
 CHECK(credential_identity IS NOT NULL OR (next_poll_at IS NULL AND polling_paused_reason IS 'legacy_identity_unknown'))
) STRICT;
INSERT INTO remote_tasks(task_id,provider,remote_id,remote_status,normalized_status,updated_at,polling_paused_reason)
SELECT task_id,CASE WHEN provider IN ('t8-star','aiT8starOrg') THEN 'aiT8starOrg' ELSE provider END,remote_id,remote_status,
 CASE remote_status WHEN 'SUCCESS' THEN 'completed' WHEN 'FAILURE' THEN 'failed' WHEN 'IN_PROGRESS' THEN 'running'
 WHEN 'SUBMITTED' THEN 'pending' WHEN 'NOT_START' THEN 'pending' ELSE 'unknown' END,updated_at,'legacy_identity_unknown' FROM old_remote;
CREATE UNIQUE INDEX remote_tasks_identity ON remote_tasks(provider,credential_identity,remote_id) WHERE credential_identity IS NOT NULL;
CREATE INDEX remote_tasks_poll_due ON remote_tasks(next_poll_at,task_id) WHERE next_poll_at IS NOT NULL;

CREATE TABLE image_artifacts (
 task_id TEXT NOT NULL REFERENCES tasks ON DELETE RESTRICT,
 image_index INTEGER NOT NULL,artifact_type TEXT NOT NULL CHECK(artifact_type IN ('single_image','image_group','animated_gif','vector_svg','layer_group')),
 local_path TEXT NOT NULL UNIQUE,path_kind TEXT NOT NULL CHECK(path_kind IN ('managed_relative','legacy_absolute')),
 sha256 TEXT NOT NULL CHECK(length(sha256)=64),mime_type TEXT NOT NULL,bytes INTEGER NOT NULL CHECK(bytes>0),
 width INTEGER NOT NULL CHECK(width>0),height INTEGER NOT NULL CHECK(height>0),revised_prompt TEXT,created_at INTEGER NOT NULL,
 PRIMARY KEY(task_id,image_index),
 CHECK(image_index BETWEEN 0 AND CASE WHEN artifact_type='layer_group' THEN 5 ELSE 3 END)
) STRICT;
INSERT INTO image_artifacts SELECT task_id,image_index,
 CASE mime_type WHEN 'image/gif' THEN 'animated_gif' WHEN 'image/svg+xml' THEN 'vector_svg'
 ELSE CASE WHEN count(*) OVER(PARTITION BY task_id)>1 THEN 'image_group' ELSE 'single_image' END END,
 local_path,'legacy_absolute',sha256,mime_type,bytes,width,height,revised_prompt,created_at FROM old_images;

CREATE TABLE reference_assets (
 asset_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks ON DELETE RESTRICT,
 asset_kind TEXT NOT NULL, input_index INTEGER, role TEXT,created_at INTEGER NOT NULL,
 source_kind TEXT NOT NULL,local_path TEXT,source_task_id TEXT,source_image_index INTEGER,
 source_url_digest TEXT CHECK(length(source_url_digest)=64),source_url_encrypted BLOB,
 sha256 TEXT CHECK(length(sha256)=64),mime_type TEXT,bytes INTEGER CHECK(bytes>0),width INTEGER CHECK(width>0),height INTEGER CHECK(height>0),
 UNIQUE(task_id,asset_id),
 FOREIGN KEY(source_task_id,source_image_index) REFERENCES image_artifacts ON DELETE RESTRICT,
 CHECK((asset_kind='reference' AND input_index IS NOT NULL AND input_index BETWEEN 0 AND 15)
 OR (asset_kind IN ('mask','markup') AND input_index IS NULL)),
 CHECK((source_kind='local_file' AND local_path IS NOT NULL AND source_task_id IS NULL AND source_image_index IS NULL AND source_url_digest IS NULL AND source_url_encrypted IS NULL)
 OR (source_kind='task_artifact' AND local_path IS NULL AND source_task_id IS NOT NULL AND source_image_index IS NOT NULL AND source_url_digest IS NULL AND source_url_encrypted IS NULL)
 OR (source_kind='public_url' AND local_path IS NULL AND source_task_id IS NULL AND source_image_index IS NULL AND source_url_digest IS NOT NULL AND source_url_encrypted IS NOT NULL)),
 CHECK(source_kind='public_url' OR (sha256 IS NOT NULL AND mime_type IS NOT NULL AND bytes IS NOT NULL AND width IS NOT NULL AND height IS NOT NULL))
) STRICT;
INSERT INTO reference_assets(asset_id,task_id,asset_kind,input_index,created_at,source_kind,local_path,sha256,mime_type,bytes,width,height)
 SELECT a.asset_id,a.task_id,'reference',a.input_index,t.created_at,a.source_kind,a.local_path,a.sha256,a.mime_type,a.bytes,a.width,a.height
 FROM old_assets a JOIN tasks t USING(task_id);
CREATE UNIQUE INDEX reference_assets_position ON reference_assets(task_id,input_index) WHERE asset_kind='reference';
CREATE UNIQUE INDEX reference_assets_edit_layer ON reference_assets(task_id) WHERE asset_kind IN ('mask','markup');

DROP TABLE old_remote;
DROP TABLE old_attempts;
DROP TABLE old_assets;
DROP TABLE old_images;
DROP TABLE old_tasks;
CREATE INDEX tasks_history ON tasks(created_at DESC,task_id DESC);
CREATE INDEX tasks_status_history ON tasks(status,created_at DESC,task_id DESC);
CREATE INDEX tasks_model_history ON tasks(resolved_model,created_at DESC,task_id DESC);
CREATE INDEX tasks_provider_history ON tasks(provider,created_at DESC,task_id DESC);
CREATE INDEX tasks_ready ON tasks(status,next_attempt_at,created_at,task_id);
CREATE INDEX tasks_held_slots ON tasks(task_id) WHERE generation_slot_held=1;

ALTER TABLE task_events ADD COLUMN event_type TEXT;
ALTER TABLE task_events ADD COLUMN attempt_id TEXT REFERENCES attempts(attempt_id) ON DELETE RESTRICT;
ALTER TABLE task_events ADD COLUMN task_revision INTEGER;
ALTER TABLE task_events ADD COLUMN details_json TEXT CHECK(json_valid(details_json) AND json_type(details_json)='object' OR details_json IS NULL);
CREATE INDEX task_events_timeline ON task_events(task_id,created_at DESC,event_id DESC);
ALTER TABLE pending_image_artifacts ADD COLUMN candidate_kind TEXT NOT NULL DEFAULT 'legacy_unverified'
 CHECK(candidate_kind IN ('size_confirmation','format_mismatch','animation_missing','vector_missing','legacy_unverified','quarantined'));
ALTER TABLE pending_image_artifacts ADD COLUMN validation_status TEXT NOT NULL DEFAULT 'unverified';
ALTER TABLE pending_image_artifacts ADD COLUMN reason_code TEXT;
ALTER TABLE pending_image_artifacts ADD COLUMN evidence_level TEXT NOT NULL DEFAULT 'legacy_unverified';
ALTER TABLE pending_image_artifacts ADD COLUMN created_at INTEGER;
ALTER TABLE pending_image_artifacts ADD COLUMN updated_at INTEGER;

CREATE TABLE authorization_plans (
 plan_id TEXT PRIMARY KEY,task_id TEXT REFERENCES tasks ON DELETE RESTRICT,batch_id TEXT REFERENCES batches ON DELETE RESTRICT,
 schema_version INTEGER NOT NULL CHECK(schema_version=1),action TEXT NOT NULL,provider TEXT NOT NULL,model TEXT NOT NULL,
 task_version INTEGER NOT NULL CHECK(task_version>=0),request_digest TEXT NOT NULL CHECK(length(request_digest)=64 AND request_digest NOT GLOB '*[^0-9a-f]*'),
 assets_json TEXT NOT NULL CHECK(json_valid(assets_json) AND json_type(assets_json)='array'),
 generation_count INTEGER NOT NULL CHECK(generation_count>0),max_amount TEXT CHECK(max_amount IS NULL OR (max_amount GLOB '[0-9]*' AND max_amount NOT GLOB '*[^0-9.]*' AND max_amount NOT LIKE '%.%.%' AND max_amount NOT LIKE '%.')),currency TEXT,
 credential_identity TEXT NOT NULL CHECK(length(trim(credential_identity))>0),
 expires_at INTEGER NOT NULL,approved_at INTEGER,consumed_at INTEGER,rejected_at INTEGER,
 CHECK((task_id IS NULL)!=(batch_id IS NULL)),CHECK((max_amount IS NULL)=(currency IS NULL)),
 CHECK(approved_at IS NULL OR (approved_at>=0 AND approved_at<expires_at AND rejected_at IS NULL)),
 CHECK(consumed_at IS NULL OR (approved_at IS NOT NULL AND consumed_at>=approved_at AND consumed_at<expires_at))
) STRICT;
CREATE INDEX authorization_task ON authorization_plans(task_id,action,expires_at);
CREATE INDEX authorization_batch ON authorization_plans(batch_id,action,expires_at);

CREATE TABLE task_costs (
 task_id TEXT PRIMARY KEY REFERENCES tasks ON DELETE RESTRICT,
 estimate_status TEXT NOT NULL DEFAULT 'not_requested' CHECK(estimate_status IN ('available','unavailable','unsupported','failed','not_requested')),
 estimated_amount TEXT CHECK(estimated_amount IS NULL OR (estimated_amount GLOB '[0-9]*' AND estimated_amount NOT GLOB '*[^0-9.]*' AND estimated_amount NOT LIKE '%.%.%' AND estimated_amount NOT LIKE '%.')),currency TEXT,approximate INTEGER CHECK(approximate IN (0,1)),estimate_basis_json TEXT CHECK(estimate_basis_json IS NULL OR (json_valid(estimate_basis_json) AND json_type(estimate_basis_json)='object')),estimate_range_json TEXT CHECK(estimate_range_json IS NULL OR (json_valid(estimate_range_json) AND json_type(estimate_range_json)='object')),
 estimate_confidence TEXT,estimated_at INTEGER,max_cost TEXT CHECK(max_cost IS NULL OR (max_cost GLOB '[0-9]*' AND max_cost NOT GLOB '*[^0-9.]*' AND max_cost NOT LIKE '%.%.%' AND max_cost NOT LIKE '%.')),budget_currency TEXT,budget_status TEXT,budget_checked_at INTEGER,
 actual_amount TEXT CHECK(actual_amount IS NULL OR (actual_amount GLOB '[0-9]*' AND actual_amount NOT GLOB '*[^0-9.]*' AND actual_amount NOT LIKE '%.%.%' AND actual_amount NOT LIKE '%.')), settlement_status TEXT NOT NULL DEFAULT 'unknown' CHECK(settlement_status IN ('unknown','pending','settled','not_charged','partially_refunded','refunded')),
 settled_at INTEGER,refund_amount TEXT CHECK(refund_amount IS NULL OR (refund_amount GLOB '[0-9]*' AND refund_amount NOT GLOB '*[^0-9.]*' AND refund_amount NOT LIKE '%.%.%' AND refund_amount NOT LIKE '%.')),usage_json TEXT CHECK(usage_json IS NULL OR (json_valid(usage_json) AND json_type(usage_json)='object')),enhancement_enabled INTEGER CHECK(enhancement_enabled IN (0,1)),
 enhancement_amount TEXT CHECK(enhancement_amount IS NULL OR (enhancement_amount GLOB '[0-9]*' AND enhancement_amount NOT GLOB '*[^0-9.]*' AND enhancement_amount NOT LIKE '%.%.%' AND enhancement_amount NOT LIKE '%.')),enhancement_currency TEXT,enhancement_usage_json TEXT CHECK(enhancement_usage_json IS NULL OR (json_valid(enhancement_usage_json) AND json_type(enhancement_usage_json)='object')),
 CHECK((estimate_status='available')=(estimated_amount IS NOT NULL)),
 CHECK(estimated_amount IS NULL AND actual_amount IS NULL AND refund_amount IS NULL OR currency IS NOT NULL),
 CHECK((max_cost IS NULL)=(budget_currency IS NULL)),
 CHECK(enhancement_amount IS NULL OR enhancement_currency IS NOT NULL),
 CHECK(settlement_status!='unknown' OR (actual_amount IS NULL AND settled_at IS NULL))
) STRICT;
INSERT INTO task_costs(task_id) SELECT task_id FROM tasks;
CREATE TABLE batch_budgets (
 batch_id TEXT PRIMARY KEY REFERENCES batches ON DELETE RESTRICT,max_total_cost TEXT CHECK(max_total_cost IS NULL OR (max_total_cost GLOB '[0-9]*' AND max_total_cost NOT GLOB '*[^0-9.]*' AND max_total_cost NOT LIKE '%.%.%' AND max_total_cost NOT LIKE '%.')),budget_currency TEXT,estimated_totals_json TEXT CHECK(estimated_totals_json IS NULL OR (json_valid(estimated_totals_json) AND json_type(estimated_totals_json)='object')),
 estimated_count INTEGER NOT NULL CHECK(estimated_count>=0),unavailable_count INTEGER NOT NULL CHECK(unavailable_count>=0),
 reused_count INTEGER NOT NULL CHECK(reused_count>=0),estimate_complete INTEGER NOT NULL CHECK(estimate_complete IN (0,1)),
 budget_status TEXT NOT NULL,checked_at INTEGER,CHECK((max_total_cost IS NULL)=(budget_currency IS NULL))
) STRICT;
CREATE TABLE upload_cache (
 upload_id TEXT PRIMARY KEY,provider TEXT NOT NULL,credential_identity TEXT NOT NULL CHECK(length(credential_identity)>0),
 asset_sha256 TEXT NOT NULL CHECK(length(asset_sha256)=64 AND asset_sha256 NOT GLOB '*[^0-9a-f]*'),
 file_type TEXT NOT NULL,mime_type TEXT NOT NULL,bytes INTEGER NOT NULL CHECK(bytes>0),
 url_encrypted BLOB,uploaded_at INTEGER NOT NULL,expires_at INTEGER NOT NULL,reusable_until INTEGER NOT NULL,last_used_at INTEGER,
 invalidated_at INTEGER,invalid_reason TEXT,
 CHECK(expires_at>uploaded_at AND reusable_until<=expires_at-1800000),
 CHECK(url_encrypted IS NOT NULL OR invalidated_at IS NOT NULL)
) STRICT;
CREATE INDEX upload_cache_lookup ON upload_cache(provider,credential_identity,asset_sha256,reusable_until DESC);
CREATE TABLE task_uploads (
 task_upload_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,asset_id TEXT NOT NULL,upload_id TEXT NOT NULL REFERENCES upload_cache ON DELETE RESTRICT,
 purpose TEXT NOT NULL CHECK(purpose IN ('estimate','generation')),reused INTEGER NOT NULL CHECK(reused IN (0,1)),
 linked_at INTEGER NOT NULL,superseded_at INTEGER,
 FOREIGN KEY(task_id,asset_id) REFERENCES reference_assets(task_id,asset_id) ON DELETE RESTRICT
) STRICT;
CREATE UNIQUE INDEX task_uploads_active ON task_uploads(task_id,asset_id,purpose) WHERE superseded_at IS NULL;
CREATE TABLE result_manifests (
 task_id TEXT PRIMARY KEY REFERENCES tasks ON DELETE RESTRICT,manifest_version INTEGER NOT NULL CHECK(manifest_version>0),
 artifact_type TEXT NOT NULL CHECK(artifact_type IN ('single_image','image_group','animated_gif','vector_svg','layer_group')),
 expected_count INTEGER CHECK(expected_count BETWEEN 1 AND 6),reported_count INTEGER CHECK(reported_count BETWEEN 0 AND 6),
 manifest_json TEXT NOT NULL CHECK(json_valid(manifest_json) AND json_type(manifest_json)='object'),
 manifest_digest TEXT NOT NULL CHECK(length(manifest_digest)=64 AND manifest_digest NOT GLOB '*[^0-9a-f]*'),sources_encrypted BLOB,
 expires_at INTEGER,received_at INTEGER NOT NULL,updated_at INTEGER NOT NULL,revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0)
) STRICT;
CREATE TABLE slot_release_records (
 release_id TEXT PRIMARY KEY,task_id TEXT NOT NULL UNIQUE REFERENCES closure_records(task_id) ON DELETE RESTRICT,
 previous_status TEXT NOT NULL,remote_id_present INTEGER NOT NULL CHECK(remote_id_present IN (0,1)),
 authorization_method TEXT NOT NULL,authorization_ref TEXT NOT NULL REFERENCES authorization_plans(plan_id) ON DELETE RESTRICT,
 risk_disclosure_version INTEGER NOT NULL,reason TEXT NOT NULL,task_revision INTEGER NOT NULL,released_at INTEGER NOT NULL
) STRICT;
