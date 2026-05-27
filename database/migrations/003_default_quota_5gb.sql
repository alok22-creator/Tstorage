UPDATE users
SET storage_limit_gb = 5,
    quota_bytes = 5368709120
WHERE storage_limit_gb = 2;

INSERT OR IGNORE INTO schema_migrations (version) VALUES ('003_default_quota_5gb');
