-- 001_init.sql: Proxy Dot Core Schema on Supabase PostgreSQL

CREATE TABLE IF NOT EXISTS runners (
    runner_id TEXT PRIMARY KEY,
    runner_name TEXT NOT NULL,
    runner_phone TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    auth_token_hash TEXT,
    token_expires_at TIMESTAMPTZ,
    account_status TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (account_status IN ('ACTIVE', 'SUSPENDED', 'INACTIVE')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_runners_status ON runners (account_status);
CREATE INDEX IF NOT EXISTS idx_runners_phone ON runners (runner_phone);

CREATE TABLE IF NOT EXISTS bookings (
    ref TEXT PRIMARY KEY,
    customer_whatsapp TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING_RUNNER'
        CHECK (status IN ('PENDING_RUNNER', 'ACCEPTED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')),
    parsed_request JSONB NOT NULL,
    quote JSONB NOT NULL,
    assigned_runner_id TEXT REFERENCES runners (runner_id) ON DELETE RESTRICT,
    runner_name TEXT,
    runner_contact TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    accepted_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    cancellation_reason TEXT,
    accept_notification_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (accept_notification_status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED')),
    accept_notification_error TEXT,
    accept_notified_at TIMESTAMPTZ,
    complete_notification_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (complete_notification_status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED')),
    complete_notification_error TEXT,
    complete_notified_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_bookings_status_created ON bookings (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_bookings_customer ON bookings (customer_whatsapp, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_bookings_runner ON bookings (assigned_runner_id, status);

CREATE TABLE IF NOT EXISTS location_tracking (
    id BIGSERIAL PRIMARY KEY,
    booking_ref TEXT NOT NULL REFERENCES bookings (ref) ON DELETE CASCADE,
    runner_id TEXT NOT NULL REFERENCES runners (runner_id) ON DELETE CASCADE,
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90.0 AND 90.0),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180.0 AND 180.0),
    accuracy DOUBLE PRECISION CHECK (accuracy IS NULL OR accuracy >= 0),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_location_booking_time ON location_tracking (booking_ref, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_location_runner_time ON location_tracking (runner_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS media_records (
    media_id TEXT PRIMARY KEY,
    booking_ref TEXT NOT NULL REFERENCES bookings (ref) ON DELETE CASCADE,
    runner_id TEXT NOT NULL REFERENCES runners (runner_id) ON DELETE RESTRICT,
    storage_path TEXT NOT NULL UNIQUE,
    media_type TEXT NOT NULL CHECK (media_type IN ('photo', 'video')),
    mime_type TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    description TEXT,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_media_booking_time ON media_records (booking_ref, uploaded_at DESC);

-- Persistent workflow & deduplication tables replacing in-memory dicts/deques
CREATE TABLE IF NOT EXISTS booking_drafts (
    ref TEXT PRIMARY KEY,
    customer_whatsapp TEXT NOT NULL,
    parsed_request JSONB NOT NULL,
    quote JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_drafts_customer_expires ON booking_drafts (customer_whatsapp, expires_at);

CREATE TABLE IF NOT EXISTS pending_intake (
    customer_whatsapp TEXT PRIMARY KEY,
    parsed_request JSONB NOT NULL,
    missing_prompts JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_intake_expires ON pending_intake (expires_at);

CREATE TABLE IF NOT EXISTS processed_webhook_events (
    message_id TEXT PRIMARY KEY,
    sender_whatsapp TEXT,
    message_type TEXT,
    seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_webhook_seen_at ON processed_webhook_events (seen_at);