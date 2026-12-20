# Technical report: Student Automatic Promotion (FA2)

## 1. Introduction and background

A college collects academic results from several systems. Lecturers enter continuous assessment (CAT) and
summative assessment (SA) marks, the Head of Department (HoD) checks them, and the Registrar decides at the end
of each academic year whether a student is promoted to the next level, repeats the year, or needs a review.
Today this work is slow and error-prone: the records come in different formats, some values are missing or
impossible, and a promotion decision can be hard to trace back to the person who made it.

The Academic Registrar asked our team to build a decision-support system. It prepares reliable training data
from the college's historical records, compares machine-learning models, and deploys the best one inside a
secure web platform used by five kinds of users: Administrator, Registrar, Head of Department, Lecturer and
Student. The model gives a recommendation; people verify, confirm and approve every official outcome.

## 2. Problem statement

The historical training data supplied by the lecturer (`student_promotion_lo2_lab`) contains missing values,
duplicate student-years, wrong data types, inconsistent spellings, impossible scores and contradictory
promotion labels. A model trained on it without care would learn from errors, could leak the answer into its
inputs, and would give recommendations nobody can explain or trust.

At the same time, the live process has no single place where marks move from lecturer to HoD to Registrar to
Administrator with clear responsibility at each step. Without that, a prediction could be made on unverified
marks, an official record could be silently completed by a guess, or a student could see another student's
results.

## 3. Aim and objectives

**Aim.** To build an end-to-end, trustworthy student-promotion decision-support system: from cleaning the
supplied MySQL training data and selecting a well-evaluated model, to a secure five-role web application in
which the model only advises and accountable people make every final decision.

**Specific objectives**

1. Import the supplied SQL training dataset into MySQL unchanged and keep the raw tables untouched.
2. Profile data quality, build an issue register, clean what can be repaired with evidence and quarantine the rest.
3. Transform and engineer features with no missing values, no leakage and transparent imputation flags.
4. Train, tune and compare at least four classifiers against baselines with student-grouped cross-validation.
5. Evaluate the selected model once on an untouched hold-out set and discuss its errors and limits.
6. Predict new unlabelled students, refusing any record with missing or invalid inputs (NOT_SCORED).
7. Save the whole pipeline with metadata and checks, and prove reload-and-predict consistency.
8. Build a separate deployment database and a web application with working dashboards for all five roles.
9. Enforce the governance flow, role-based access, privacy and auditing on the server, and prove it with tests.

## 4. Scope: what the assignment asked us to do

| Area of the brief | What was required | Where it is done |
|---|---|---|
| Starting point | Import the supplied SQL file, keep raw tables, two separate MySQL databases | MySQL; notebook sections 3–5 |
| Preprocessing and cleaning | Profile, issue register, repair with evidence, quarantine, before/after counts | Notebook sections 7–11; `training/outputs/` |
| Transformation and features | Types, encoding, scaling, imputation in folds, engineered features, zero NaN/Inf | Notebook sections 12 and 20 |
| Modelling | Four or more classifiers, baseline, grouped CV, tuning, over/underfitting checks | Notebook sections 13–18 |
| Evaluation | One hold-out run, confusion matrix, per-class metrics, limitations | Notebook sections 19–20 |
| New predictions | Five or more new students, every input and feature shown, NOT_SCORED with reason | Notebook sections 21–22 |
| Model export | joblib pipeline, metadata, reload consistency, untrusted files refused | Notebook sections 23–24; `model/` |
| Web deployment | Deployment database, five dashboards, the full marks-to-publication flow | Django app in `backend/` |
| Security and governance | Server-side roles, 403s, CSRF, hashed passwords, audit log, stale predictions | Web app; 74 automated tests |
| Submission package | Notebook, code, schema, ERD, model, README, evidence, technical report | Project folder (Appendix A) |

## 5. Summary of results

The project turns the lecturer's dirty MySQL training data into a clean, documented dataset, compares five
classifiers and two baselines, and deploys the chosen pipeline in a five-role web application that runs on
its own MySQL database. The model only advises. Marks are verified by the lecturer and the Head of
Department, the Registrar confirms each recommendation, and only the Administrator can approve and publish
an official outcome. Every result in this report comes from the executed notebook
(`training/FA2_student_promotion_ml.ipynb`) or from the running application; nothing was typed by hand.

| Item | Result |
|---|---|
| Raw student-year rows / clean / quarantined | 364 / 352 / 9 (3 exact duplicates removed) |
| Raw module rows / clean / quarantined | 1,083 / 1,022 / 61 |
| Models compared | 5 tuned classifiers + 2 baselines, grouped 5-fold CV |
| Selected model | Random Forest (max_depth 3, min_samples_leaf 1) |
| Hold-out (71 rows, run once) | accuracy 0.972, balanced accuracy 0.867, macro-F1 0.911 |
| Automated application tests | 74, all passing (`docs/evidence/test_run.txt`) |
| Notebook self-check | 22 requirement checks, all passing (section 25 of the notebook) |

## 6. Architecture

![Deployment database entity-relationship diagram](erd.png)

- **Training database** `student_promotion_lo2_lab`: the lecturer's SQL file imported as is. The notebook
  reads the five raw tables and writes only new derived tables (clean data, quarantine, cleaning log, issue
  register, analysis feature matrix, model comparison, new-sample predictions). It holds no users, passwords
  or live marks.
- **Deployment database** `student_promotion_deployment`: created by Django migrations (schema also in
  `database/deployment_schema.sql`, diagram in `docs/erd.png`). It holds users, students, modules,
  registrations, mark sheets, results, year records, predictions, decisions and the audit log. It never
  contains training rows.
- **Model folder** `model/`: the fitted pipeline (`promotion_pipeline.joblib`), its metadata and the training
  report. The web app reads only this folder and never trains.
- **Web application**: Django 4.2, server-rendered pages, role checks in every view, CSRF, hashed
  passwords, settings and secrets from `.env` (not in Git; `.env.example` is the template).

System flow: Lecturer enters and submits marks → HoD verifies and forwards to Registrar and Administrator →
Registrar or Administrator runs the saved model → Registrar confirms → Administrator approves and publishes
→ Student sees marks and the published status.

## 7. Data-quality decisions

The raw tables are never changed: the notebook takes `CHECKSUM TABLE` of all five raw tables at the start
and compares it at the end (section 24 shows both values are equal). Each repair is one row in
`cleaning_log`; each record that could not be repaired with evidence is one row in `quarantine_records` with
its reason codes. The same tables are written as files in `training/outputs/`, together with
`quarantine_report.md`.

![Raw label values before cleaning](evidence/notebook/01_raw_label_values.png)

![Missing-like values in the raw table](evidence/notebook/02_raw_missing_values.png)

**Repaired when the meaning is certain**
- C2: IDs trimmed and upper-cased; leading zeros removed only where the repaired ID is otherwise unused and has module rows.
- C4: academic years standardised to `YYYY/YYYY`; a reversed year repaired only where the decision date falls inside the corrected year.
- C5: programmes and levels mapped through an explicit dictionary (`Info Tech` → Information Technology, `L6`/`six` → 6).
- C6: formatted numbers parsed (`92%`, `88,5`, `1e2`).
- C8: annual averages that disagree with both valid semester averages by more than one point recomputed as their mean (15 rows).
- C9: exact duplicate student-year rows removed (3).
- C11: label spelling and case normalised (`promoted`, `Promote`).

**Set to missing and flagged (C7)**: text such as `seventy` or `12O` and values outside the valid range
(average 105, attendance 145%, negative counts). These values are never repaired in the data; inside the
model pipeline they are imputed on training folds only, and the export marks each such record with an
`imputed_flag_` column (25 records).

**Quarantined, with a reason (never repaired, never given a label)**

| Table | Reason | Records |
|---|---|---|
| student_year_raw | missing or malformed student ID | 3 |
| student_year_raw | label missing or not an allowed outcome | 2 |
| student_year_raw | conflicting duplicate for one student-year | 1 |
| student_year_raw | registered ≠ passed + failed, impossible count, credits above registered | 3 |
| module_result_raw | final ≠ CAT + exam | 15 |
| module_result_raw | CAT or exam missing or outside 0–40 / 0–60 | 11 |
| module_result_raw | invalid credits, attempt, code, ID, duplicate attempt or PASS/FAIL conflict | 11 |
| module_result_raw | student not in the clean yearly table | 24 |

![Quality issues before and after cleaning](evidence/notebook/03_quality_before_after.png)

## 8. Transformation and feature engineering

- Fourteen inputs: programme, level, semester 1 and 2 averages, annual average, registered, passed and failed
  modules, registered and earned credits, attendance, core modules failed, reassessment modules, previous repeats.
- Seven engineered features, computed inside the pipeline by `AcademicFeatureEngineer`, so training and the
  web app use the same code: pass rate, fail rate, credit-completion rate, credit shortfall, semester change
  (trend), reassessment rate and has-core-failure. Each one measures progress the regulations care about.
- Pipeline: features → median imputer with missing-indicator columns (fitted inside each training fold) →
  scaling for linear and SVM models → one-hot encoding of programme.
- Excluded on purpose: student ID and name, age, gender, fees balance, admission date, decision date, source
  system, ingestion batch, notes and the label. Gender is kept aside only to check fairness.
- The analysis-ready matrix (352 × 30) has zero NaN and zero Inf cells. The notebook asserts this, and
  repeats it after reloading the saved model; the web app checks it again before every prediction.

![Label distribution in the clean data](evidence/notebook/04_clean_label_distribution.png)

## 9. Model development and selection

- Split: `StratifiedGroupKFold(5)` grouped by student, one fold held out: 281 training rows, 71 test rows,
  no student in both. A temporal split was checked first: 2024/2025 has only 15 rows and one REPEAT, so
  training on the earlier year is not feasible. Results per year are reported instead.
- Tuning: `GridSearchCV` on grouped 5-fold CV inside the training rows, scored by macro-F1, 58 settings in all.

| Model | CV accuracy | CV recall (macro) | CV F1 (macro) | Train F1 (macro) |
|---|---|---|---|---|
| Baseline: most frequent | 0.840 | 0.333 | 0.304 | 0.304 |
| Baseline: stratified random | 0.729 | 0.326 | 0.312 | 0.330 |
| Logistic Regression | 0.939 | 0.835 | 0.826 | 0.908 |
| **Random Forest (selected)** | **0.982** | **0.930** | **0.946** | 0.963 |
| Extra Trees | 0.982 | 0.930 | 0.946 | 0.953 |
| HistGradientBoosting | 0.943 | 0.794 | 0.794 | 0.987 |
| SVM (RBF) | 0.971 | 0.898 | 0.920 | 0.981 |

Accuracy alone misleads here: always answering PROMOTED scores 0.840 accuracy but only 0.304 macro-F1. The
rule was the highest CV macro-F1, and the simpler model wins a tie within one standard deviation. Random
Forest tied with Extra Trees and was kept. HistGradientBoosting has the largest train-to-CV gap
(overfitting); the depth-3 forest has a small gap, and the validation and learning curves show it is neither
over- nor underfitting.

![Model comparison](evidence/notebook/06_model_comparison.png)

![Validation curve: tree depth](evidence/notebook/07_validation_curve_depth.png)

![Learning curve](evidence/notebook/08_learning_curve.png)

## 10. Evaluation

Hold-out, evaluated once: accuracy 0.972, balanced accuracy 0.867, macro-F1 0.911.

| Actual \ Predicted | PROMOTED | REPEAT | REVIEW | Support |
|---|---|---|---|---|
| PROMOTED | 59 | 0 | 0 | 59 |
| REPEAT | 2 | 3 | 0 | 5 |
| REVIEW | 0 | 0 | 7 | 7 |

| Outcome | Precision | Recall | F1 |
|---|---|---|---|
| PROMOTED | 0.967 | 1.000 | 0.983 |
| REPEAT | 1.000 | 0.600 | 0.750 |
| REVIEW | 1.000 | 1.000 | 1.000 |

The costly error is the minority class: two of five students who repeated were recommended for promotion.
That is why every recommendation needs the Registrar's check and the Administrator's approval. The notebook
also shows the misclassified rows, accuracy by gender, programme and academic year, and permutation
importance. Shuffling any single input barely changes the score (earned credits changes it most), because credits, module counts and averages carry overlapping information, so the forest does not depend on one column.

![Hold-out confusion matrix](evidence/notebook/09_holdout_confusion_matrix.png)

**New students.** Eight unlabelled records were checked (four from the lecturer's sample table, four
illustrative). Five were scored, showing every input, every engineered feature, the score of each class and
the review action. Three were refused as NOT_SCORED with a reason: missing semester 2 and annual average,
a programme the model was not trained on, and attendance above 100. Nothing was imputed for them.

## 11. Saving the model and model operations

- `joblib` saves the whole fitted pipeline. `model_metadata.json` holds the version (1.0.0), algorithm,
  parameters, labels, feature schema, excluded inputs, training ranges, test metrics, evaluation date,
  library versions and the file's SHA-256.
- The loader refuses a missing file, a wrong checksum (tampered file), an incompatible major version, a
  different feature schema or different labels; `joblib.load` runs only after those checks pass. The
  notebook proves the reload gives identical labels and scores and that the three bad files are refused.
- At start-up the web server validates the model and logs "model 1.0.0 (Random Forest) verified and ready",
  or the exact problem. Model health (`/predictions/model/`) and `python manage.py check_model` show the same.
- A drift warning appears when an input is outside the 1st–99th percentile seen in training.
- Retraining: re-run the notebook, which writes a new version to `model/`, then restart the app. The app
  never trains on live data.

## 12. Regulatory safeguards

- The labels are synthetic historical decisions; the app calls the output a recommendation and shows that
  scores are not calibrated probabilities.
- Prediction runs only when the student is registered for the 10 modules of the year and every compulsory
  one, all marks are HoD-forwarded, and the Registrar has saved the year record. Otherwise NOT_SCORED with
  the reason; batch runs list each skipped student and why.
- Each run stores the input snapshot and its hash, the model version, the time and who ran it. A change to
  marks, registrations or the year record, or a returned mark sheet, marks open predictions STALE.
- The Registrar confirms or returns with written evidence. The Administrator can approve only a confirmed,
  non-stale prediction, with a justification, and approval publishes. No role can skip a step.
- Students see nothing before publication, then only their own marks and outcome.

## 13. Security

Hashed passwords (Django PBKDF2), first sign-in forces a new password, login/logout with session expiry,
CSRF on every form, role checks in the backend (`role_required` and ownership checks, not only hidden
buttons), departmental and module ownership checks, database constraints (CAT 0–40, SA 0–60, credits > 0,
unique student number, one registration per student and module), transactions for every change, and an
audit log of every sign-in and state change with user, role, time and IP. Secrets live in `.env`, which is
excluded from Git and from the submission.

## 14. Evidence: each role doing its tasks

The pictures below come from one student (24RP00032, IT Level 5) taken through the whole workflow with ten
ITL modules, using only the app's pages (`docs/walkthrough/walk.js`). The prediction was PROMOTED at 92%.

### 14.1 Administrator

Creates staff accounts without typing a username or a password: the username is made from the last name (Niyonsaba becomes niyonsaba) and the new person sets their own password at first sign-in. Student is not in the Administrator's role list, because the Registrar creates students with their record. Any account can be deactivated from the users list: it can no longer sign in, but its records and audit history stay.

![Administrator creates a lecturer](walkthrough/02_admin_create_lecturer.jpg)

![Users list with the Deactivate button](walkthrough/03_admin_users_list.jpg)

Approves only Registrar-confirmed outcomes, with a justification; approval publishes.

![Administrator approves and publishes](walkthrough/28_admin_approve_confirm.jpg)

Views the audit log of every action and the model health page.

![Audit log](walkthrough/34_admin_audit_log.jpg)

![Model health](walkthrough/32_admin_model_health.jpg)

### 14.2 Head of Department

Creates modules for their own department only (the department is shown read-only on the form, and only its programmes and active lecturers are listed), assigns a lecturer, then reviews submitted mark sheets.

![HoD creates a module](walkthrough/05_hod_create_module.jpg)

![HoD forwards verified marks](walkthrough/20_hod_forward_confirm.jpg)

### 14.3 Lecturer

Sees only assigned modules and registered students, enters CAT (0–40) and SA (0–60), saves a draft and
submits. Submitted marks are read-only.

![Lecturer enters marks](walkthrough/15_lecturer_enter_marks.jpg)

![Marks submitted](walkthrough/17_lecturer_marks_submitted.jpg)

### 14.4 Registrar

Creates the student record (the username is made from the last name), sees in the Students list who has registered for every compulsory module, sees forwarded marks, enters the year record, runs the prediction and confirms
it with evidence.

![Registrar creates the student](walkthrough/07_registrar_create_student.jpg)

![Forwarded marks with CAT, SA and final](walkthrough/21_registrar_forwarded_marks.jpg)

![Prediction with confidence](walkthrough/24_prediction_result.jpg)

![Registrar confirms with evidence](walkthrough/25_registrar_confirm.jpg)

### 14.5 Student

Registers once for each eligible module; sees a holding message until publication, then only their own
marks and the official outcome.

![Student registers for modules](walkthrough/12_student_registered.jpg)

![Results hidden before publication](walkthrough/13_student_results_waiting.jpg)

![Published result](walkthrough/30_student_published_result.jpg)

## 15. Evidence: invalid input, governance and blocked access

![CAT 45 refused by the server](screenshots/35_lecturer_invalid_cat_refused.png)

![HoD returns marks with a mandatory reason](screenshots/36_hod_return_with_reason.png)

![Lecturer sees the returned marks and the reason](screenshots/37_lecturer_sees_returned_marks.png)

![Administrator approval before Registrar confirmation is refused by the server](screenshots/38_admin_approval_before_confirm_refused.png)

![Prediction marked stale after the year record changed](screenshots/39_prediction_stale_after_change.png)

![HoD opening predictions gets 403](screenshots/42_hod_403_predictions.png)

![Audit log showing each transition and who made it](screenshots/43_audit_log_transitions.png)

Also in `docs/screenshots/`: student opening a Registrar page (40) and lecturer opening module creation (41),
both 403; NOT_SCORED reasons (10); batch report with skipped students (11).

## 16. Acceptance tests and where they are proven

| Brief test | Proof |
|---|---|
| Two separate MySQL schemas; training data never the user table | Notebook checks 1–3 of section 25; test `test_operational_database_is_separate_mysql_schema` |
| Raw tables untouched; before/after counts; quarantine; no leakage | Notebook sections 4, 10, 11, 24; `training/outputs/quarantine_report.md` |
| Four+ models, tuning, CV, held-out report | Notebook sections 14–20; model health page |
| Saved model reproduces predictions; finite inputs in the web app | Notebook section 23; tests `test_web_loaded_model_gives_finite_inputs_and_same_scores`, `test_non_finite_model_inputs_are_not_scored` |
| Missing model, wrong version, tampered file | Notebook section 23; tests `test_missing_model_*`, `test_incompatible_model_version_is_refused`, `test_tampered_model_is_never_loaded`, `test_model_is_validated_when_the_server_starts` |
| Each role sees its pages; others get 403 | `test_each_role_sees_only_its_pages_and_others_get_403`; screenshots 40–42 |
| Lecturer workflow and score constraints | `test_marks_constraints_draft_submit_return_forward`; screenshot 35 |
| Only HoD creates modules; HoD only own department | `test_lecturer_cannot_create_modules`, `test_hod_cannot_edit_another_departments_module`, `test_hod_cannot_forward_another_departments_marks` |
| HoD cannot forward DRAFT marks | `test_hod_cannot_forward_draft_marks` |
| Registration once, eligible modules only, all compulsory modules | `test_student_registers_once_and_only_for_eligible_modules`, `test_eleventh_compulsory_module_is_refused`, NOT_SCORED reasons test |
| Prediction refused while marks are DRAFT or SUBMITTED | `test_prediction_rejected_while_a_mark_is_draft`, `test_end_to_end_publish_and_student_privacy` |
| Forwarded-marks screens show CAT, exam and final | `test_forwarded_marks_screen_shows_cat_exam_and_final`; walkthrough 21 |
| Single and batch prediction with per-student reasons | `test_batch_predicts_only_eligible_students_and_lists_the_rest`; screenshot 11 |
| Admin approval refused before Registrar confirmation | `test_admin_cannot_approve_own_prediction_before_registrar_confirms`; screenshot 38 |
| Returned or changed marks make predictions stale | `test_returned_marks_reopen_and_invalidate_unapproved_prediction`, `test_changed_marks_make_prediction_stale_and_block_decisions`; screenshot 39 |
| Student privacy | `test_end_to_end_publish_and_student_privacy`, `test_student_sees_no_other_students_data`; walkthrough 13 and 30 |
| Hashed passwords, CSRF, audit | `test_passwords_are_hashed`, `test_csrf_is_enforced`, `test_login_and_workflow_actions_are_audited`; screenshot 43 |
| Migrations without destructive reset | `python manage.py migrate` only adds tables; the reset tool is off by default and never drops tables |

## 17. Model risk and limitations

- **Small, imbalanced, synthetic data**: 352 clean rows, 84% PROMOTED, only 24 REPEAT. Minority-class
  scores are uncertain (REPEAT recall 0.6 on five test rows).
- **Scores are not probabilities**: they show how strongly the model leans; the confidence level is a guide
  for the reviewer, not a guarantee.
- **Historical labels are not regulations**: the model learns patterns from past synthetic decisions. It
  cannot read regulations, appeals, mitigating circumstances or board decisions, so it can never replace them
  or the people accountable for them.
- **Inputs outside training**: new programmes or levels are refused; unusual values trigger a drift warning.
- **Year record entered by hand**: attendance, repeats and reassessments come from the Registrar with a source
  note, so they are audited.
- **Fairness**: gender, age and fees are not inputs; error rates by group are reported but the groups are small.

## 18. Ethics and privacy

Only synthetic data is used, and demonstration accounts are created for the demonstration. Students see only
their own records. Every decision has a named person, a reason and a time in the audit log, and a returned or
corrected record leads to a new prediction, which gives students a way to have mistakes corrected. Records
should be kept only as long as the institution's retention policy allows.

## 19. Conclusion and recommendations

We met the aim of the assignment. The supplied training data was imported unchanged, profiled and cleaned with
every repair logged, and the 70 records that could not be repaired with evidence were quarantined with a
reason. Five classifiers and two baselines were compared with student-grouped cross-validation, and a
depth-limited Random Forest was selected. On 71 unseen students it reached an accuracy of 0.972 and a macro-F1
of 0.911. The full pipeline was saved with metadata and checks, and it gives identical results when reloaded.

The model now runs inside a secure five-role web application on its own database. Marks move from the lecturer
to the HoD, and then to the Registrar and Administrator. A prediction is refused until every input is complete
and verified, it is confirmed by the Registrar with evidence, and it is published only after the
Administrator's approval. Sixty-six automated tests and the screenshots in this report prove each step and
each refusal.

**Recommendations**

1. Keep the model advisory. Its main weakness is the small REPEAT class: two of five REPEAT students in the
   test set were recommended for promotion.
2. Retrain when a new academic year of verified decisions is available, and use that year for a true
   temporal test.
3. Calibrate the scores before showing them as probabilities, and review error rates by group as the data grows.
4. Before production use, put the application behind HTTPS with a production web server and regular database backups.

## Appendix A. Submission package

| Deliverable | Location |
|---|---|
| Executed notebook (VS Code) and its source | `training/FA2_student_promotion_ml.ipynb`, `training/FA2_student_promotion_ml.py` |
| Clean tables, quarantine report and logs as files | `training/outputs/` |
| Saved pipeline, metadata and training report | `model/` |
| Web application source (Django, HTML, CSS, JavaScript) | `backend/` |
| Training dataset (unchanged) and deployment schema | `database/training_dataset.sql`, `database/deployment_schema.sql` |
| MySQL configuration template and ERD | `database/mysql_config_template.cnf`, `docs/erd.png` |
| Requirements and setup guide | `requirements.txt`, `README.md`, `docs/USER_GUIDE.pdf` |
| Test evidence | `docs/evidence/test_run.txt`, `docs/screenshots/`, `docs/walkthrough/`, `docs/evidence/notebook/` |
| Presentation | `docs/FA2_presentation.pptx` (opening slides), `docs/FA2_walkthrough_slides.pptx` (step-by-step screenshots) |
