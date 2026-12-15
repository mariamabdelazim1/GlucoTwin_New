CREATE TABLE linx_upload_connections (
  patient_id text PRIMARY KEY REFERENCES patient_profiles(user_id) ON DELETE CASCADE,
  credential_digest text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_upload_at timestamptz
);
