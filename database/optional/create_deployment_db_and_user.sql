-- OPTIONAL: only for a shared or production server. The default local setup uses root with no password.
-- FA2 deployment database and least-privilege application user.
-- Run ONCE as a MySQL administrator:  mysql -u root -p < database/optional/create_deployment_db_and_user.sql
-- Replace CHANGE_ME_STRONG_PASSWORD before running, and put the same value in .env (DEPLOY_DB_PASSWORD).
-- This script never drops anything: it is safe to run against an existing deployment database.

CREATE DATABASE IF NOT EXISTS student_promotion_deployment
  CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;

CREATE USER IF NOT EXISTS 'fa2_app'@'localhost' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD';

-- The application user can only reach the deployment database (never the training database).
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES
  ON student_promotion_deployment.* TO 'fa2_app'@'localhost';

-- Django's test runner creates and drops a throw-away test database with this exact name.
GRANT ALL PRIVILEGES ON test_student_promotion_deployment.* TO 'fa2_app'@'localhost';

FLUSH PRIVILEGES;
