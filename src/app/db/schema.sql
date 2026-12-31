-- ClinicAI PostgreSQL schema (docs/05-lld.md §5.3 + docs/10 §10.2)
-- Apply: psql "$DATABASE_URL" -f src/app/db/schema.sql

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS tenants (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name           TEXT NOT NULL,
  phone_number   TEXT UNIQUE NOT NULL,
  timezone       TEXT NOT NULL DEFAULT 'Asia/Kolkata',
  slot_minutes   INT NOT NULL DEFAULT 15,
  languages      TEXT[] NOT NULL DEFAULT '{hi,en}',
  agent_name     TEXT NOT NULL DEFAULT 'Sahayika',
  fallback_number TEXT NOT NULL DEFAULT '',
  prompt_version TEXT NOT NULL DEFAULT 'v1',
  active         BOOLEAN NOT NULL DEFAULT true,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS doctors (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  UUID NOT NULL REFERENCES tenants(id),
  name       TEXT NOT NULL,
  specialty  TEXT NOT NULL DEFAULT '',
  active     BOOLEAN NOT NULL DEFAULT true
);
CREATE INDEX IF NOT EXISTS idx_doctors_tenant ON doctors(tenant_id);

CREATE TABLE IF NOT EXISTS working_hours (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  UUID NOT NULL REFERENCES tenants(id),
  doctor_id  UUID REFERENCES doctors(id),
  weekday    SMALLINT NOT NULL CHECK (weekday BETWEEN 0 AND 6), -- 0=Mon
  start_time TIME NOT NULL,
  end_time   TIME NOT NULL
);

CREATE TABLE IF NOT EXISTS blackouts (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  UUID NOT NULL REFERENCES tenants(id),
  doctor_id  UUID REFERENCES doctors(id),
  starts_at  TIMESTAMPTZ NOT NULL,
  ends_at    TIMESTAMPTZ NOT NULL,
  reason     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS patients (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         UUID NOT NULL REFERENCES tenants(id),
  phone             TEXT NOT NULL,
  name              TEXT NOT NULL DEFAULT '',
  preferred_lang    TEXT NOT NULL DEFAULT 'hi',
  consent_at        TIMESTAMPTZ,
  consent_declined  BOOLEAN NOT NULL DEFAULT false,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, phone)
);
CREATE INDEX IF NOT EXISTS idx_patients_phone ON patients(tenant_id, phone);

CREATE TABLE IF NOT EXISTS appointments (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      UUID NOT NULL REFERENCES tenants(id),
  doctor_id      UUID NOT NULL REFERENCES doctors(id),
  patient_id     UUID REFERENCES patients(id),
  patient_name   TEXT NOT NULL,
  patient_phone  TEXT NOT NULL,
  starts_at      TIMESTAMPTZ NOT NULL,
  ends_at        TIMESTAMPTZ NOT NULL,
  status         TEXT NOT NULL DEFAULT 'confirmed',
  language       TEXT NOT NULL DEFAULT 'hi',
  source         TEXT NOT NULL DEFAULT 'voice',
  call_id        TEXT NOT NULL DEFAULT '',
  confirmation_code TEXT NOT NULL DEFAULT '',
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_appt_slot ON appointments(tenant_id, doctor_id, starts_at)
  WHERE status = 'confirmed';
CREATE INDEX IF NOT EXISTS idx_appt_phone ON appointments(tenant_id, patient_phone);
CREATE INDEX IF NOT EXISTS idx_appt_patient ON appointments(tenant_id, patient_id, starts_at DESC);

-- Prevents double-booking (atomic)
CREATE UNIQUE INDEX IF NOT EXISTS uq_appt_active_slot
  ON appointments(tenant_id, doctor_id, starts_at)
  WHERE status = 'confirmed';

CREATE TABLE IF NOT EXISTS appointment_events (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      UUID NOT NULL REFERENCES tenants(id),
  appointment_id UUID NOT NULL REFERENCES appointments(id),
  patient_id     UUID REFERENCES patients(id),
  event_type     TEXT NOT NULL,
  old_starts_at  TIMESTAMPTZ,
  new_starts_at  TIMESTAMPTZ,
  actor          TEXT NOT NULL DEFAULT 'voice_agent',
  call_id        TEXT NOT NULL DEFAULT '',
  metadata       JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_appt_events_appt ON appointment_events(tenant_id, appointment_id, created_at);
CREATE INDEX IF NOT EXISTS idx_appt_events_patient ON appointment_events(tenant_id, patient_id, created_at DESC);

CREATE TABLE IF NOT EXISTS calls (
  id               TEXT PRIMARY KEY,
  tenant_id        UUID NOT NULL REFERENCES tenants(id),
  direction        TEXT NOT NULL DEFAULT 'inbound',
  from_number      TEXT NOT NULL DEFAULT '',
  patient_id       UUID REFERENCES patients(id),
  language         TEXT NOT NULL DEFAULT 'hi',
  intent           TEXT NOT NULL DEFAULT '',
  outcome          TEXT NOT NULL DEFAULT '',
  turns            INT NOT NULL DEFAULT 0,
  tokens_in        INT NOT NULL DEFAULT 0,
  tokens_out       INT NOT NULL DEFAULT 0,
  cost_inr         NUMERIC(10,4) NOT NULL DEFAULT 0,
  duration_s       INT NOT NULL DEFAULT 0,
  summary          TEXT NOT NULL DEFAULT '',
  recording_url    TEXT NOT NULL DEFAULT '',
  consent_at       TIMESTAMPTZ,
  consent_declined BOOLEAN NOT NULL DEFAULT false,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_calls_tenant ON calls(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_calls_patient ON calls(tenant_id, patient_id, created_at DESC);

CREATE TABLE IF NOT EXISTS idempotency_keys (
  key        TEXT PRIMARY KEY,
  tenant_id  UUID NOT NULL REFERENCES tenants(id),
  result     JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Row-level security for tenant isolation (doc 05 §5.3)
-- Every query runs in a transaction where the app sets `app.tenant_id`
-- (see PostgresRepository._conn). `app.bypass_rls='on'` is only used for
-- explicit cross-tenant lookups: phone-number routing, platform-admin tenant
-- listings, and globally-addressed call/idempotency lookup. RLS is enforced
-- for the non-owner application role used in production.
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE doctors ENABLE ROW LEVEL SECURITY;
ALTER TABLE working_hours ENABLE ROW LEVEL SECURITY;
ALTER TABLE blackouts ENABLE ROW LEVEL SECURITY;
ALTER TABLE patients ENABLE ROW LEVEL SECURITY;
ALTER TABLE appointments ENABLE ROW LEVEL SECURITY;
ALTER TABLE appointment_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE idempotency_keys ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation ON tenants;
CREATE POLICY tenant_isolation ON tenants
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON doctors;
CREATE POLICY tenant_isolation ON doctors
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON working_hours;
CREATE POLICY tenant_isolation ON working_hours
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON blackouts;
CREATE POLICY tenant_isolation ON blackouts
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON patients;
CREATE POLICY tenant_isolation ON patients
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON appointments;
CREATE POLICY tenant_isolation ON appointments
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON appointment_events;
CREATE POLICY tenant_isolation ON appointment_events
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON calls;
CREATE POLICY tenant_isolation ON calls
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

DROP POLICY IF EXISTS tenant_isolation ON idempotency_keys;
CREATE POLICY tenant_isolation ON idempotency_keys
  USING (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  )
  WITH CHECK (
    current_setting('app.bypass_rls', true) = 'on'
    OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
  );

-- Monthly partitioning for high-volume history (doc 10 §10.6) can be applied
-- before production rollout:
--   ALTER TABLE calls PARTITION BY RANGE (created_at);
--   ALTER TABLE appointment_events PARTITION BY RANGE (created_at);
