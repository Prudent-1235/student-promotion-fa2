-- FA2 deployment database schema (student_promotion_deployment), exported from the Django migrations.
-- Structure only: no data, no passwords. Create it with 'python manage.py migrate' (safe, non-destructive);
-- this file is the reviewable SQL equivalent. Exported from MariaDB 10.11 on 2026-12-17, updated 2026-12-18 (batch skipped list); works on MariaDB 10.4+ (XAMPP) and MySQL 8+.

/*M!999999\- enable the sandbox mode */ 

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_department` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `code` varchar(10) NOT NULL,
  `name` varchar(120) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_enrollment` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `registered_at` datetime(6) NOT NULL,
  `module_id` bigint(20) NOT NULL,
  `student_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `enrollment_once_per_module` (`student_id`,`module_id`),
  KEY `academics_enrollment_module_id_2227341e_fk_academics_module_id` (`module_id`),
  CONSTRAINT `academics_enrollment_module_id_2227341e_fk_academics_module_id` FOREIGN KEY (`module_id`) REFERENCES `academics_module` (`id`),
  CONSTRAINT `academics_enrollment_student_id_b0ee2adf_fk_academics_student_id` FOREIGN KEY (`student_id`) REFERENCES `academics_student` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_marksheet` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `status` varchar(10) NOT NULL,
  `revision` int(10) unsigned NOT NULL CHECK (`revision` >= 0),
  `submitted_at` datetime(6) DEFAULT NULL,
  `reviewed_at` datetime(6) DEFAULT NULL,
  `return_reason` longtext NOT NULL,
  `forwarded_at` datetime(6) DEFAULT NULL,
  `reviewed_by_id` bigint(20) DEFAULT NULL,
  `submitted_by_id` bigint(20) DEFAULT NULL,
  `module_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `module_id` (`module_id`),
  KEY `academics_marksheet_status_49816b18` (`status`),
  KEY `academics_marksheet_reviewed_by_id_cdebee39_fk_accounts_user_id` (`reviewed_by_id`),
  KEY `academics_marksheet_submitted_by_id_fecfcd9f_fk_accounts_user_id` (`submitted_by_id`),
  CONSTRAINT `academics_marksheet_module_id_eca68c74_fk_academics_module_id` FOREIGN KEY (`module_id`) REFERENCES `academics_module` (`id`),
  CONSTRAINT `academics_marksheet_reviewed_by_id_cdebee39_fk_accounts_user_id` FOREIGN KEY (`reviewed_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `academics_marksheet_submitted_by_id_fecfcd9f_fk_accounts_user_id` FOREIGN KEY (`submitted_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `marksheet_status_valid` CHECK (`status` in ('DRAFT','SUBMITTED','RETURNED','FORWARDED')),
  CONSTRAINT `marksheet_return_needs_reason` CHECK (`status` <> 'RETURNED' or `return_reason` <> '')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_module` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `code` varchar(12) NOT NULL,
  `title` varchar(150) NOT NULL,
  `credits` smallint(5) unsigned NOT NULL CHECK (`credits` >= 0),
  `level` smallint(5) unsigned NOT NULL CHECK (`level` >= 0),
  `academic_year` varchar(9) NOT NULL,
  `semester` smallint(5) unsigned NOT NULL CHECK (`semester` >= 0),
  `is_compulsory` tinyint(1) NOT NULL,
  `is_core` tinyint(1) NOT NULL,
  `created_at` datetime(6) NOT NULL,
  `created_by_id` bigint(20) DEFAULT NULL,
  `department_id` bigint(20) NOT NULL,
  `lecturer_id` bigint(20) DEFAULT NULL,
  `programme_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `module_code_unique_per_year` (`code`,`academic_year`),
  KEY `academics_module_created_by_id_8dadad95_fk_accounts_user_id` (`created_by_id`),
  KEY `academics_module_department_id_5c3d5c3c_fk_academics` (`department_id`),
  KEY `academics_module_lecturer_id_efd68b80_fk_accounts_user_id` (`lecturer_id`),
  KEY `academics_module_programme_id_1b37ce60_fk_academics_programme_id` (`programme_id`),
  CONSTRAINT `academics_module_created_by_id_8dadad95_fk_accounts_user_id` FOREIGN KEY (`created_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `academics_module_department_id_5c3d5c3c_fk_academics` FOREIGN KEY (`department_id`) REFERENCES `academics_department` (`id`),
  CONSTRAINT `academics_module_lecturer_id_efd68b80_fk_accounts_user_id` FOREIGN KEY (`lecturer_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `academics_module_programme_id_1b37ce60_fk_academics_programme_id` FOREIGN KEY (`programme_id`) REFERENCES `academics_programme` (`id`),
  CONSTRAINT `module_credits_range` CHECK (`credits` >= 1 and `credits` <= 60),
  CONSTRAINT `module_level_valid` CHECK (`level` in (5,6,7)),
  CONSTRAINT `module_semester_valid` CHECK (`semester` in (1,2)),
  CONSTRAINT `module_year_format` CHECK (`academic_year` regexp cast('^[0-9]{4}/[0-9]{4}$' as char charset binary))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_moduleresult` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cat` decimal(4,1) DEFAULT NULL,
  `sa` decimal(4,1) DEFAULT NULL,
  `final` decimal(4,1) DEFAULT NULL,
  `updated_at` datetime(6) NOT NULL,
  `enrollment_id` bigint(20) NOT NULL,
  `updated_by_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `enrollment_id` (`enrollment_id`),
  KEY `academics_moduleresu_updated_by_id_06b98229_fk_accounts_` (`updated_by_id`),
  CONSTRAINT `academics_moduleresu_enrollment_id_70f249eb_fk_academics` FOREIGN KEY (`enrollment_id`) REFERENCES `academics_enrollment` (`id`),
  CONSTRAINT `academics_moduleresu_updated_by_id_06b98229_fk_accounts_` FOREIGN KEY (`updated_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `result_cat_range` CHECK (`cat` is null or `cat` >= 0 and `cat` <= 40),
  CONSTRAINT `result_sa_range` CHECK (`sa` is null or `sa` >= 0 and `sa` <= 60),
  CONSTRAINT `result_final_is_cat_plus_sa` CHECK ((`cat` is null or `sa` is null) and `final` is null or `cat` is not null and `final` = `cat` + `sa` and `sa` is not null)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_programme` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `code` varchar(10) NOT NULL,
  `name` varchar(120) NOT NULL,
  `department_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `code` (`code`),
  UNIQUE KEY `name` (`name`),
  KEY `academics_programme_department_id_a475ba73_fk_academics` (`department_id`),
  CONSTRAINT `academics_programme_department_id_a475ba73_fk_academics` FOREIGN KEY (`department_id`) REFERENCES `academics_department` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_student` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `reg_number` varchar(20) NOT NULL,
  `level` smallint(5) unsigned NOT NULL CHECK (`level` >= 0),
  `academic_year` varchar(9) NOT NULL,
  `is_synthetic` tinyint(1) NOT NULL,
  `created_at` datetime(6) NOT NULL,
  `created_by_id` bigint(20) DEFAULT NULL,
  `programme_id` bigint(20) NOT NULL,
  `user_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `reg_number` (`reg_number`),
  UNIQUE KEY `user_id` (`user_id`),
  KEY `academics_student_created_by_id_a94f8dca_fk_accounts_user_id` (`created_by_id`),
  KEY `academics_student_programme_id_5bc3a053_fk_academics` (`programme_id`),
  CONSTRAINT `academics_student_created_by_id_a94f8dca_fk_accounts_user_id` FOREIGN KEY (`created_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `academics_student_programme_id_5bc3a053_fk_academics` FOREIGN KEY (`programme_id`) REFERENCES `academics_programme` (`id`),
  CONSTRAINT `academics_student_user_id_6dc29732_fk_accounts_user_id` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `student_level_valid` CHECK (`level` in (5,6,7)),
  CONSTRAINT `student_year_format` CHECK (`academic_year` regexp cast('^[0-9]{4}/[0-9]{4}$' as char charset binary))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `academics_yearrecord` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `academic_year` varchar(9) NOT NULL,
  `attendance` decimal(4,1) DEFAULT NULL,
  `previous_repeats` smallint(5) unsigned DEFAULT NULL CHECK (`previous_repeats` >= 0),
  `reassessment_modules` smallint(5) unsigned DEFAULT NULL CHECK (`reassessment_modules` >= 0),
  `evidence_note` varchar(255) NOT NULL,
  `updated_at` datetime(6) NOT NULL,
  `student_id` bigint(20) NOT NULL,
  `updated_by_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `year_record_once_per_year` (`student_id`,`academic_year`),
  KEY `academics_yearrecord_updated_by_id_4ebcde18_fk_accounts_user_id` (`updated_by_id`),
  CONSTRAINT `academics_yearrecord_student_id_76ecfd74_fk_academics_student_id` FOREIGN KEY (`student_id`) REFERENCES `academics_student` (`id`),
  CONSTRAINT `academics_yearrecord_updated_by_id_4ebcde18_fk_accounts_user_id` FOREIGN KEY (`updated_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `year_attendance_range` CHECK (`attendance` is null or `attendance` >= 0 and `attendance` <= 100),
  CONSTRAINT `year_repeats_range` CHECK (`previous_repeats` is null or `previous_repeats` <= 10),
  CONSTRAINT `year_reassessment_range` CHECK (`reassessment_modules` is null or `reassessment_modules` <= 20)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_auditlog` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `actor_role` varchar(12) NOT NULL,
  `action` varchar(60) NOT NULL,
  `object_type` varchar(60) NOT NULL,
  `object_id` varchar(60) NOT NULL,
  `summary` varchar(255) NOT NULL,
  `details` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`details`)),
  `ip_address` char(39) DEFAULT NULL,
  `actor_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `accounts_auditlog_actor_id_f3348b18_fk_accounts_user_id` (`actor_id`),
  KEY `accounts_auditlog_created_at_1cf54f27` (`created_at`),
  KEY `accounts_auditlog_action_fb5b830a` (`action`),
  CONSTRAINT `accounts_auditlog_actor_id_f3348b18_fk_accounts_user_id` FOREIGN KEY (`actor_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_user` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `password` varchar(128) NOT NULL,
  `last_login` datetime(6) DEFAULT NULL,
  `is_superuser` tinyint(1) NOT NULL,
  `username` varchar(150) NOT NULL,
  `first_name` varchar(150) NOT NULL,
  `last_name` varchar(150) NOT NULL,
  `email` varchar(254) NOT NULL,
  `is_staff` tinyint(1) NOT NULL,
  `is_active` tinyint(1) NOT NULL,
  `date_joined` datetime(6) NOT NULL,
  `role` varchar(12) NOT NULL,
  `must_change_password` tinyint(1) NOT NULL,
  `department_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`),
  KEY `accounts_user_department_id_8dc06840_fk_academics_department_id` (`department_id`),
  KEY `accounts_user_role_57e97df0` (`role`),
  CONSTRAINT `accounts_user_department_id_8dc06840_fk_academics_department_id` FOREIGN KEY (`department_id`) REFERENCES `academics_department` (`id`),
  CONSTRAINT `user_role_valid` CHECK (`role` in ('ADMIN','REGISTRAR','HOD','LECTURER','STUDENT'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_user_groups` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `group_id` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `accounts_user_groups_user_id_group_id_59c0b32f_uniq` (`user_id`,`group_id`),
  KEY `accounts_user_groups_group_id_bd11a704_fk_auth_group_id` (`group_id`),
  CONSTRAINT `accounts_user_groups_group_id_bd11a704_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`),
  CONSTRAINT `accounts_user_groups_user_id_52b62117_fk_accounts_user_id` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `accounts_user_user_permissions` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `permission_id` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `accounts_user_user_permi_user_id_permission_id_2ab516c2_uniq` (`user_id`,`permission_id`),
  KEY `accounts_user_user_p_permission_id_113bb443_fk_auth_perm` (`permission_id`),
  CONSTRAINT `accounts_user_user_p_permission_id_113bb443_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`),
  CONSTRAINT `accounts_user_user_p_user_id_e4f0a161_fk_accounts_` FOREIGN KEY (`user_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `auth_group` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `name` varchar(150) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `auth_group_permissions` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `group_id` int(11) NOT NULL,
  `permission_id` int(11) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `auth_group_permissions_group_id_permission_id_0cd325b0_uniq` (`group_id`,`permission_id`),
  KEY `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` (`permission_id`),
  CONSTRAINT `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`),
  CONSTRAINT `auth_group_permissions_group_id_b120cbf9_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `auth_permission` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `content_type_id` int(11) NOT NULL,
  `codename` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `auth_permission_content_type_id_codename_01ab375a_uniq` (`content_type_id`,`codename`),
  CONSTRAINT `auth_permission_content_type_id_2f476e4b_fk_django_co` FOREIGN KEY (`content_type_id`) REFERENCES `django_content_type` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_content_type` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `app_label` varchar(100) NOT NULL,
  `model` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `django_content_type_app_label_model_76bd3d3b_uniq` (`app_label`,`model`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_migrations` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `app` varchar(255) NOT NULL,
  `name` varchar(255) NOT NULL,
  `applied` datetime(6) NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `django_session` (
  `session_key` varchar(40) NOT NULL,
  `session_data` longtext NOT NULL,
  `expire_date` datetime(6) NOT NULL,
  PRIMARY KEY (`session_key`),
  KEY `django_session_expire_date_a5c62663` (`expire_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `predictions_prediction` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `academic_year` varchar(9) NOT NULL,
  `version` int(10) unsigned NOT NULL CHECK (`version` >= 0),
  `status` varchar(10) NOT NULL,
  `reason` longtext NOT NULL,
  `input_snapshot` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`input_snapshot`)),
  `input_hash` varchar(64) NOT NULL,
  `model_version` varchar(20) NOT NULL,
  `model_sha256` varchar(64) NOT NULL,
  `predicted_label` varchar(10) NOT NULL,
  `scores` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`scores`)),
  `top_score` double DEFAULT NULL,
  `review_action` varchar(255) NOT NULL,
  `drift_warnings` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`drift_warnings`)),
  `final_outcome` varchar(10) NOT NULL,
  `created_at` datetime(6) NOT NULL,
  `confirmed_at` datetime(6) DEFAULT NULL,
  `published_at` datetime(6) DEFAULT NULL,
  `confirmed_by_id` bigint(20) DEFAULT NULL,
  `published_by_id` bigint(20) DEFAULT NULL,
  `requested_by_id` bigint(20) DEFAULT NULL,
  `student_id` bigint(20) NOT NULL,
  `batch_id` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `prediction_version_unique` (`student_id`,`academic_year`,`version`),
  KEY `predictions_student_dc3458_idx` (`student_id`,`academic_year`,`version` DESC),
  KEY `predictions_predicti_confirmed_by_id_e769f32f_fk_accounts_` (`confirmed_by_id`),
  KEY `predictions_predicti_published_by_id_e5c74de2_fk_accounts_` (`published_by_id`),
  KEY `predictions_predicti_requested_by_id_6ac8f535_fk_accounts_` (`requested_by_id`),
  KEY `predictions_predicti_batch_id_41d66d06_fk_predictio` (`batch_id`),
  KEY `predictions_prediction_status_eea7417d` (`status`),
  CONSTRAINT `predictions_predicti_batch_id_41d66d06_fk_predictio` FOREIGN KEY (`batch_id`) REFERENCES `predictions_predictionbatch` (`id`),
  CONSTRAINT `predictions_predicti_confirmed_by_id_e769f32f_fk_accounts_` FOREIGN KEY (`confirmed_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `predictions_predicti_published_by_id_e5c74de2_fk_accounts_` FOREIGN KEY (`published_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `predictions_predicti_requested_by_id_6ac8f535_fk_accounts_` FOREIGN KEY (`requested_by_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `predictions_predicti_student_id_71c823d1_fk_academics` FOREIGN KEY (`student_id`) REFERENCES `academics_student` (`id`),
  CONSTRAINT `prediction_status_valid` CHECK (`status` in ('NOT_SCORED','PENDING','CONFIRMED','RETURNED','APPROVED','STALE')),
  CONSTRAINT `not_scored_needs_reason` CHECK (`status` <> 'NOT_SCORED' or `reason` <> ''),
  CONSTRAINT `scored_needs_label` CHECK (`status` = 'NOT_SCORED' or `status` = 'STALE' or `status` = 'RETURNED' or `predicted_label` <> ''),
  CONSTRAINT `approved_needs_registrar_confirmation` CHECK (`status` <> 'APPROVED' or `final_outcome` <> '' and `confirmed_at` is not null)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `predictions_predictionbatch` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `created_at` datetime(6) NOT NULL,
  `scope` varchar(200) NOT NULL,
  `total` int(10) unsigned NOT NULL CHECK (`total` >= 0),
  `scored` int(10) unsigned NOT NULL CHECK (`scored` >= 0),
  `not_scored` int(10) unsigned NOT NULL CHECK (`not_scored` >= 0),
  `created_by_id` bigint(20) DEFAULT NULL,
  `skipped` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`skipped`)),
  PRIMARY KEY (`id`),
  KEY `predictions_predicti_created_by_id_000b177d_fk_accounts_` (`created_by_id`),
  CONSTRAINT `predictions_predicti_created_by_id_000b177d_fk_accounts_` FOREIGN KEY (`created_by_id`) REFERENCES `accounts_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `predictions_predictiondecision` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `action` varchar(10) NOT NULL,
  `note` longtext NOT NULL,
  `final_outcome` varchar(10) NOT NULL,
  `created_at` datetime(6) NOT NULL,
  `actor_id` bigint(20) DEFAULT NULL,
  `prediction_id` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `predictions_predicti_actor_id_6a62fd78_fk_accounts_` (`actor_id`),
  KEY `predictions_predicti_prediction_id_d42e6fbe_fk_predictio` (`prediction_id`),
  CONSTRAINT `predictions_predicti_actor_id_6a62fd78_fk_accounts_` FOREIGN KEY (`actor_id`) REFERENCES `accounts_user` (`id`),
  CONSTRAINT `predictions_predicti_prediction_id_d42e6fbe_fk_predictio` FOREIGN KEY (`prediction_id`) REFERENCES `predictions_prediction` (`id`),
  CONSTRAINT `decision_needs_note` CHECK (`note` <> '')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

