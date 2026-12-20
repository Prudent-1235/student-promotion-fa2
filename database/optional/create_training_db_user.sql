-- OPTIONAL: only for a shared or production server. The default local setup uses root with no password.
-- Optional: a separate MySQL user for the notebook, so it never uses root.
-- Run as an administrator AFTER importing training_dataset.sql. Replace the password first.
-- The notebook only reads the raw tables and writes clearly named derived tables
-- (student_year_clean, module_result_clean, quarantine_records, cleaning_log,
--  quality_issue_register, analysis_feature_matrix, new_sample_predictions,
--  model_comparison_results). Raw tables are never modified.
CREATE USER IF NOT EXISTS 'fa2_train'@'localhost' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, INDEX ON student_promotion_lo2_lab.* TO 'fa2_train'@'localhost';
FLUSH PRIVILEGES;
