# Student Automatic Promotion: Machine Learning and Deployment (FA2)

A promotion-recommendation system for a university with five roles: Administrator, Registrar,
Head of Department (HoD), Lecturer and Student. A machine-learning pipeline, trained in a Jupyter
notebook on the lecturer-provided MySQL dataset, recommends **PROMOTED**, **REPEAT** or **REVIEW** for
each student year. The recommendation is advisory: the Registrar confirms it with evidence, and only
the Administrator's approval publishes an official outcome to the student.

| Part | Where |
|---|---|
| Training (isolated folder): executed notebook, 25 sections ending with a 22-check requirement checklist | `training/FA2_student_promotion_ml.ipynb` (plain-text twin: `.py`), `training/promotion_ml/` |
| Final model exported by the notebook | `model/promotion_pipeline.joblib`, `model/model_metadata.json`, `model/training_report.json` |
| User seed file (all five roles) | `backend/seed/users.json`, loaded by `python manage.py seed_users` |
| Web application (Django) | `backend/` |
| Training dataset (lecturer-provided, unchanged) | `database/training_dataset.sql` |
| Deployment schema (reference) | `database/deployment_schema.sql` |
| Optional least-privilege MySQL users | `database/optional/` |
| MySQL configuration template | `database/mysql_config_template.cnf` |
| ERD | `docs/erd.png`, `docs/erd.svg`, `docs/erd.mmd` |
| Clean tables, quarantine report and cleaning log as files | `training/outputs/` (`student_year_clean.csv`, `module_result_clean.csv`, `quarantine_records.csv`, `quarantine_report.md`, `cleaning_log.csv`, `quality_issue_register.csv`, `analysis_feature_matrix.csv`, `new_sample_predictions.csv`) |
| Technical report with evidence for every role | `docs/TECHNICAL_REPORT.pdf` (also `.docx` and `.md`) |
| Opening presentation (read before the live demonstration) | `docs/FA2_presentation.pptx` |
| Step-by-step walkthrough slides with screenshots | `docs/FA2_walkthrough_slides.pptx` |
| User guide | `docs/USER_GUIDE.pdf` |
| Test evidence and screenshots | `docs/evidence/test_run.txt`, `docs/screenshots/`, `docs/walkthrough/`, `docs/evidence/notebook/` |

## 1. Two separate databases (MariaDB or MySQL)

| Database | Purpose | Who writes to it |
|---|---|---|
| `student_promotion_lo2_lab` | Training data. Raw tables stay untouched; the notebook adds clearly named derived tables (`student_year_clean`, `module_result_clean`, `quarantine_records`, `cleaning_log`, `quality_issue_register`, `analysis_feature_matrix`, `new_sample_predictions`, `model_comparison_results`). | The notebook only |
| `student_promotion_deployment` | Operational storage for users, modules, registrations, marks, year records, predictions, decisions and the audit log. | The web app, through Django migrations only |

The web app refuses to start if its database name is the training database, and it never uses
SQLite or CSV files for storage. Demo records in the deployment database are synthetic and marked
`is_synthetic`; they are never written to the training database.

## 2. Setup (Windows, macOS or Linux)

Requirements: **Python 3.11** (the pins in `requirements.txt` are checked for Python 3.11 on Windows; 3.12 also
works), **MariaDB 10.4+** as shipped with XAMPP (tested on MariaDB 10.11) or MySQL 8+, VS Code with the Python and
Jupyter extensions.

### 2.1 MySQL with phpMyAdmin (user root, no password)

1. Start MySQL (for example from XAMPP or WAMP) and open phpMyAdmin.
2. Create the training database: **Import** → choose `database/training_dataset.sql` → **Go**.
   The script creates `student_promotion_lo2_lab` itself. **Note:** it drops and recreates that
   database, so only import it once, or when you want to start over.
3. Create the deployment database: **Databases** → name `student_promotion_deployment`, collation
   `utf8mb4_general_ci` → **Create**. Leave it empty; Django creates the tables.
4. Optional: apply `database/mysql_config_template.cnf` (strict SQL mode, utf8mb4) and restart MySQL.

The app and the notebook connect as `root` with an empty password by default. Both values are still
read from `.env`, so you can change them without touching code. For a shared or production server,
use the least-privilege users in `database/optional/` instead and put their passwords in `.env`.

### 2.2 Python environment

```bash
python -m venv venv
# Windows: venv\Scripts\activate      macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python -m ipykernel install --user --name fa2-promotion --display-name "Python (FA2 promotion)"
```

On Windows, `mysqlclient` installs from a prebuilt wheel. On macOS/Linux it needs the MySQL client
headers first (`brew install mysql-client pkg-config` or `sudo apt install libmysqlclient-dev pkg-config`).

### 2.3 Environment variables

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

The defaults already match root with no password. Set a long random `DJANGO_SECRET_KEY`, for example from
`python -c "import secrets; print(secrets.token_urlsafe(50))"`. `.env` is listed in `.gitignore` and
must never be committed.

### 2.4 Train the model (isolated `training/` folder)

Open `training/FA2_student_promotion_ml.ipynb` in VS Code, choose the **Python (FA2 promotion)**
kernel, and select **Run All**. The notebook reads the raw tables, writes the derived tables to the
training database, compares models, evaluates once on the hold-out set, scores the new students and
exports the selected final pipeline to the top-level `model/` folder, then reloads it to check it.

That is the only link between training and the web app: the web app loads the final model from
`model/` and never imports or runs anything in `training/`. You don't need to open the notebook again
to run the app; retrain only if you want a new model, and the app picks up the new files from `model/`
after a restart (or **Model health → Reload and verify**).

Headless alternative (needs `pip install nbconvert`):

```bash
cd training
jupyter nbconvert --to notebook --execute --inplace FA2_student_promotion_ml.ipynb
```

### 2.5 Run the web application

```bash
cd backend
python manage.py migrate              # creates or upgrades tables; never drops data
python manage.py seed_users           # staff accounts only, from backend/seed/users.json
python manage.py runserver
```

Open http://127.0.0.1:8000/. `GET /health/` returns the database and model status as JSON (503 when
the model is missing or refused).

**If Model health says the model is unavailable or "Model file not found"**, run this in `backend/`:

```bash
python manage.py check_model
```

It prints the project folder, the exact paths the app reads (`model/promotion_pipeline.joblib`,
`model/model_metadata.json`, `model/training_report.json`), whether each file is found, and whether the
model loads and passes its checks. The Model health page shows the same paths. Usual causes:

- `MODEL_DIR`, `MODEL_PATH`, `MODEL_METADATA_PATH` or `TRAINING_REPORT_PATH` set in `.env` to a wrong
  folder. Leave them out to use `model/` at the project root. A relative value such as `MODEL_DIR=model`
  is read from the project folder, not from `backend/`.
- The files are in a different folder from the one shown, for example one folder level deeper after
  unzipping. Move `model/` next to `backend/`.
- The model files were copied in by hand and the metadata no longer matches the `.joblib` file; export
  them together from the notebook.

After fixing it, open Model health again; the app retries the load without a restart.

### 2.6 Run the tests

The tests create and then remove a temporary database `test_student_promotion_deployment`
(root can do this; a restricted user needs rights on that name, as in `database/optional/`).

```bash
cd backend
python manage.py test -v 2
```

Expected: `Ran 74 tests ... OK`. A saved run (Python 3.11, Django 4.2.7, MariaDB 10.11) is in
`docs/evidence/test_run.txt`.

## 3. Staff accounts, and starting from an empty database

**Only staff are seeded.** `backend/seed/users.json` holds the Administrator, Registrar, Heads of
Department and Lecturers, with the departments and programmes they need. Students, modules,
registrations, marks, year records and predictions are not seeded: you create every one of them
yourself in the app (section 4 and `docs/walkthrough/`).

```bash
python manage.py seed_users                        # password from SEED_DEMO_PASSWORD in .env
python manage.py seed_users --password "Another-Pass-1"
```

It is safe to run again: existing accounts and their passwords are left unchanged and nothing is
deleted. A student entry in the seed file is refused, because students are registered by the Registrar.

| Role | Username | Scope |
|---|---|---|
| Administrator | `admin1` | Whole system |
| Registrar | `registrar1` | All students and forwarded results |
| HoD | `hod_ict` | ICT department (IT and Software Engineering) |
| HoD | `hod_eng` | Engineering department (Civil, Electrical, Mechanical) |
| Lecturer | `lect_alice` | ICT |
| Lecturer | `lect_bob` | ICT |
| Lecturer | `lect_carol` | Engineering |

**Clearing old demo records.** If an earlier version of this package added demo students and modules
to your deployment database, remove them once with:

```bash
cd backend
python manage.py clear_demo_records --dry-run    # shows what would be deleted; deletes nothing
python manage.py clear_demo_records              # asks you to type the database name, then deletes
```

It deletes prediction reviews, predictions, prediction batches, marks, mark sheets, year records,
module registrations, modules, students and the student login accounts. It keeps the staff accounts,
departments, programmes and the audit log (audit entries made by a deleted student stay, with no user
attached). It only uses the deployment database from `.env`, refuses to run on the training database,
and runs in one transaction, so a failure deletes nothing. It does not touch the tables' structure.

**Ten modules per student.** A student is scored only when registered for all compulsory modules of
their programme and level and holding forwarded marks for 10 modules (`REQUIRED_MODULES_PER_YEAR`),
because every training record has 10 modules a year. Create 10 modules for the programme and level you
demonstrate, or the live inputs panel will say "Incomplete registration".

The app keeps every student at that shape: a student cannot register for an 11th module, the HoD cannot
create an 11th compulsory module for the same programme, level and year, and a student who already has
11 registrations is NOT_SCORED ("Too many registrations"). New modules default to 12 credits, as in the
training data (10 × 12 = 120 credits).

**Testing tools (off by default).** The module delete buttons and the Administrator's "Reset test data"
page only exist when `SHOW_DEMO_TOOLS=true` is set in `.env` (restart the server after changing it). With
the default `false`, the buttons are hidden and both pages return 404, so they cannot be reached by typing
the address either. Turn it on while you test and rehearse, and back to `false` for the presentation.

**Why a module closes to registration.** Once a lecturer submits a module's marks to the HoD, and after
the HoD forwards them, registration for that module closes: a new student would otherwise join a mark
sheet that was already reviewed. Registration opens again only if the HoD returns the marks, or after a reset.

**Resetting the test data (Administrator, `SHOW_DEMO_TOOLS=true`).** Sidebar → Testing → Reset test data.
The page shows the counts first. Give a reason and type `RESET`. In one transaction the app clears every
entered mark, puts every mark sheet back to Draft (so lecturers enter marks again and closed modules open
again), deletes the Registrar's year records and all predictions with their reviews and batches, and writes
a `TEST_DATA_RESET` entry with the reason and counts to the audit log. Modules, students, staff accounts,
departments, programmes and the audit log are kept. By default students keep their module registrations
(with empty marks); tick "Also remove the module registrations" to have every student register again from
the start.

**Deleting a module created by mistake (`SHOW_DEMO_TOOLS=true`).** As the HoD: Modules → the bin icon next to the module (the
Administrator has the same button under Module rosters). The page lists what will go: the students'
registrations, their marks and the mark sheet. Give a reason and type the module code to confirm. In one
transaction the app deletes the module with all of it, marks every prediction waiting for review for the
affected students as stale (predictions are kept, never deleted), and writes a `MODULE_DELETE` entry with
the reason, the students and the counts to the audit log. If a published decision used the module, only
the Administrator can delete it, and that decision is withdrawn (marked stale) so it can be run, confirmed
and approved again. After a delete, run a new prediction for the affected students.

## 4. Role-by-role verification

Modules are shown everywhere as code and title, for example `ICT601 (Software Engineering)`; a long title
wraps and the full name shows on hover. Filters list each module once. On the login page, "Keep me signed
in on this device" keeps the session for `REMEMBER_ME_DAYS` (default 14).

Sign in as each user and check the following. Every forbidden action returns a 403 page from the
server, not just a hidden button.

**Administrator (`admin1`)**
1. Dashboard shows approval queue, published outcomes and NOT_SCORED counts with real charts.
2. Users and roles: create a user (no password is typed: the account starts with `DEFAULT_ACCOUNT_PASSWORD`
   from `.env`), change a role, or reset to the starting password. At first sign-in a pop-up blocks the app
   until the person sets their own password, and the starting password is refused.
3. Audit log: search and filter sign-ins, mark submissions, forwards, predictions and decisions.
4. Forwarded marks and module rosters are read-only.
5. Predictions: the default queue shows only Registrar-confirmed items. Approve one with a justification;
   it becomes APPROVED and is published. Pending (unconfirmed) items have no approve button, and a
   direct POST is refused.
6. Model health: model version and checksum, a table comparing every model on accuracy, recall (macro)
   and F1-score (macro) with the reason Random Forest was selected, the confusion matrix explained as a
   table, results for each outcome, and "Reload and verify".
7. Model rules (Administrator only): every condition a student must meet before a prediction, the allowed values of each
   input next to the range seen in training, and the confidence levels.

**Registrar (`registrar1`)**
1. Students: create a student; the login starts with `DEFAULT_ACCOUNT_PASSWORD` and asks for a new password
   at first sign-in.
2. Student detail: enter attendance, previous repeats and reassessment modules; the live inputs panel
   lists any blocker (missing attendance, unregistered compulsory module, mark not forwarded).
3. Run a single prediction, or a batch for a programme and level. The batch predicts only students who meet
   every condition (registered, all marks forwarded, attendance recorded) and lists the others under
   "Skipped" with the reason and a link to fix the record. Confirm each prediction from the batch report;
   the Administrator can approve each confirmed one from the same report.
4. Open a PENDING prediction: the confidence card shows the top score, its level (High, Medium or Low)
   and a bar for each outcome. Confirm (evidence required) or return it. There is no publish button.

**HoD (`hod_ict`)**
1. Modules: create a module for the department and assign a department lecturer (other departments'
   lecturers are not offered and are refused on the server). With `SHOW_DEMO_TOOLS=true`, delete a module
   created by mistake with the bin icon (reason and module code required; audited).
2. Reviews: open a submitted mark sheet, then return it with a mandatory reason or forward it to the
   Registrar and Administrator.
3. Opening prediction decisions or Model rules returns 403.

**Lecturer (`lect_alice`)**
1. My modules lists only assigned modules; another lecturer's module returns 403. There is no
   create-module page.
2. Marks: search or filter the class list (no marks yet, CAT or SA missing, passing, failing), then enter
   CAT (0–40) and SA (0–60); the final mark is computed. Filtering only hides rows, so saving keeps every mark. Save draft, then submit. Submitted
   marks are read-only until the HoD returns them.

**Student (the login the Registrar created)**
1. Module registration lists only eligible modules for the student's programme, level and year; each
   module can be registered once.
2. My results shows a holding message until the Administrator publishes; after that, only the student's
   own marks and official outcome.

## 5. Security summary

- Passwords hashed with Django's PBKDF2; minimum length 10; new and reset accounts must set their own
  password before using the app (enforced by middleware, not only the pop-up).
- Every view checks role and ownership on the server (`role_required`, lecturer/HoD ownership checks).
- Sessions with HttpOnly cookies, CSRF on every form, `X-Frame-Options: DENY`.
- Strict SQL mode, CHECK constraints (mark ranges, roles, statuses), unique keys and foreign keys;
  every workflow change runs in a transaction and writes an audit entry.
- The model file is loaded only after its SHA-256, version, feature schema and labels match the
  metadata; anything else is refused and no prediction is recorded. The check also runs when the server
  starts, and the log says "Startup check: model ... verified and ready" or why prediction is unavailable.
- Records whose model inputs are not finite after preprocessing are returned as NOT_SCORED.
- Secrets only in `.env`; `.env` and the virtual environment are git-ignored.

## 6. Limitations

The model only recommends. Promotion rules, appeals, special circumstances and academic board
decisions are institutional regulations, so a person must confirm and approve every outcome. See
`docs/TECHNICAL_REPORT.md` for data limits and design decisions.
