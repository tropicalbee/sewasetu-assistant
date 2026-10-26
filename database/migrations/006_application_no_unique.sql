-- Additive migration: application numbers are unique. The seed has no duplicates; no data is changed.
-- Backstop for the allocator's retry in new_application_no().
-- If this fails with a unique violation, list the duplicates and resolve them before re-running:
--   SELECT application_no, count(*) FROM applications GROUP BY application_no HAVING count(*) > 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_app_application_no ON applications(application_no);
