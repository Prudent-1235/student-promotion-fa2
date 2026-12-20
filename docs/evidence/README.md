# Evidence

- `test_run.txt`: full output of `python manage.py test -v 2` (74 tests, all passing) on Python 3.11, Django 4.2.7 and MariaDB 10.11.
- `../screenshots/`: screenshots of the running application taken during development with synthetic
  test records (an SE Level 6 batch prediction, five Registrar confirmations and three Administrator
  approvals). The submitted package seeds staff only; retake these with your own records if you prefer.

| File | Shows |
|---|---|
| 01_login | Sign-in page |
| 02_admin_dashboard | Administrator dashboard with real-data charts and recent audit activity |
| 03_admin_users | User and role management |
| 04_admin_audit_log | Searchable audit log |
| 05_model_health_charts | Verified model; table comparing accuracy, recall and F1-score (macro) with why Random Forest was selected; confusion matrix table with totals and how to read it; results per outcome |
| 06_admin_approval_queue | Administrator queue (Registrar-confirmed only) |
| 07_admin_approve_prediction | Approve or return with justification |
| 08_registrar_dashboard | Registrar dashboard |
| 09_registrar_confirm_prediction | Prediction detail with the confidence level (score, High/Medium/Low, bar per outcome), input snapshot, confirm or return |
| 10_registrar_not_scored_reasons | NOT_SCORED with a specific reason (missing attendance) |
| 11_batch_report | Batch report: predicted students with inline confirm, and students skipped because conditions were not met, with reasons |
| 12_hod_dashboard | HoD dashboard |
| 13_hod_modules | Departmental modules |
| 14_hod_create_module | Create module and assign a department lecturer |
| 15_lecturer_modules | Lecturer sees only assigned modules |
| 16_lecturer_marks_read_only | Forwarded marks are read-only |
| 17_student_registration | Student module registration |
| 18_student_results_hidden | Holding message before publication |
| 19_student_published_result | Published outcome and own marks only |
| 20_unauthorized_403 | Lecturer opening the user admin page gets 403 |
| 21_registrar_predictions_confirmed | Predictions page with status tabs, filters and table in separate rows |
| 22_hod_delete_module | HoD module delete page listing everything the delete would remove (only with SHOW_DEMO_TOOLS=true) |
| 23_registrar_students | Registrar student records with latest prediction |
| 24_admin_module_rosters | Administrator module rosters (delete buttons shown because SHOW_DEMO_TOOLS was true) |
| 25_admin_reset_test_data | Administrator Reset test data page (only with SHOW_DEMO_TOOLS=true) |
| 26_first_sign_in_password | First sign-in pop-up for a new account: blocks the app until the person sets their own password |
| 27_model_rules | Model rules sheet (Administrator only): conditions before scoring, allowed values and training ranges, confidence levels, drift ranges, features used and never used |
| 35_lecturer_invalid_cat_refused | Lecturer types CAT 45: the server refuses it and nothing is saved |
| 36_hod_return_with_reason | HoD returns a mark sheet; a reason is required |
| 37_lecturer_sees_returned_marks | The lecturer sees the returned sheet and the HoD's reason, marks editable again |
| 38_admin_approval_before_confirm_refused | A direct request to approve an unconfirmed prediction is refused by the server |
| 39_prediction_stale_after_change | A changed year record marks the prediction STALE; it cannot be confirmed or published |
| 40_student_403_registrar_page | Student opening a Registrar page gets 403 |
| 41_lecturer_403_create_module | Lecturer typing the module-creation address gets 403 |
| 42_hod_403_predictions | HoD opening the predictions page gets 403 |
| 43_audit_log_transitions | Audit log with each workflow transition, user, role and time |

## Step-by-step walkthrough

`../walkthrough/` holds 34 screenshots of one complete run, from the Administrator creating a lecturer
to the student seeing the published result (described in `../walkthrough/README.md`).

## Notebook evidence

`notebook/` holds the notebook's charts (raw label values, raw missing values, quality before and after,
clean label distribution, feature correlation, model comparison, validation curve, learning curve,
hold-out confusion matrix, permutation importance). `notebook/cells/` holds pictures of the key cell
outputs: connection check, raw tables and checksums, issues before and after cleaning, the issue
register, the quarantine, the temporal check, the model comparison and selection, the hold-out results,
the finite feature matrix, the new students and NOT_SCORED records, the reload check, the refused model
files, the unchanged raw tables and the 22-check requirement checklist (section 25).
