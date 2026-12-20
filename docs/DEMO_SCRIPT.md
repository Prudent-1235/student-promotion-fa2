# FA2 demonstration guide

Follows section 10 of the brief. For each step: where, what to do, what the examiner should see, and what to say. The same guide is in `docs/FA2_demonstration_guide.pptx`, with the words in the speaker notes.

## Before the presentation

1. Start MySQL (XAMPP) and check both databases exist.
2. In `.env`: `SHOW_DEMO_TOOLS=false` and your own `DEFAULT_ACCOUNT_PASSWORD`.
3. `cd backend`, then `python manage.py migrate` and `python manage.py seed_users` (staff accounts only).
4. `python manage.py check_model`: it must say the model loads and is verified.
5. `python manage.py runserver`: the log says the model is verified and ready.
6. Open the notebook in VS Code with the kernel "Python (FA2 promotion)".
7. Prepare student 24RP00032 with nine of the ten modules (ITL5101–ITL5204) registered, marked, submitted and forwarded, and the year record entered. Keep ITL5205 for the live part.
8. Open one private browser window per role.

## Part B. Training data

### Step 1. Start from the imported training database (MySQL, 1 min)

**Do**

1. Open phpMyAdmin or MySQL Workbench.
2. Show the two databases: student_promotion_lo2_lab and student_promotion_deployment.
3. Open student_year_raw and scroll a few rows.

**The examiner should see:** Two separate schemas. The five raw tables are exactly as imported from the lecturer's SQL file.

**Say**

> I start from the lecturer's SQL file, imported into MySQL as the training database student_promotion_lo2_lab. I did not generate or replace any of it.
>
> The web system uses a different database, student_promotion_deployment. Training data is never used for users, passwords or live marks.
>
> The notebook takes a checksum of the five raw tables at the start and again at the end, to prove the raw tables were never changed.
>

**If asked:** Why two databases? The training data is deliberately dirty and historical; live academic records must be clean, secured and audited, so they live in their own schema.

Picture: `docs/evidence/notebook/cells/nb02_raw_tables.png`

### Step 2. Show the raw errors (VS Code, 1 min)

**Do**

1. In the notebook, open sections 7 to 9 (data-quality profile).
2. Point at the issue counts and the missing-values chart.

**The examiner should see:** Every kind of error is counted before anything is cleaned.

**Say**

> These are real values from the raw table. IDs with spaces or extra zeros, programmes spelled five different ways, levels written as L6 or six, averages written as text or above 100, attendance of 145 percent, the letter O in a number, and labels like PASS or UNKNOWN that are not allowed outcomes.
>
> The notebook profiles every column first: types, missing values, duplicates, invalid ranges, contradictions and possible leakage, and records them in an issue register.
>

### Step 3. Show how each error was treated (VS Code, 1 min)

**Do**

1. Open sections 10 and 11.
2. Show the cleaning rules C1 to C13 and the before/after table.

**The examiner should see:** Repair only with evidence (C2–C11); otherwise set missing and flag, or quarantine. 364 raw rows → 352 clean.

**Say**

> My rule was simple: repair a value only when the meaning is certain. Trimming an ID, mapping Info Tech to Information Technology, reading 92 percent as 92, or recomputing an annual average from the two semester averages.
>
> When a value is impossible, like 145 percent attendance or the word seventy, I set it to missing and flag it. I never invent an official mark.
>
> Every change is one row in the cleaning log, with the value before and after, so each repair can be traced back to the raw row.
>

Picture: `docs/evidence/notebook/03_quality_before_after.png`

### Step 4. Quarantine: what could not be fixed (VS Code, 1 min)

**Do**

1. Show the quarantine table in section 10.
2. Open training/outputs/quarantine_report.md in VS Code.

**The examiner should see:** 70 records quarantined with a reason code. Labels are never invented. Clean tables and files are written; raw tables are not touched.

**Say**

> Records that cannot be repaired with evidence go to quarantine with a reason: a missing or malformed student ID, a label that is not PROMOTED, REPEAT or REVIEW, module counts that do not add up, earned credits above registered credits, or a module whose final mark is not CAT plus exam.
>
> Nine yearly rows and sixty-one module rows are quarantined. They are kept, with their raw ID, in the quarantine_records table and in the quarantine report, but they are not used for training.
>
> The clean results are new tables, such as student_year_clean and cleaning_log, and the same tables are written as CSV files in training/outputs.
>

Picture: `docs/evidence/notebook/cells/nb08_files_quarantine.png`

## Part C. Notebook

### Step 5. Run the notebook (VS Code, 1 min)

**Do**

1. Open training/FA2_student_promotion_ml.ipynb in VS Code.
2. Choose the kernel "Python (FA2 promotion)".
3. Click Run All (about one minute). Keep talking while it runs.

**The examiner should see:** It connects to MySQL on localhost with credentials from .env, and checks the database name and version.

**Say**

> The notebook runs in VS Code with the project's virtual environment. Credentials come from the .env file, which is not in GitHub.
>
> I click Run All now. Everything I show next is produced by this run, not typed by hand.
>

**If asked:** Where is the password? In .env, which is excluded from Git; .env.example is the template.

Picture: `docs/evidence/notebook/cells/nb01_connect.png`

### Step 6. Features without leakage, and no missing values (VS Code, 1 min)

**Do**

1. Show section 12 (features) and the final feature matrix in section 20.

**The examiner should see:** Seven engineered features. Names, IDs, gender, fees, dates and the label are excluded. 352 × 30 matrix with zero NaN and zero Inf.

**Say**

> The model uses fourteen academic inputs and seven engineered features: pass rate, fail rate, credit-completion rate, credit shortfall, semester change, reassessment rate and core failure.
>
> Names, student IDs, gender, age, fees, dates and the label itself are never inputs, so the model cannot learn from identity or from information known only after the decision.
>
> Missing values are imputed only inside the pipeline, fitted on training folds, and each imputed record is flagged in the export. The final matrix has zero missing and zero infinite values.
>

Picture: `docs/evidence/notebook/cells/nb14_finite.png`

### Step 7. Compare the models (VS Code, 1 min)

**Do**

1. Show sections 14 to 16: baselines, five classifiers and the comparison table.

**The examiner should see:** Logistic Regression, Random Forest, Extra Trees, HistGradientBoosting and SVM, tuned with GridSearchCV on student-grouped 5-fold CV.

**Say**

> I compared five classifiers and two baselines. Each one was tuned with grid search on five folds that keep every student in one fold only, scored by macro-F1 because the classes are imbalanced.
>
> The baselines show why accuracy alone misleads: always saying PROMOTED gives 84 percent accuracy but a macro-F1 of only 0.30.
>

Picture: `docs/evidence/notebook/06_model_comparison.png`

### Step 8. Justify the choice: Random Forest (VS Code, 1 min)

**Do**

1. Show sections 17 and 18: the validation curve, the learning curve and the selection rule.

**The examiner should see:** Highest CV macro-F1; tie with Extra Trees, simpler model kept. Depth 3 keeps the train–CV gap small.

**Say**

> Random Forest and Extra Trees tied on every score. My rule takes the best macro-F1, and when two are within one standard deviation, the simpler one; I kept Random Forest with depth 3.
>
> HistGradientBoosting fits the training data almost perfectly but scores much lower in cross-validation, which is overfitting. The validation and learning curves show the depth-3 forest is neither over- nor underfitting.
>

### Step 9. Hold-out test, evaluated once (VS Code, 1 min)

**Do**

1. Show sections 19 and 20: metrics, confusion matrix and per-class report.

**The examiner should see:** Accuracy 0.972, balanced accuracy 0.867, macro-F1 0.911 on 71 unseen students. Two REPEAT students were predicted PROMOTED.

**Say**

> The hold-out set of 71 students was used once, at the end. Accuracy is 0.972 and macro-F1 is 0.911.
>
> The important error: two of the five students who repeated were recommended for promotion. REPEAT recall is 0.6. That is exactly why a person must check every recommendation before it becomes official.
>
> A temporal test was checked first, but the earlier year has only 15 rows and one REPEAT, so grouped folds were used and results per year are reported.
>

Picture: `docs/evidence/notebook/09_holdout_confusion_matrix.png`

### Step 10. New students and NOT_SCORED (VS Code, 1 min)

**Do**

1. Show sections 21 and 22.
2. Scroll right to show every input, engineered feature, class score and review action.

**The examiner should see:** Five students scored with all columns; three refused with a reason. Nothing imputed for them.

**Say**

> The model scored new, unlabelled students. For each one the table shows every original input, every engineered feature, the score of each class and the review action.
>
> Three records are refused as NOT_SCORED with the reason: a missing semester average, a programme the model never saw, and attendance above 100. The model does not guess.
>
> The scores show how strongly the model leans; they are not calibrated probabilities.
>

### Step 11. Save and reload the pipeline (VS Code, 1 min)

**Do**

1. Show section 23: save, reload, identical results, refused files.
2. Show section 25: all 22 checks passed.

**The examiner should see:** Reloaded pipeline gives identical labels and scores. Missing, tampered and wrong-version files are refused. Raw tables unchanged.

**Say**

> The whole fitted pipeline, preprocessing and model together, is saved with joblib, with metadata: version, feature schema, algorithm, evaluation date, metrics and a SHA-256 checksum.
>
> After reloading, the predictions are identical. A missing file, a tampered file and a wrong version are all refused before joblib loads anything, so an untrusted file is never loaded.
>
> The last section re-checks every requirement of the brief automatically; all 22 checks pass, including that the raw tables are unchanged.
>

Picture: `docs/evidence/notebook/cells/nb17_reload.png`

## Part D. Web system

### Step 12. Sign in to all five roles (All roles, 1 min)

**Do**

1. Use one browser window (or private window) per role.
2. Sign in as admin1, registrar1, hod_ict, the lecturer and the student.
3. Show that each menu is different.

**The examiner should see:** Each role sees only its own pages. The server checks the role on every page, not only the menu.

**Say**

> The web system is a Django application on the deployment database. There are five roles, and each one sees a different dashboard and menu.
>
> Passwords are hashed. A new account starts with a temporary password and must choose its own at the first sign-in.
>

### Step 13. HoD creates the module and assigns the lecturer (Head of Department, 1 min)

**Do**

1. Modules → New module.
2. ITL5205 Entrepreneurship, 10 credits, Level 5, Semester 2, Information Technology.
3. Assign the lecturer, tick compulsory, Save.

**The examiner should see:** Only the HoD can create modules; only lecturers of the HoD's department are offered.

**Say**

> The Head of Department creates the module with its code, title, credits, level and year, and assigns a lecturer from the department.
>
> Lecturers cannot create modules: that page returns 403 for them. I will show that later.
>

Picture: `docs/walkthrough/05_hod_create_module.jpg`

### Step 14. Registrar registers a student (Registrar, 1 min)

**Do**

1. Students → New student.
2. Type a new registration number (for example 24RP00033), names, programme, level.
3. Save, then show the student page: NOT_SCORED with the reasons.

**The examiner should see:** Unique registration number and username. No password typed. The live panel lists what is missing before a prediction is possible.

**Say**

> The Registrar creates the student record and login. The registration number must be unique.
>
> This new student has no registrations and no marks yet, so the page already says the student cannot be scored and lists the reasons. Nothing is guessed.
>
> For the rest of the demonstration I use student 24RP00032, prepared before the presentation with nine of the ten modules, so the remaining steps fit the time.
>

Picture: `docs/walkthrough/07_registrar_create_student.jpg`

### Step 15. Student registers for the module (Student, 1 min)

**Do**

1. Sign in as 24rp00032.
2. Module registration → Register ITL5205 → confirm.
3. Show 10 of 10 modules, 120 credits.
4. Open My results: still hidden.

**The examiner should see:** Only eligible modules are listed; a module can be registered once. Results stay hidden before publication.

**Say**

> The student registers once for each eligible module of their programme, level and year. A second registration for the same module is refused by a unique key in the database.
>
> My results shows a holding message: no marks and no recommendation are visible before the Administrator publishes.
>

Picture: `docs/walkthrough/12_student_registered.jpg`

### Step 16. Lecturer enters marks and submits (Lecturer, 1 min)

**Do**

1. My modules → ITL5205 → Marks.
2. First type CAT 45: Save draft is refused.
3. Type CAT 35 and SA 54 (final 89), Save draft, then Save and submit.

**The examiner should see:** CAT 0–40 and SA 0–60 are checked by the server and the database. Submitted marks become read-only.

**Say**

> The lecturer sees only modules assigned by the HoD and only students registered in them.
>
> If I type 45 for CAT, the server refuses it, even when the browser check is bypassed, and nothing is saved. With valid marks the final is calculated as CAT plus SA.
>
> After submitting, the marks are read-only until the HoD returns them.
>

Picture: `docs/screenshots/35_lecturer_invalid_cat_refused.png`

### Step 17. HoD reviews: forward or return (Head of Department, 1 min)

**Do**

1. Mark reviews → ITL5205.
2. Point at Return to lecturer (a reason is required).
3. Click Forward to Registrar and Administrator → confirm.

**The examiner should see:** The HoD sees only own-department sheets, cannot forward drafts, and logs who forwarded and when.

**Say**

> The HoD verifies the marks against the official mark sheet. If something is wrong, Return sends them back to the lecturer with a mandatory reason, and any unapproved prediction for those students becomes stale.
>
> Here the marks are correct, so I forward them to both the Registrar and the Administrator. The HoD cannot approve predictions.
>

Picture: `docs/walkthrough/20_hod_forward_confirm.jpg`

### Step 18. Registrar runs the prediction (Registrar, 1 min)

**Do**

1. Forwarded marks: show CAT, SA and final for 24RP00032.
2. Open the student → check the year record (attendance 95, repeats 0, reassessments 0).
3. Click Run prediction.

**The examiner should see:** PROMOTED at 92%, High confidence. Inputs snapshot, hash and model version are stored.

**Say**

> The Registrar sees the forwarded marks with CAT, SA and final. The prediction runs only when all ten modules are registered and forwarded and the year record is complete.
>
> The model recommends PROMOTED with a score of 92 percent, high confidence. The exact inputs, their hash, the model version and the time are stored with the prediction.
>
> The Registrar and Administrator can also run a batch; students who are not ready are skipped with the reason.
>

Picture: `docs/walkthrough/24_prediction_result.jpg`

### Step 19. Registrar confirms with evidence (Registrar, 1 min)

**Do**

1. Write the evidence: "Checked forwarded marks, credits and attendance register against the promotion regulations".
2. Click Confirm.

**The examiner should see:** Evidence is required. The Registrar cannot publish.

**Say**

> The model only recommends. The Registrar checks the official records and regulations, writes the evidence and confirms the outcome, or returns it.
>
> Confirmation is recorded with the Registrar's name and the time. The Registrar cannot publish anything.
>

Picture: `docs/walkthrough/25_registrar_confirm.jpg`

### Step 20. Administrator approves and publishes (Administrator, 1 min)

**Do**

1. Predictions → the confirmed outcome.
2. Write a justification (for example the academic board meeting).
3. Approve and publish → confirm.

**The examiner should see:** Only Registrar-confirmed, unchanged predictions can be approved. Approval publishes the official outcome.

**Say**

> The Administrator sees only outcomes the Registrar has confirmed. Approval needs a written justification, and the system re-checks that the inputs have not changed since the prediction.
>
> Approving publishes the official decision and the verified marks to the student.
>

Picture: `docs/walkthrough/28_admin_approve_confirm.jpg`

### Step 21. Student sees the published result (Student, 1 min)

**Do**

1. Sign in as the student → My results.

**The examiner should see:** Official outcome PROMOTED with own verified marks only.

**Say**

> Now the student sees the official outcome and their own verified marks, and nothing about any other student.
>
> That completes the flow: lecturer, HoD, Registrar, Administrator and student, each doing only their own part.
>

Picture: `docs/walkthrough/30_student_published_result.jpg`

## Part E. Controls

### Step 22. Attempt an unauthorized operation (Lecturer, 1 min)

**Do**

1. As the lecturer, type the address /hod/modules/new/ in the browser.
2. Optionally, as the student, open /registrar/students/.

**The examiner should see:** 403: the server refuses, even with a typed address.

**Say**

> Hiding buttons is not security, so I type the address of the module-creation page directly as the lecturer. The server returns 403 because only the HoD may create modules.
>
> The same happens for any role opening another role's page. The automated tests check every role against every protected page.
>

**If asked:** What if someone sends the form directly? The server checks the role and ownership on every request; for example an Administrator's approval of an unconfirmed prediction is refused by the server (screenshot 38).

Picture: `docs/screenshots/41_lecturer_403_create_module.png`

### Step 23. Changed records make a prediction stale (Registrar, 1 min)

**Do**

1. Show screenshot or, if time allows, change a confirmed student's attendance and reopen the prediction.

**The examiner should see:** Any change to marks, registrations or the year record marks the prediction STALE; it cannot be confirmed or published.

**Say**

> If marks, registrations or the year record change after a prediction, the prediction becomes stale and must be run and reviewed again. A stale prediction can never be published.
>

Picture: `docs/screenshots/39_prediction_stale_after_change.png`

### Step 24. Every step is in the audit log (Administrator, 1 min)

**Do**

1. Administrator → Audit log.
2. Filter by action or role.

**The examiner should see:** Who did what and when: module created, registered, marks saved, submitted, returned or forwarded, prediction run, confirmed, published.

**Say**

> Every sign-in and every state change is recorded with the user, role, time and IP address, so each decision can be traced to a responsible person.
>

Picture: `docs/screenshots/43_audit_log_transitions.png`

## Part F. Close

### Step 25. Why the model cannot replace the regulations (Talk, 1 min)

**Do**

1. Say this in your own words while showing the slide.

**The examiner should see:** Recommendation, not decision.

**Say**

> To finish: the model learns patterns from past synthetic decisions. It does not know the regulations, appeals or special circumstances, and it makes mistakes, especially for the small REPEAT group.
>
> That is why it can only recommend. The lecturer and HoD verify the marks, the Registrar confirms against the regulations, and the Administrator approves. A person is accountable for every official outcome.
>
> Thank you. I am happy to take questions.
>

## Backup: likely questions

| Question | Answer |
|---|---|
| Why macro-F1 and not accuracy? | 84% of students are PROMOTED, so always saying PROMOTED already gets 84% accuracy. Macro-F1 weights the three outcomes equally. |
| How do you avoid leakage? | Student-grouped folds, imputer fitted inside the pipeline on training folds, no IDs, names, dates or label as inputs, hold-out used once. |
| What if a value is missing in the live system? | The prediction is NOT_SCORED with the exact reason; the record must be corrected by the responsible person. Nothing is filled in. |
| What if the model file is replaced? | The checksum in the metadata no longer matches, so the app refuses to load it; the health page and the start-up log show why. |
| How do you retrain? | Re-run the notebook; it writes a new version to model/. Restart the app, which checks the version and checksum. The app never trains on live data. |
| Why is attendance entered by the Registrar? | The marks workflow does not produce attendance, repeats or reassessments, so the Registrar enters them with a source note; the entry is audited. |
| How many tests? | 66 automated tests on a temporary MySQL database: roles and 403s, workflow, constraints, privacy, stale predictions, model checks. |
