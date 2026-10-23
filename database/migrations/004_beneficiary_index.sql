-- Additive migration: index for the one-person-one-application check. No data is changed.
CREATE INDEX IF NOT EXISTS idx_app_bank_dob ON applications(bank_account, dob);
