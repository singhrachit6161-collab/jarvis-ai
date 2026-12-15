-- 002: optional APNs push token per device (iOS). Idempotent.
alter table jarvis.devices add column if not exists push_token text;
alter table jarvis.devices drop constraint if exists devices_push_token_format;
alter table jarvis.devices add constraint devices_push_token_format
    check (push_token is null or push_token ~ '^[0-9a-f]{64,200}$');
