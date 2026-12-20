# ---
# jupyter:
#   jupytext:
#     formats: ipynb,py:percent
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.19.8
#   kernelspec:
#     display_name: Python 3 (fa2 venv)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # FA2: Student Automatic Promotion — ML Notebook
#
# ## 1. Goal
# Predict **PROMOTED / REPEAT / REVIEW** from a student's yearly academic record, using the lecturer's
# synthetic training database `student_promotion_lo2_lab`. The raw tables are read only, never changed.
#
# **Where each part of the brief is answered** (section 25 re-checks every row automatically):
#
# | Brief requirement | Notebook section | Proof you will see |
# |---|---|---|
# | 1. MySQL on localhost, training DB only, raw tables untouched | 3, 4, 24 | `DATABASE()` check, `CHECKSUM TABLE` before = after |
# | 2.1 Profile types, missingness, labels, duplicates, ranges, contradictions, leakage; issue register and charts | 5–9, 11 | profile tables, issue register, charts |
# | 2.2 VS Code, venv, `.env`, MySQL connector, schema validation | 2, 3, 5 | versions, connection, schema assertions |
# | 2.3 Clean with evidence, otherwise quarantine; before/after counts | 10, 11 | cleaning log, quarantine table and files, before/after table |
# | 2.4 Types, encoding, scaling, fold-only imputation, imputation flags, no leakage | 13, 20 | pipeline code, flags export, zero NaN/Inf matrix |
# | 2.5 Engineered features, excluded fields | 12 | feature code, exclusion list |
# | 3. Four+ models, baseline, grouped CV, grid search, overfit checks | 13–18 | comparison table, validation and learning curves |
# | 3. One hold-out evaluation with full report and error/fairness discussion | 19, 20 | metrics, confusion matrix, per-class table |
# | 3. Five+ new students, NOT_SCORED with reasons | 21, 22 | all inputs, features, scores, action |
# | 3. joblib pipeline + metadata, reload consistency, untrusted files refused | 23, 24 | identical reload, 3 refused files |
# | 11–12. No-missing-values policy | 10, 20, 22 | flags, finite matrix, blocked samples |

# %% [markdown]
# ## 2. Imports and settings
# Credentials come from environment variables (`.env`, not in Git).

# %%
import os
import sys
import json
import hashlib
import platform
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import seaborn as sns
import sklearn
import joblib
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, inspect

from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, classification_report,
                             confusion_matrix, ConfusionMatrixDisplay, f1_score,
                             precision_recall_fscore_support)
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold, learning_curve, validation_curve
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.svm import SVC

# This notebook is self-contained in the `training/` folder: it uses its own copy of the feature package
# (`training/promotion_ml`) and its only output for the web app is the final model in `../model/`.
TRAINING_DIR = Path.cwd().resolve() if Path.cwd().name == "training" else Path.cwd().resolve() / "training"
PROJECT_ROOT = TRAINING_DIR.parent
sys.path.insert(0, str(TRAINING_DIR))
import promotion_ml
from promotion_ml import (AcademicFeatureEngineer, MODEL_INPUT_COLUMNS, BASE_NUMERIC_FEATURES,
                          ENGINEERED_FEATURES, CLASS_LABELS, ALLOWED_PROGRAMMES,
                          validate_record, predict_frame, load_trusted_pipeline, ModelArtifactError)

load_dotenv(PROJECT_ROOT / ".env")
warnings.filterwarnings("ignore", category=FutureWarning)
pd.set_option("display.max_columns", 60)
pd.set_option("display.width", 200)
sns.set_theme(style="whitegrid")
RANDOM_STATE = 42
ARTIFACT_DIR = PROJECT_ROOT / "model"   # the web app loads the final model from here and nowhere else
ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

print("Python      :", platform.python_version())
print("pandas      :", pd.__version__)
print("scikit-learn:", sklearn.__version__)
print("Project root:", PROJECT_ROOT)

# %% [markdown]
# ## 3. Connect to MySQL
# Reads the training database only. The web app uses a separate deployment database.

# %%
def env(name, default=None):
    value = os.getenv(name, default)
    if value is None:
        raise RuntimeError(f"Environment variable {name} is not set. Copy .env.example to .env.")
    return value

TRAIN_DB = env("TRAIN_DB_NAME", "student_promotion_lo2_lab")
engine = create_engine(
    f"mysql+pymysql://{env('TRAIN_DB_USER', 'root')}:{env('TRAIN_DB_PASSWORD', '')}@"
    f"{env('TRAIN_DB_HOST', '127.0.0.1')}:{env('TRAIN_DB_PORT', '3306')}/{TRAIN_DB}?charset=utf8mb4",
    pool_pre_ping=True,
)
with engine.connect() as conn:
    info = conn.execute(text("SELECT DATABASE() AS db, VERSION() AS version, @@character_set_database AS charset")).mappings().one()
print(dict(info))
assert info["db"] == "student_promotion_lo2_lab", "Connected to the wrong database"
_ver = info["version"]
_major, _minor = (int(x) for x in _ver.split("-")[0].split(".")[:2])
if "mariadb" in _ver.lower():
    assert (_major, _minor) >= (10, 4), "MariaDB 10.4+ is required"
else:
    assert _major >= 8, "MySQL 8+ is required"

# %% [markdown]
# ## 4. Inspect the raw tables
# Take a checksum of each raw table now; it is compared again at the end.

# %%
RAW_TABLES = ["student_year_raw", "module_result_raw", "issue_catalog", "lab_tasks", "student_prediction_samples"]

def table_checksums():
    with engine.connect() as conn:
        rows = conn.execute(text("CHECKSUM TABLE " + ", ".join(RAW_TABLES))).fetchall()
    return {r[0].split(".")[-1]: r[1] for r in rows}

raw_checksums_before = table_checksums()

tables = pd.read_sql(text("""
    SELECT TABLE_NAME, TABLE_TYPE, TABLE_ROWS
    FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = :db ORDER BY TABLE_NAME"""), engine, params={"db": TRAIN_DB})
counts = {t: pd.read_sql(text(f"SELECT COUNT(*) AS n FROM `{t}`"), engine)["n"][0] for t in RAW_TABLES}
tables["exact_rows"] = tables["TABLE_NAME"].map(counts)
tables["raw_checksum_before"] = tables["TABLE_NAME"].map(raw_checksums_before)
tables

# %%
syr_raw = pd.read_sql(text("SELECT * FROM student_year_raw ORDER BY raw_id"), engine)
mrr_raw = pd.read_sql(text("SELECT * FROM module_result_raw ORDER BY raw_id"), engine)
issue_catalog = pd.read_sql(text("SELECT * FROM issue_catalog ORDER BY issue_id"), engine)
samples_raw = pd.read_sql(text("SELECT * FROM student_prediction_samples ORDER BY student_id"), engine)
print("student_year_raw :", syr_raw.shape)
print("module_result_raw:", mrr_raw.shape)
syr_raw.head(8)

# %%
mrr_raw.head(5)

# %% [markdown]
# ## 5. Schema and data dictionary
# Raw values are stored as text on purpose, so each one is checked before conversion.

# %%
schema = pd.read_sql(text("""
    SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE, CHARACTER_MAXIMUM_LENGTH
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = :db AND TABLE_NAME IN ('student_year_raw','module_result_raw')
    ORDER BY TABLE_NAME, ORDINAL_POSITION"""), engine, params={"db": TRAIN_DB})

ROLE = {
    "raw_id": "Row lineage key (not a feature)", "student_id": "Student identifier (grouping only, not a feature)",
    "student_name": "Personal data - excluded", "academic_year": "Academic year (splitting/temporal analysis)",
    "programme": "Model input (categorical)", "level": "Model input", "age": "Sensitive - excluded",
    "gender": "Sensitive - excluded (fairness analysis only)", "admission_date": "Date - excluded",
    "semester_1_avg": "Model input", "semester_2_avg": "Model input", "annual_avg": "Model input",
    "registered_modules": "Model input", "passed_modules": "Model input", "failed_modules": "Model input",
    "registered_credits": "Model input", "earned_credits": "Model input", "attendance": "Model input",
    "core_modules_failed": "Model input", "reassessment_modules": "Model input", "previous_repeats": "Model input",
    "fees_balance_rwf": "Sensitive/irrelevant - excluded", "promotion_decision": "TARGET label",
    "decision_recorded_at": "Post-decision timestamp - leakage, excluded", "source_system": "Lineage only",
    "ingestion_batch": "Lineage only", "notes": "Lineage only",
}
dictionary = schema[schema.TABLE_NAME == "student_year_raw"].copy()
dictionary["role_in_project"] = dictionary["COLUMN_NAME"].map(ROLE)
dictionary

# %%
EXPECTED_YEARLY = ["raw_id", "student_id", "student_name", "academic_year", "programme", "level", "age", "gender",
                   "admission_date", "semester_1_avg", "semester_2_avg", "annual_avg", "registered_modules",
                   "passed_modules", "failed_modules", "registered_credits", "earned_credits", "attendance",
                   "core_modules_failed", "reassessment_modules", "previous_repeats", "fees_balance_rwf",
                   "promotion_decision", "decision_recorded_at", "source_system", "ingestion_batch", "notes"]
EXPECTED_MODULE = ["raw_id", "student_id", "academic_year", "module_code", "module_name", "attempt_number",
                   "cat_score", "exam_score", "final_score", "credits", "module_result", "assessment_date",
                   "lecturer_code", "source_system"]
assert list(syr_raw.columns) == EXPECTED_YEARLY, "student_year_raw schema changed"
assert list(mrr_raw.columns) == EXPECTED_MODULE, "module_result_raw schema changed"
print("Schema validation passed: both raw tables have the expected columns in the expected order.")

# %% [markdown]
# ## 6. Explore the raw data

# %%
fig, axes = plt.subplots(1, 3, figsize=(17, 4))
syr_raw["promotion_decision"].fillna("<NULL>").value_counts().plot.bar(ax=axes[0], color="#4c72b0")
axes[0].set_title("Raw promotion_decision values (before cleaning)")
syr_raw["programme"].fillna("<NULL>").value_counts().plot.barh(ax=axes[1], color="#55a868")
axes[1].set_title("Raw programme values")
syr_raw["source_system"].fillna("<NULL>").value_counts().plot.bar(ax=axes[2], color="#c44e52")
axes[2].set_title("Source system (lineage)")
plt.tight_layout(); plt.show()

# %% [markdown]
# ## 7. Data-quality profile
# Count NULL, blank, whitespace and placeholder values separately.

# %%
MISSING_TOKENS = {"n/a", "na", "unknown", "?", "-", "null", "none"}

def missing_kind(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "sql_null"
    s = str(v)
    if s == "":
        return "empty_string"
    if s.strip() == "":
        return "whitespace"
    if s.strip().casefold() in MISSING_TOKENS:
        return "placeholder"
    return None

def missingness_profile(df, exclude=("raw_id",)):
    rows = []
    for c in df.columns:
        if c in exclude:
            continue
        kinds = df[c].map(missing_kind)
        rows.append({"column": c, "sql_null": (kinds == "sql_null").sum(), "empty_string": (kinds == "empty_string").sum(),
                     "whitespace": (kinds == "whitespace").sum(), "placeholder": (kinds == "placeholder").sum()})
    out = pd.DataFrame(rows)
    out["total_missing_like"] = out[["sql_null", "empty_string", "whitespace", "placeholder"]].sum(axis=1)
    return out[out.total_missing_like > 0].sort_values("total_missing_like", ascending=False)

miss_yearly_raw = missingness_profile(syr_raw)
miss_module_raw = missingness_profile(mrr_raw)
miss_yearly_raw

# %%
miss_module_raw

# %%
import re

NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")

def parse_number(v):
    """Parse a raw numeric string. Returns (value, issue). Never guesses words or ambiguous text."""
    if missing_kind(v):
        return np.nan, "missing"
    s = str(v).strip()
    issue = None
    if s.endswith("%"):
        s, issue = s[:-1].strip(), "percent_suffix"
    if re.fullmatch(r"-?\d+,\d+", s):
        s, issue = s.replace(",", "."), "decimal_comma" if issue is None else issue + "+decimal_comma"
    if NUM_RE.fullmatch(s):
        return float(s), issue
    if re.fullmatch(r"-?\d+(\.\d+)?[eE][+-]?\d+", s):
        return float(s), "scientific_notation"
    if re.fullmatch(r"[0-9Oo]+", s) and re.search(r"[Oo]", s):
        return np.nan, "letter_O_instead_of_zero"
    return np.nan, "non_numeric_text"

NUMERIC_YEARLY = ["semester_1_avg", "semester_2_avg", "annual_avg", "registered_modules", "passed_modules",
                  "failed_modules", "registered_credits", "earned_credits", "attendance", "core_modules_failed",
                  "reassessment_modules", "previous_repeats", "age", "fees_balance_rwf"]
format_issues = []
for c in NUMERIC_YEARLY:
    for rid, v in zip(syr_raw.raw_id, syr_raw[c]):
        val, issue = parse_number(v)
        if issue and issue != "missing":
            format_issues.append({"raw_id": rid, "column": c, "raw_value": v, "issue": issue, "parsed": val})
format_issues = pd.DataFrame(format_issues)
format_issues

# %%
def norm_id(v):
    return None if missing_kind(v) else str(v).strip().upper()

def norm_year(v):
    if missing_kind(v):
        return None
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4})\s*[/-]\s*(\d{2}|\d{4})", s)
    if not m:
        return s
    a, b = int(m.group(1)), m.group(2)
    b = int(b) if len(b) == 4 else int(str(a)[:2] + b)
    return f"{a}/{b}"

def profile_yearly(df, label="raw"):
    """Count the main quality issues in a yearly table (raw or clean)."""
    d = df.copy()
    ids = d["student_id"].map(norm_id)
    years = d["academic_year"].map(norm_year)
    p = {c: d[c].map(lambda v: parse_number(v)[0]) for c in NUMERIC_YEARLY if c in d}
    key = pd.Series(list(zip(ids, years)))
    valid_years = years.map(lambda y: bool(y and re.fullmatch(r"\d{4}/\d{4}", y) and int(y[5:]) == int(y[:4]) + 1))
    label_vals = d["promotion_decision"].map(lambda v: None if missing_kind(v) else str(v))
    return {
        "missing or malformed student_id": int((~ids.fillna("").str.fullmatch(r"\d{2}RP\d{5}")).sum()),
        "ids with whitespace/case problems": int(d["student_id"].fillna("").map(lambda s: s != s.strip().upper()).sum()),
        "duplicate student-year keys (extra rows)": int(key.duplicated().sum()),
        "non-standard or invalid academic_year": int((~valid_years | (d["academic_year"].fillna("") != years.fillna(""))).sum()),
        "programme not in approved dictionary": int((~d["programme"].isin(ALLOWED_PROGRAMMES)).sum()),
        "level not 5/6/7 digit": int((~d["level"].astype(str).isin(["5", "6", "7"])).sum()),
        "missing-like academic values": int(sum(d[c].map(missing_kind).notna().sum() for c in BASE_NUMERIC_FEATURES if c != "level")),
        "unparseable numeric text": int(sum(d[c].map(lambda v: parse_number(v)[1] in ("non_numeric_text", "letter_O_instead_of_zero")).sum() for c in BASE_NUMERIC_FEATURES if c != "level")),
        "formatted numbers (%, comma, e-notation)": int(sum(d[c].map(lambda v: parse_number(v)[1] not in (None, "missing", "non_numeric_text", "letter_O_instead_of_zero")).sum() for c in BASE_NUMERIC_FEATURES if c != "level")),
        "averages/attendance outside 0-100": int(sum(((p[c] < 0) | (p[c] > 100)).sum() for c in ["semester_1_avg", "semester_2_avg", "annual_avg", "attendance"])),
        "negative counts": int(sum((p[c] < 0).sum() for c in ["registered_modules", "passed_modules", "failed_modules", "previous_repeats", "core_modules_failed", "reassessment_modules"])),
        "registered != passed + failed": int((p["registered_modules"] != p["passed_modules"] + p["failed_modules"]).where(p["passed_modules"].notna() & p["failed_modules"].notna() & p["registered_modules"].notna(), False).sum()),
        "earned credits > registered credits": int((p["earned_credits"] > p["registered_credits"]).sum()),
        "annual avg inconsistent with semesters (>1 pt)": int((((p["semester_1_avg"] + p["semester_2_avg"]) / 2 - p["annual_avg"]).abs() > 1).sum()),
        "label not exactly PROMOTED/REPEAT/REVIEW": int((~label_vals.isin(CLASS_LABELS)).sum()),
    }

issues_before_yearly = profile_yearly(syr_raw)
pd.Series(issues_before_yearly, name="rows affected (raw)").to_frame()

# %% [markdown]
# ## 8. Missing values and duplicates

# %%
syr_raw["_id"] = syr_raw["student_id"].map(norm_id)
syr_raw["_year"] = syr_raw["academic_year"].map(norm_year)
dup_mask = syr_raw.duplicated(["_id", "_year"], keep=False)
dup_rows = syr_raw[dup_mask].sort_values(["_id", "_year", "raw_id"])
compare_cols = [c for c in EXPECTED_YEARLY if c not in ("raw_id",)]
dup_rows["exact_copy_after_trim"] = dup_rows.groupby(["_id", "_year"], dropna=False)[compare_cols].transform(
    lambda s: s.astype(str).str.strip().nunique() == 1).all(axis=1)
dup_rows[["raw_id", "student_id", "academic_year", "semester_1_avg", "semester_2_avg", "annual_avg",
          "promotion_decision", "source_system", "exact_copy_after_trim"]]

# %%
fig, ax = plt.subplots(figsize=(9, 4))
miss_yearly_raw.set_index("column")[["sql_null", "empty_string", "whitespace", "placeholder"]].plot.barh(stacked=True, ax=ax)
ax.set_title("Missing-like values in student_year_raw by kind"); ax.set_xlabel("rows")
plt.tight_layout(); plt.show()

# %% [markdown]
# ### Module table checks
# Expected key: (student_id, academic_year, module_code, attempt_number).

# %%
mrr = mrr_raw.copy()
mrr["_id"] = mrr["student_id"].map(norm_id)
mrr["_year"] = mrr["academic_year"].map(norm_year)
for c in ["cat_score", "exam_score", "final_score", "credits", "attempt_number"]:
    parsed = mrr[c].map(parse_number)
    mrr["_" + c] = parsed.map(lambda t: t[0])
    mrr["_" + c + "_issue"] = parsed.map(lambda t: t[1])
known_ids = set(syr_raw["_id"].dropna())
module_checks = {
    "missing or malformed student_id": int((~mrr["_id"].fillna("").str.fullmatch(r"\d{2}RP\d{5}")).sum()),
    "orphan rows (student not in yearly table)": int((~mrr["_id"].isin(known_ids)).sum()),
    "missing module_code": int(mrr["module_code"].map(missing_kind).notna().sum()),
    "CAT outside 0-40": int(((mrr["_cat_score"] < 0) | (mrr["_cat_score"] > 40)).sum()),
    "exam outside 0-60": int(((mrr["_exam_score"] < 0) | (mrr["_exam_score"] > 60)).sum()),
    "final != CAT + exam (>0.5)": int(((mrr["_cat_score"] + mrr["_exam_score"] - mrr["_final_score"]).abs() > 0.5).sum()),
    "invalid credits (not positive <= 60)": int((~mrr["_credits"].between(1, 60)).sum()),
    "invalid attempt_number": int((~mrr["_attempt_number"].between(1, 5)).sum()),
    "duplicate attempt keys (extra rows)": int(mrr.duplicated(["_id", "_year", "module_code", "attempt_number"]).sum()),
    "result label not PASS/FAIL": int((~mrr["module_result"].isin(["PASS", "FAIL"])).sum()),
}
issues_before_module = module_checks
pd.Series(module_checks, name="rows affected (raw)").to_frame()

# %% [markdown]
# ## 9. Invalid values and contradictions
# List every row with an out-of-range value or a cross-field contradiction.

# %%
P = pd.DataFrame({c: syr_raw[c].map(lambda v: parse_number(v)[0]) for c in NUMERIC_YEARLY})
contradictions = pd.DataFrame({
    "raw_id": syr_raw.raw_id,
    "reg_ne_pass_plus_fail": (P.registered_modules != P.passed_modules + P.failed_modules) & P[["registered_modules", "passed_modules", "failed_modules"]].notna().all(axis=1),
    "earned_gt_registered_credits": P.earned_credits > P.registered_credits,
    "annual_inconsistent": ((P.semester_1_avg + P.semester_2_avg) / 2 - P.annual_avg).abs() > 1,
    "out_of_range_avg_or_attendance": ((P[["semester_1_avg", "semester_2_avg", "annual_avg", "attendance"]] < 0) | (P[["semester_1_avg", "semester_2_avg", "annual_avg", "attendance"]] > 100)).any(axis=1),
    "impossible_age": (P.age < 15) | (P.age > 80),
    "negative_previous_repeats": P.previous_repeats < 0,
})
flagged = contradictions[contradictions.drop(columns="raw_id").any(axis=1)]
syr_raw.loc[syr_raw.raw_id.isin(flagged.raw_id), ["raw_id", "student_id", "semester_1_avg", "semester_2_avg", "annual_avg",
    "registered_modules", "passed_modules", "failed_modules", "registered_credits", "earned_credits", "attendance", "age",
    "previous_repeats", "notes"]].merge(flagged, on="raw_id")

# %% [markdown]
# ## 10. Clean the data
# Each rule is logged. Anything that cannot be repaired with evidence is quarantined, and no label is invented.
# - Placeholders (`N/A`, `?`, `-`, blank) become missing; IDs, years, programmes and levels are standardised.
# - Unreadable or out-of-range numbers become missing and are flagged (imputed later, inside training folds only).
# - Bad IDs, unknown labels and contradictory totals go to quarantine.

# %%
cleaning_log = []
quarantine = []

def log(rule, raw_id, column, before, after, note):
    cleaning_log.append({"rule": rule, "source_table": "student_year_raw", "raw_id": int(raw_id), "column": column,
                         "value_before": None if before is None else str(before), "value_after": None if after is None else str(after), "note": note})

def to_quarantine(row, reasons, table="student_year_raw"):
    quarantine.append({"source_table": table, "raw_id": int(row["raw_id"]), "student_id_raw": row.get("student_id"),
                       "academic_year_raw": row.get("academic_year"), "reason_codes": ";".join(r[0] for r in reasons),
                       "details": " | ".join(r[1] for r in reasons)})

PROGRAMME_MAP = {"information technology": "Information Technology", "it": "Information Technology",
                 "info tech": "Information Technology", "infomation technology": "Information Technology",
                 "software engineering": "Software Engineering", "civil engineering": "Civil Engineering",
                 "electrical engineering": "Electrical Engineering", "mechanical engineering": "Mechanical Engineering"}
LEVEL_MAP = {"5": 5, "6": 6, "7": 7, "l5": 5, "l6": 6, "l7": 7, "level 5": 5, "level 6": 6, "level 7": 7,
             "five": 5, "six": 6, "seven": 7}
LABEL_MAP = {"promoted": "PROMOTED", "promote": "PROMOTED", "repeat": "REPEAT", "review": "REVIEW"}
GENDER_MAP = {"f": "F", "female": "F", "m": "M", "male": "M"}
RANGES = {"semester_1_avg": (0, 100), "semester_2_avg": (0, 100), "annual_avg": (0, 100), "attendance": (0, 100),
          "registered_modules": (1, 20), "passed_modules": (0, 20), "failed_modules": (0, 20),
          "registered_credits": (1, 240), "earned_credits": (0, 240), "core_modules_failed": (0, 20),
          "reassessment_modules": (0, 20), "previous_repeats": (0, 10)}
ACADEMIC_NUMERIC = list(RANGES)
module_ids = set(mrr["_id"].dropna())

clean_rows = []
yearly_ids_raw = syr_raw["_id"].tolist()
for _, row in syr_raw.iterrows():
    r = {"raw_id": int(row.raw_id), "source_system": row.source_system, "ingestion_batch": row.ingestion_batch}
    reasons, flags = [], []

    # C2/C3 identifiers
    sid = norm_id(row.student_id)
    if sid and sid != row.student_id:
        log("C2", row.raw_id, "student_id", row.student_id, sid, "trimmed/upper-cased")
    if sid and re.fullmatch(r"0+\d{2}RP\d{5}", sid):
        candidate = sid.lstrip("0")
        if candidate not in yearly_ids_raw and candidate in module_ids:
            log("C2", row.raw_id, "student_id", sid, candidate, "leading zeros removed; repaired ID unused and has module rows")
            sid = candidate
    if not sid:
        reasons.append(("C3_MISSING_ID", "student_id missing"))
    elif not re.fullmatch(r"\d{2}RP\d{5}", sid):
        reasons.append(("C3_MALFORMED_ID", f"student_id '{sid}' does not match NNRPNNNNN"))
    r["student_id"] = sid

    # C4 academic year
    year = norm_year(row.academic_year)
    if year and re.fullmatch(r"\d{4}/\d{4}", year) and int(year[5:]) != int(year[:4]) + 1:
        dec = str(row.decision_recorded_at or "")
        a, b = sorted([int(year[:4]), int(year[5:])])
        if b == a + 1 and dec.startswith(str(b)):
            log("C4", row.raw_id, "academic_year", row.academic_year, f"{a}/{b}", "reversed year repaired; decision date inside corrected year")
            year = f"{a}/{b}"
        else:
            reasons.append(("C4_INVALID_YEAR", f"academic_year '{row.academic_year}' invalid"))
    elif year != row.academic_year:
        log("C4", row.raw_id, "academic_year", row.academic_year, year, "standardised format")
    if not year:
        reasons.append(("C4_MISSING_YEAR", "academic_year missing"))
    r["academic_year"] = year

    # C5 categories
    prog = None if missing_kind(row.programme) else PROGRAMME_MAP.get(str(row.programme).strip().casefold())
    if prog is None:
        reasons.append(("C5_UNKNOWN_PROGRAMME", f"programme '{row.programme}' not mappable"))
    elif prog != row.programme:
        log("C5", row.raw_id, "programme", row.programme, prog, "mapped to approved programme dictionary")
    r["programme"] = prog
    lvl = None if missing_kind(row.level) else LEVEL_MAP.get(str(row.level).strip().casefold())
    if lvl is None:
        reasons.append(("C5_UNKNOWN_LEVEL", f"level '{row.level}' not mappable"))
    elif str(lvl) != str(row.level):
        log("C5", row.raw_id, "level", row.level, lvl, "standardised level")
    r["level"] = lvl
    g = None if missing_kind(row.gender) else GENDER_MAP.get(str(row.gender).strip().casefold(), "Other/Unknown")
    r["gender_for_fairness_only"] = g or "Other/Unknown"

    # C6/C7 numerics
    raw_parsed = {}
    for c in ACADEMIC_NUMERIC:
        val, issue = parse_number(row[c])
        raw_parsed[c] = val
        lo, hi = RANGES[c]
        if issue in ("non_numeric_text", "letter_O_instead_of_zero"):
            log("C7", row.raw_id, c, row[c], None, f"{issue}: set missing, flagged")
            flags.append(f"{c}:{issue}")
        elif issue == "missing":
            flags.append(f"{c}:missing")
        elif issue:
            log("C6", row.raw_id, c, row[c], val, f"parsed {issue}")
        if not np.isnan(val) and not (lo <= val <= hi):
            log("C7", row.raw_id, c, row[c], None, f"outside valid range [{lo}, {hi}]: set missing, flagged")
            flags.append(f"{c}:out_of_range")
            val = np.nan
        r[c] = val

    # C8 annual average recomputation
    s1, s2, an = r["semester_1_avg"], r["semester_2_avg"], r["annual_avg"]
    if not np.isnan(s1) and not np.isnan(s2):
        mean = round((s1 + s2) / 2, 2)
        if np.isnan(an) or abs(mean - an) > 1:
            log("C8", row.raw_id, "annual_avg", row.annual_avg, mean, "recomputed from valid semester averages")
            flags.append("annual_avg:recomputed")
            r["annual_avg"] = mean

    # C11/C12 labels
    lab = None if missing_kind(row.promotion_decision) else LABEL_MAP.get(str(row.promotion_decision).strip().casefold())
    if lab is None:
        reasons.append(("C12_NO_VALID_LABEL", f"label '{row.promotion_decision}' is missing or not an allowed promotion label"))
    elif lab != row.promotion_decision:
        log("C11", row.raw_id, "promotion_decision", row.promotion_decision, lab, "normalised label spelling/case")
    r["promotion_decision"] = lab

    # C13 contradictory totals (checked on the parsed source values, before range nulling)
    q = raw_parsed
    counts3 = [q["registered_modules"], q["passed_modules"], q["failed_modules"]]
    if all(not np.isnan(v) for v in counts3):
        if min(counts3) < 0:
            reasons.append(("C13_IMPOSSIBLE_COUNT", f"negative module count {counts3}"))
        elif q["registered_modules"] != q["passed_modules"] + q["failed_modules"]:
            reasons.append(("C13_MODULE_TOTALS", f"registered {q['registered_modules']:.0f} != passed {q['passed_modules']:.0f} + failed {q['failed_modules']:.0f}"))
    if not np.isnan(q["earned_credits"]) and not np.isnan(q["registered_credits"]) and q["earned_credits"] > q["registered_credits"]:
        reasons.append(("C13_CREDIT_TOTALS", "earned credits > registered credits"))

    # C14 date flags (not model inputs)
    adm = pd.to_datetime(row.admission_date, format="%Y-%m-%d", errors="coerce")
    dec = pd.to_datetime(row.decision_recorded_at, format="%Y-%m-%d", errors="coerce")
    if pd.isna(adm):
        flags.append("admission_date:invalid_format")
    elif year and re.fullmatch(r"\d{4}/\d{4}", year) and adm > pd.Timestamp(f"{year[:4]}-12-31"):
        flags.append("admission_date:after_year_start")
    if pd.notna(dec) and year and re.fullmatch(r"\d{4}/\d{4}", year) and dec < pd.Timestamp(f"{year[5:]}-06-01"):
        flags.append("decision_date:before_final_assessments")

    r["quality_flags"] = ";".join(flags)
    r["_reasons"] = reasons
    clean_rows.append(r)

stage = pd.DataFrame(clean_rows)
print("rows processed:", len(stage), "| log entries:", len(cleaning_log))

# %%
# C9/C10 duplicates (after identifiers are normalised)
stage["_key"] = list(zip(stage.student_id, stage.academic_year))
keep = pd.Series(True, index=stage.index)
for key, grp in stage[stage.student_id.notna()].groupby("_key"):
    if len(grp) < 2:
        continue
    raw_grp = syr_raw.set_index("raw_id").loc[grp.raw_id, compare_cols].astype(str).apply(lambda s: s.str.strip())
    if (raw_grp.nunique() == 1).all():
        for idx in grp.index[1:]:
            keep[idx] = False
            log("C9", stage.at[idx, "raw_id"], "*", "duplicate", None, f"exact duplicate of raw_id {grp.raw_id.iloc[0]} removed")
    else:
        consistent = grp[~grp.quality_flags.str.contains("annual_avg:recomputed", na=False)]
        raw_annual = syr_raw.set_index("raw_id").loc[grp.raw_id, "annual_avg"]
        if len(consistent) == 1:
            for idx in grp.index.difference(consistent.index):
                keep[idx] = False
                to_quarantine(syr_raw[syr_raw.raw_id == stage.at[idx, "raw_id"]].iloc[0],
                              [("C10_CONFLICTING_DUPLICATE", f"conflicts with raw_id {consistent.raw_id.iloc[0]}; its annual average {raw_annual.loc[stage.at[idx, 'raw_id']]} disagrees with its semester averages")])
        else:
            for idx in grp.index:
                keep[idx] = False
                to_quarantine(syr_raw[syr_raw.raw_id == stage.at[idx, "raw_id"]].iloc[0],
                              [("C10_CONFLICTING_DUPLICATE", "conflicting duplicates with no evidence to choose")])
dup_removed = stage[~keep]
stage = stage[keep]
# Blank-ID duplicates are handled by C3 (identity missing).

# Quarantine rows with blocking reasons
for _, r in stage[stage._reasons.map(len) > 0].iterrows():
    to_quarantine(syr_raw[syr_raw.raw_id == r.raw_id].iloc[0], r._reasons)
student_year_clean = stage[stage._reasons.map(len) == 0].drop(columns=["_reasons", "_key"]).reset_index(drop=True)
quarantine_df = pd.DataFrame(quarantine).sort_values("raw_id").reset_index(drop=True)
cleaning_log_df = pd.DataFrame(cleaning_log)

print(f"raw rows               : {len(syr_raw)}")
print(f"exact duplicates removed: {(cleaning_log_df.rule == 'C9').sum()}")
print(f"quarantined rows       : {len(quarantine_df)}")
print(f"clean labelled rows    : {len(student_year_clean)}")
assert len(syr_raw) == len(student_year_clean) + len(quarantine_df) + (cleaning_log_df.rule == "C9").sum(), "row accounting mismatch"
quarantine_df

# %%
cleaning_log_df.groupby(["rule", "note"]).size().rename("rows").reset_index()

# %%
# Module table cleaning: same principles. Module rows are used for cross-checks and EDA only,
# because they cover just 3 of the 10 registered modules per student.
mod_q, mod_clean = [], []
seen = set()
for _, m in mrr.iterrows():
    reasons = []
    sid = m["_id"] if isinstance(m["_id"], str) else None
    if sid and re.fullmatch(r"0+\d{2}RP\d{5}", sid):
        sid = sid.lstrip("0")
    if not sid or not re.fullmatch(r"\d{2}RP\d{5}", sid):
        reasons.append(("M_BAD_ID", "missing or malformed student_id"))
    elif sid not in set(student_year_clean.student_id):
        reasons.append(("M_ORPHAN_OR_QUARANTINED_STUDENT", "student not in clean yearly table"))
    code = None if missing_kind(m.module_code) else str(m.module_code).strip().upper()
    if not code:
        reasons.append(("M_MISSING_CODE", "module_code missing"))
    cat, exam, fin = m["_cat_score"], m["_exam_score"], m["_final_score"]
    if np.isnan(cat) or not 0 <= cat <= 40:
        reasons.append(("M_CAT_INVALID", f"CAT '{m.cat_score}' missing or outside 0-40"))
    if np.isnan(exam) or not 0 <= exam <= 60:
        reasons.append(("M_EXAM_INVALID", f"exam '{m.exam_score}' missing or outside 0-60"))
    if not np.isnan(cat) and not np.isnan(exam) and 0 <= cat <= 40 and 0 <= exam <= 60:
        if np.isnan(fin):
            fin = round(cat + exam, 1)  # final is a deterministic function of valid CAT + exam
        elif abs(cat + exam - fin) > 0.5:
            reasons.append(("M_FINAL_MISMATCH", f"final {m.final_score} != CAT + exam {cat + exam:.1f}"))
    if np.isnan(m["_credits"]) or not 1 <= m["_credits"] <= 60:
        reasons.append(("M_CREDITS_INVALID", f"credits '{m.credits}' invalid"))
    if np.isnan(m["_attempt_number"]) or not 1 <= m["_attempt_number"] <= 5:
        reasons.append(("M_ATTEMPT_INVALID", f"attempt '{m.attempt_number}' invalid"))
    result = {"PASS": "PASS", "PASSED": "PASS", "P": "PASS", "FAIL": "FAIL"}.get(str(m.module_result).strip().upper())
    if result is None:
        reasons.append(("M_RESULT_INVALID", f"result '{m.module_result}' invalid"))
    elif not np.isnan(fin) and not reasons and (result == "PASS") != (fin >= 50):
        reasons.append(("M_RESULT_CONFLICT", f"result {result} conflicts with final {fin} (pass mark 50 in this dataset)"))
    key = (sid, m["_year"], code, m["_attempt_number"])
    if not reasons and key in seen:
        reasons.append(("M_DUPLICATE_ATTEMPT", "duplicate attempt key"))
    if reasons:
        mod_q.append({"source_table": "module_result_raw", "raw_id": int(m.raw_id), "student_id_raw": m.student_id,
                      "academic_year_raw": m.academic_year, "reason_codes": ";".join(x[0] for x in reasons),
                      "details": " | ".join(x[1] for x in reasons)})
    else:
        seen.add(key)
        mod_clean.append({"raw_id": int(m.raw_id), "student_id": sid, "academic_year": m["_year"], "module_code": code,
                          "module_name": str(m.module_name).strip(), "attempt_number": int(m["_attempt_number"]),
                          "cat_score": cat, "exam_score": exam, "final_score": fin, "credits": int(m["_credits"]),
                          "module_result": result})
module_result_clean = pd.DataFrame(mod_clean)
quarantine_df = pd.concat([quarantine_df, pd.DataFrame(mod_q)], ignore_index=True)
print("module rows raw:", len(mrr), "| clean:", len(module_result_clean), "| quarantined:", len(mod_q))
pd.DataFrame(mod_q)["reason_codes"].str.split(";").explode().value_counts().rename("module rows").to_frame()

# %% [markdown]
# ## 11. Before and after cleaning

# %%
clean_for_profile = student_year_clean.copy()
for c in ["level"]:
    clean_for_profile[c] = clean_for_profile[c].astype(int).astype(str)
for c in NUMERIC_YEARLY:
    if c not in clean_for_profile:
        clean_for_profile[c] = np.nan
clean_for_profile = clean_for_profile.astype({c: object for c in NUMERIC_YEARLY})
for c in NUMERIC_YEARLY:
    clean_for_profile[c] = clean_for_profile[c].map(lambda v: None if pd.isna(v) else repr(float(v)))
issues_after_yearly = profile_yearly(clean_for_profile)
quality_compare = pd.DataFrame({"raw": issues_before_yearly, "clean": issues_after_yearly})
quality_compare.loc["rows"] = [len(syr_raw), len(student_year_clean)]
quality_compare

# %% [markdown]
# Values left missing here could not be repaired with evidence. They are flagged and imputed only inside training folds.

# %%
fig, axes = plt.subplots(1, 2, figsize=(15, 4))
quality_compare.drop(index="rows").plot.barh(ax=axes[0], color=["#c44e52", "#55a868"])
axes[0].set_title("Quality issues: raw vs clean (rows affected)")
miss_after = student_year_clean[ACADEMIC_NUMERIC].isna().sum()
miss_before = miss_yearly_raw.set_index("column")["total_missing_like"].reindex(ACADEMIC_NUMERIC).fillna(0)
pd.DataFrame({"raw missing-like": miss_before, "clean missing (flagged)": miss_after}).plot.bar(ax=axes[1])
axes[1].set_title("Missing values per academic column")
plt.tight_layout(); plt.show()

# %%
issue_register = []
for k in issues_before_yearly:
    issue_register.append({"table": "student_year_raw", "issue": k, "rows_before": issues_before_yearly[k], "rows_after_in_clean": issues_after_yearly[k]})
for k, v in issues_before_module.items():
    issue_register.append({"table": "module_result_raw", "issue": k, "rows_before": v, "rows_after_in_clean": 0})
issue_register = pd.DataFrame(issue_register)
issue_register["treatment"] = issue_register["issue"].map({
    "missing or malformed student_id": "C2 repair with evidence / C3 quarantine",
    "ids with whitespace/case problems": "C2 trim and upper-case",
    "duplicate student-year keys (extra rows)": "C9 exact duplicates removed / C10 conflict resolved by evidence",
    "non-standard or invalid academic_year": "C4 standardised / repaired with decision-date evidence",
    "programme not in approved dictionary": "C5 mapped",
    "level not 5/6/7 digit": "C5 mapped",
    "missing-like academic values": "C1 normalised; imputed inside training folds with flags",
    "unparseable numeric text": "C7 set missing + flagged",
    "formatted numbers (%, comma, e-notation)": "C6 parsed",
    "averages/attendance outside 0-100": "C7 set missing + flagged",
    "negative counts": "C7 set missing + flagged",
    "registered != passed + failed": "C13 quarantined",
    "earned credits > registered credits": "C13 quarantined",
    "annual avg inconsistent with semesters (>1 pt)": "C8 recomputed from semesters",
    "label not exactly PROMOTED/REPEAT/REVIEW": "C11 normalised / C12 quarantined",
}).fillna("Module rows quarantined or repaired (see quarantine_records)")
issue_register

# %% [markdown]
# ### Save the derived tables
# Only derived tables are written. Raw tables are not touched.

# %%
derived = {
    "student_year_clean": student_year_clean,
    "module_result_clean": module_result_clean,
    "quarantine_records": quarantine_df,
    "cleaning_log": cleaning_log_df,
    "quality_issue_register": issue_register,
}
for name, frame in derived.items():
    assert name not in RAW_TABLES
    frame.to_sql(name, engine, if_exists="replace", index=False)
    print(f"wrote {name:24s} {len(frame):5d} rows")

# %% [markdown]
# ### Cleaning outputs as files and the quarantine report
# The same derived tables are written as CSV files in `training/outputs/` so they can be opened without MySQL.
# They are reports only: the web app never reads them. `quarantine_report.md` explains each quarantined record.

# %%
OUTPUT_DIR = TRAINING_DIR / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)
for name, frame in derived.items():
    frame.to_csv(OUTPUT_DIR / f"{name}.csv", index=False)

REASON_TEXT = {
    "C3_MISSING_ID": "student_id missing; the row cannot be linked to a student",
    "C3_MALFORMED_ID": "student_id malformed and no evidence to repair it",
    "C10_CONFLICTING_DUPLICATE": "two rows for one student-year disagree and no evidence picks one",
    "C12_NO_VALID_LABEL": "promotion label missing or unknown; a label is never invented",
    "C13_CREDIT_TOTALS": "earned credits greater than registered credits",
    "C13_IMPOSSIBLE_COUNT": "module counts are impossible",
    "C13_MODULE_TOTALS": "registered modules are not passed + failed",
    "M_ORPHAN_OR_QUARANTINED_STUDENT": "module row has no clean student-year to belong to",
    "M_FINAL_MISMATCH": "final score is not CAT + exam",
    "M_CAT_INVALID": "CAT missing or outside 0-40",
    "M_EXAM_INVALID": "exam missing or outside 0-60",
    "M_CREDITS_INVALID": "credits missing or invalid",
    "M_ATTEMPT_INVALID": "attempt number invalid",
    "M_DUPLICATE_ATTEMPT": "same module attempt recorded twice",
    "M_BAD_ID": "student_id cannot be read",
    "M_MISSING_CODE": "module code missing",
    "M_RESULT_CONFLICT": "PASS/FAIL contradicts the final score",
    "M_RESULT_INVALID": "PASS/FAIL value unknown",
}
q_counts = (quarantine_df.assign(code=quarantine_df["reason_codes"].str.split(";")).explode("code")
            .groupby(["source_table", "code"]).size().rename("records").reset_index())
q_counts["meaning"] = q_counts["code"].map(REASON_TEXT).fillna("see details column")
lines = ["# Quarantine report", "",
         f"Generated by the notebook on {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from `{TRAIN_DB}`.", "",
         f"- Raw student-year rows: {len(syr_raw)}; clean: {len(student_year_clean)}; "
         f"quarantined: {(quarantine_df.source_table == 'student_year_raw').sum()}; exact duplicates removed: {(cleaning_log_df.rule == 'C9').sum()}.",
         f"- Raw module rows: {len(mrr)}; clean: {len(module_result_clean)}; quarantined: {(quarantine_df.source_table == 'module_result_raw').sum()}.",
         "- Quarantined rows are kept in `quarantine_records` with their raw_id, so each one can be traced to the untouched raw table.",
         "- They are left out of training. They are not repaired, and no label or mark is invented for them.", "",
         "| Source table | Reason code | Records | Meaning |", "|---|---|---|---|"]
lines += [f"| {r.source_table} | {r.code} | {r.records} | {r.meaning} |" for r in q_counts.itertuples()]
lines += ["", "Each record, with its details, is in `quarantine_records.csv`. Every repair is in `cleaning_log.csv`."]
(OUTPUT_DIR / "quarantine_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Files in training/outputs:", sorted(p.name for p in OUTPUT_DIR.iterdir()))
q_counts

# %% [markdown]
# ## 12. Features
# Seven academic features: pass rate, fail rate, credit completion, credit shortfall, semester change,
# reassessment rate and core failure. Names, IDs, age, gender, fees, dates and the label are excluded.
# The same code (`promotion_ml/features.py`) runs inside the saved pipeline.

# %%
import inspect as _inspect
print(_inspect.getsource(promotion_ml.features.engineer_features))

# %%
data = student_year_clean.copy()
X_all = data[MODEL_INPUT_COLUMNS]
y_all = data["promotion_decision"]
groups_all = data["student_id"]
eng_view = AcademicFeatureEngineer().fit(X_all).transform(X_all)
eng_view[ENGINEERED_FEATURES].describe().T.round(3)

# %%
fig, axes = plt.subplots(1, 3, figsize=(17, 4))
y_all.value_counts().reindex(CLASS_LABELS).plot.bar(ax=axes[0], color=["#55a868", "#c44e52", "#dd8452"])
axes[0].set_title("Clean label distribution (class imbalance)")
sns.boxplot(x=y_all, y=eng_view["annual_avg"], order=CLASS_LABELS, ax=axes[1]); axes[1].set_title("Annual average by label")
sns.boxplot(x=y_all, y=eng_view["credit_completion_rate"], order=CLASS_LABELS, ax=axes[2]); axes[2].set_title("Credit completion by label")
plt.tight_layout(); plt.show()
print((y_all.value_counts(normalize=True) * 100).round(1).astype(str) + "%")

# %%
plt.figure(figsize=(11, 8))
corr = eng_view.drop(columns="programme").corr()
sns.heatmap(corr, cmap="vlag", center=0, annot=False)
plt.title("Correlation between model inputs and engineered features"); plt.show()

# %% [markdown]
# ## 13. Split strategy
# Student-grouped, stratified folds keep each student in one split. One fold (~20%) is held out until section 19;
# tuning uses 5-fold grouped CV on the rest. The brief asks for a temporal test "where feasible"; the cell below
# shows the rows per academic year and decides whether that is feasible. Per-year results are reported in section 20.

# %%
year_table = pd.crosstab(data["academic_year"], data["promotion_decision"]).reindex(columns=CLASS_LABELS, fill_value=0)
year_table["rows"] = year_table.sum(axis=1)
print("Students appearing in more than one year:", int((data.groupby("student_id").size() > 1).sum()))
display(year_table)
# A temporal test (train on earlier years, test on later ones) is only meaningful if the earlier year
# has enough rows of every class. Here it does not, so grouped stratified folds are used instead.
earliest = year_table.index.min()
TEMPORAL_FEASIBLE = bool(year_table.loc[earliest, CLASS_LABELS].min() >= 5 and year_table.loc[earliest, "rows"] >= 50)
print(f"Temporal split feasible: {TEMPORAL_FEASIBLE} (earliest year {earliest} has "
      f"{int(year_table.loc[earliest, 'rows'])} rows, {int(year_table.loc[earliest, 'REPEAT'])} REPEAT).")
outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
train_idx, test_idx = next(outer.split(X_all, y_all, groups_all))
X_train, X_test = X_all.iloc[train_idx], X_all.iloc[test_idx]
y_train, y_test = y_all.iloc[train_idx], y_all.iloc[test_idx]
g_train, g_test = groups_all.iloc[train_idx], groups_all.iloc[test_idx]
assert set(g_train).isdisjoint(set(g_test)), "a student appears in both train and test"
split_summary = pd.DataFrame({"train": y_train.value_counts(), "test": y_test.value_counts()}).reindex(CLASS_LABELS)
split_summary.loc["TOTAL"] = split_summary.sum()
split_summary

# %%
numeric_cols = BASE_NUMERIC_FEATURES + ENGINEERED_FEATURES

def make_preprocessor(scale=True):
    num_steps = [("impute", SimpleImputer(strategy="median", add_indicator=True))]
    if scale:
        num_steps.append(("scale", StandardScaler()))
    return Pipeline([
        ("features", AcademicFeatureEngineer()),
        ("columns", ColumnTransformer([
            ("num", Pipeline(num_steps), numeric_cols),
            ("cat", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                              ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), ["programme"]),
        ], verbose_feature_names_out=False)),
    ])

def make_pipeline(clf, scale=True):
    return Pipeline([("preprocess", make_preprocessor(scale)), ("model", clf)])

inner_cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
SCORING = {"f1_macro": "f1_macro", "balanced_accuracy": "balanced_accuracy", "accuracy": "accuracy"}

# %% [markdown]
# ## 14. Baseline
# A majority-class baseline shows why macro-F1, not accuracy, leads the evaluation.

# %%
from sklearn.model_selection import cross_validate
baselines = {"Baseline: most frequent": DummyClassifier(strategy="most_frequent"),
             "Baseline: stratified random": DummyClassifier(strategy="stratified", random_state=RANDOM_STATE)}
rows = []
for name, clf in baselines.items():
    cv = cross_validate(make_pipeline(clf), X_train, y_train, groups=g_train, cv=inner_cv, scoring=SCORING, return_train_score=True)
    rows.append({"model": name, "best_params": "-", "cv_f1_macro": cv["test_f1_macro"].mean(), "cv_f1_macro_std": cv["test_f1_macro"].std(),
                 "train_f1_macro": cv["train_f1_macro"].mean(), "cv_balanced_accuracy": cv["test_balanced_accuracy"].mean(),
                 "cv_accuracy": cv["test_accuracy"].mean()})
baseline_results = pd.DataFrame(rows)
baseline_results.round(3)

# %% [markdown]
# ## 15. Train and compare five classifiers
# Logistic Regression, Random Forest, Extra Trees, HistGradientBoosting and SVM (RBF).
#
# ## 16. Tune with cross-validation
# `GridSearchCV` on grouped 5-fold CV, scored by macro-F1.

# %%
candidates = {
    "Logistic Regression": (LogisticRegression(max_iter=5000, class_weight="balanced"),
                            {"model__C": [0.01, 0.1, 1, 10]}, True),
    "Random Forest": (RandomForestClassifier(n_estimators=300, class_weight="balanced", random_state=RANDOM_STATE, n_jobs=1),
                      {"model__max_depth": [3, 5, 8, None], "model__min_samples_leaf": [1, 3, 5]}, False),
    "Extra Trees": (ExtraTreesClassifier(n_estimators=300, class_weight="balanced", random_state=RANDOM_STATE, n_jobs=1),
                    {"model__max_depth": [3, 5, 8, None], "model__min_samples_leaf": [1, 3, 5]}, False),
    "HistGradientBoosting": (HistGradientBoostingClassifier(class_weight="balanced", random_state=RANDOM_STATE, early_stopping=False),
                             {"model__learning_rate": [0.05, 0.1], "model__max_depth": [2, 3, None],
                              "model__l2_regularization": [0.0, 1.0], "model__max_iter": [100, 200]}, False),
    "SVM (RBF)": (SVC(kernel="rbf", probability=True, class_weight="balanced", random_state=RANDOM_STATE),
                  {"model__C": [0.1, 1, 10], "model__gamma": ["scale", 0.05]}, True),
}
searches, rows = {}, []
for name, (clf, grid, scale) in candidates.items():
    gs = GridSearchCV(make_pipeline(clf, scale), grid, scoring=SCORING, refit="f1_macro", cv=inner_cv,
                      return_train_score=True, n_jobs=-1)
    gs.fit(X_train, y_train, groups=g_train)
    searches[name] = gs
    i = gs.best_index_
    cvr = gs.cv_results_
    rows.append({"model": name, "best_params": {k.replace("model__", ""): v for k, v in gs.best_params_.items()},
                 "cv_f1_macro": cvr["mean_test_f1_macro"][i], "cv_f1_macro_std": cvr["std_test_f1_macro"][i],
                 "train_f1_macro": cvr["mean_train_f1_macro"][i], "cv_balanced_accuracy": cvr["mean_test_balanced_accuracy"][i],
                 "cv_accuracy": cvr["mean_test_accuracy"][i]})
    print(f"{name:22s} CV macro-F1 = {cvr['mean_test_f1_macro'][i]:.3f} ± {cvr['std_test_f1_macro'][i]:.3f}")
comparison = pd.concat([baseline_results, pd.DataFrame(rows)], ignore_index=True)
comparison["train_minus_cv_gap"] = comparison["train_f1_macro"] - comparison["cv_f1_macro"]
comparison.sort_values("cv_f1_macro", ascending=False).round(3)

# %%
fig, ax = plt.subplots(figsize=(10, 4.5))
plot_df = comparison.set_index("model")[["train_f1_macro", "cv_f1_macro", "cv_balanced_accuracy"]].sort_values("cv_f1_macro")
plot_df.plot.barh(ax=ax, xerr={"cv_f1_macro": comparison.set_index("model").loc[plot_df.index, "cv_f1_macro_std"]})
ax.set_title("Model comparison on grouped 5-fold CV (training set only)"); ax.set_xlim(0, 1.05)
plt.tight_layout(); plt.show()

# %% [markdown]
# ## 17. Overfitting check
# Train vs CV gap, a depth validation curve and a learning curve.

# %%
depths = [1, 2, 3, 4, 5, 6, 8, 10, 15]
rf_best = clone(searches["Random Forest"].best_estimator_)
tr, va = validation_curve(rf_best, X_train, y_train, groups=g_train, param_name="model__max_depth", param_range=depths,
                          cv=inner_cv, scoring="f1_macro", n_jobs=-1)
plt.figure(figsize=(8, 4))
plt.plot(depths, tr.mean(1), "o-", label="train macro-F1"); plt.plot(depths, va.mean(1), "o-", label="CV macro-F1")
plt.fill_between(depths, va.mean(1) - va.std(1), va.mean(1) + va.std(1), alpha=.2)
plt.xlabel("Random Forest max_depth"); plt.ylabel("macro-F1"); plt.title("Validation curve: tree depth"); plt.legend(); plt.show()

# %% [markdown]
# ## 18. Select the final model
# Best mean CV macro-F1; the simpler model wins a tie within one standard deviation.

# %%
ranked = comparison[~comparison.model.str.startswith("Baseline")].sort_values("cv_f1_macro", ascending=False).reset_index(drop=True)
best, runner = ranked.iloc[0], ranked.iloc[1]
SIMPLICITY = {"Logistic Regression": 1, "SVM (RBF)": 2, "Random Forest": 3, "Extra Trees": 3, "HistGradientBoosting": 4}
selected_name = best.model
if (best.cv_f1_macro - runner.cv_f1_macro) < best.cv_f1_macro_std and SIMPLICITY[runner.model] < SIMPLICITY[best.model]:
    selected_name = runner.model
final_search = searches[selected_name]
final_pipeline = final_search.best_estimator_
print("Selected model :", selected_name)
print("Parameters     :", final_search.best_params_)
print(f"CV macro-F1    : {final_search.best_score_:.3f}")

# %%
sizes, tr_s, va_s = learning_curve(clone(final_pipeline), X_train, y_train, groups=g_train, cv=inner_cv,
                                   scoring="f1_macro", train_sizes=np.linspace(0.3, 1.0, 6), n_jobs=-1, shuffle=True,
                                   random_state=RANDOM_STATE)
plt.figure(figsize=(8, 4))
plt.plot(sizes, tr_s.mean(1), "o-", label="train"); plt.plot(sizes, va_s.mean(1), "o-", label="CV")
plt.fill_between(sizes, va_s.mean(1) - va_s.std(1), va_s.mean(1) + va_s.std(1), alpha=.2)
plt.xlabel("training rows"); plt.ylabel("macro-F1"); plt.title(f"Learning curve: {selected_name}"); plt.legend(); plt.show()

# %% [markdown]
# ## 19. Hold-out evaluation (run once)

# %%
y_pred = final_pipeline.predict(X_test)
test_metrics = {
    "accuracy": accuracy_score(y_test, y_pred),
    "balanced_accuracy": balanced_accuracy_score(y_test, y_pred),
    "f1_macro": f1_score(y_test, y_pred, average="macro"),
    "f1_weighted": f1_score(y_test, y_pred, average="weighted"),
    "n_test_rows": int(len(y_test)),
}
base_pred = DummyClassifier(strategy="most_frequent").fit(X_train, y_train).predict(X_test)
print(pd.DataFrame({"selected model": test_metrics,
                    "majority baseline": {"accuracy": accuracy_score(y_test, base_pred), "balanced_accuracy": balanced_accuracy_score(y_test, base_pred),
                                          "f1_macro": f1_score(y_test, base_pred, average="macro"), "f1_weighted": f1_score(y_test, base_pred, average="weighted"),
                                          "n_test_rows": len(y_test)}}).round(3))

# %% [markdown]
# ## 20. Confusion matrix and per-class results

# %%
print(classification_report(y_test, y_pred, labels=CLASS_LABELS, digits=3, zero_division=0))
p, r, f, s = precision_recall_fscore_support(y_test, y_pred, labels=CLASS_LABELS, zero_division=0)
per_class = pd.DataFrame({"precision": p, "recall": r, "f1": f, "support": s}, index=CLASS_LABELS)
test_metrics["per_class"] = per_class.round(4).to_dict(orient="index")
cm = confusion_matrix(y_test, y_pred, labels=CLASS_LABELS)
test_metrics["confusion_matrix"] = {"labels": CLASS_LABELS, "matrix": cm.tolist()}
fig, ax = plt.subplots(figsize=(5, 4))
ConfusionMatrixDisplay(cm, display_labels=CLASS_LABELS).plot(ax=ax, cmap="Blues", colorbar=False)
ax.set_title(f"Hold-out confusion matrix: {selected_name}"); plt.show()

# %%
errors = X_test.assign(true=y_test.values, predicted=y_pred, student_id=g_test.values)
errors = errors[errors.true != errors.predicted]
print(f"Misclassified hold-out rows: {len(errors)} of {len(y_test)}")
errors

# %% [markdown]
# ### Errors, fairness and limitations
# Minority classes are small, so their scores move a lot. Gender, age and fees are not inputs; the table below checks errors by group.
# The model is advisory only.

# %%
fair = pd.DataFrame({"true": y_test.values, "pred": y_pred,
                     "gender": data.iloc[test_idx]["gender_for_fairness_only"].values,
                     "programme": data.iloc[test_idx]["programme"].values,
                     "academic_year": data.iloc[test_idx]["academic_year"].values})
def group_metrics(col):
    out = fair.groupby(col).apply(lambda g: pd.Series({"rows": len(g), "accuracy": accuracy_score(g.true, g.pred),
                                                       "macro_f1": f1_score(g.true, g.pred, average="macro", zero_division=0)}),
                                  include_groups=False)
    return out.round(3)
display(group_metrics("gender")); display(group_metrics("programme")); display(group_metrics("academic_year"))

# %%
perm = permutation_importance(final_pipeline, X_train, y_train, scoring="f1_macro", n_repeats=10, random_state=RANDOM_STATE, n_jobs=-1)
imp = pd.Series(perm.importances_mean, index=MODEL_INPUT_COLUMNS).sort_values()
imp.plot.barh(figsize=(8, 5), title="Permutation importance of model inputs (training set, macro-F1 drop)"); plt.show()

# %% [markdown]
# ### Final feature matrix
# Transform every clean row with the fitted preprocessing and confirm zero NaN and zero Inf.

# %%
pre = final_pipeline.named_steps["preprocess"]
matrix = pre.transform(X_all)
feature_names = list(pre.named_steps["columns"].get_feature_names_out())
analysis_matrix = pd.DataFrame(matrix, columns=feature_names)
assert not analysis_matrix.isna().any().any(), "NaN found in analysis-ready matrix"
assert np.isfinite(analysis_matrix.to_numpy(dtype=float)).all(), "Inf found in analysis-ready matrix"
print("Analysis-ready matrix:", analysis_matrix.shape, "| NaN cells:", int(analysis_matrix.isna().sum().sum()),
      "| Inf cells:", int((~np.isfinite(analysis_matrix.to_numpy(dtype=float))).sum()))
flags = X_all[BASE_NUMERIC_FEATURES].isna().astype(int).add_prefix("imputed_flag_")
export = pd.concat([data[["raw_id", "student_id", "academic_year"]].reset_index(drop=True), analysis_matrix,
                    flags.reset_index(drop=True)], axis=1)
export["split"] = "train"; export.loc[test_idx, "split"] = "test"
export["label"] = y_all.values
_ = export.to_sql("analysis_feature_matrix", engine, if_exists="replace", index=False)
export.to_csv(OUTPUT_DIR / "analysis_feature_matrix.csv", index=False)
print("Rows with at least one imputed value:", int(flags.any(axis=1).sum()))
flags.sum()[flags.sum() > 0].rename("records imputed (flagged)").to_frame()

# %% [markdown]
# ## 21. Predict new students
# Four lecturer samples plus four labelled `DEMO-` examples. Missing or invalid inputs return **NOT_SCORED**.

# %%
illustrative = pd.DataFrame([
    {"student_id": "DEMO-005", "programme": "Software Engineering", "level": 7, "semester_1_avg": 48, "semester_2_avg": 55,
     "annual_avg": 51.5, "registered_modules": 10, "passed_modules": 8, "failed_modules": 2, "registered_credits": 120,
     "earned_credits": 96, "attendance": 71, "core_modules_failed": 1, "reassessment_modules": 2, "previous_repeats": 0},
    {"student_id": "DEMO-006", "programme": "Mechanical Engineering", "level": 5, "semester_1_avg": 38, "semester_2_avg": 35,
     "annual_avg": 36.5, "registered_modules": 10, "passed_modules": 4, "failed_modules": 6, "registered_credits": 120,
     "earned_credits": 48, "attendance": 58, "core_modules_failed": 2, "reassessment_modules": 5, "previous_repeats": 1},
    {"student_id": "DEMO-007", "programme": "Electrical Engineering", "level": 6, "semester_1_avg": 82, "semester_2_avg": 86,
     "annual_avg": 84, "registered_modules": 10, "passed_modules": 10, "failed_modules": 0, "registered_credits": 120,
     "earned_credits": 120, "attendance": 95, "core_modules_failed": 0, "reassessment_modules": 0, "previous_repeats": 0},
    {"student_id": "DEMO-008", "programme": "Information Technology", "level": 6, "semester_1_avg": 70, "semester_2_avg": 74,
     "annual_avg": 72, "registered_modules": 10, "passed_modules": 9, "failed_modules": 1, "registered_credits": 120,
     "earned_credits": 108, "attendance": 130, "core_modules_failed": 0, "reassessment_modules": 1, "previous_repeats": 0},
])
new_students = pd.concat([samples_raw.assign(source="lecturer SQL sample"),
                          illustrative.assign(source="illustrative (notebook only)")], ignore_index=True)
new_predictions = predict_frame(final_pipeline, new_students)
new_predictions

# %% [markdown]
# ## 22. NOT_SCORED examples
# Blocked rows; no values were invented.

# %%
new_predictions.loc[new_predictions.status == "NOT_SCORED", ["student_id", "source", "status", "reason", "review_action"]]

# %%
print("Scored new students:", int((new_predictions.status == "SCORED").sum()),
      "| NOT_SCORED:", int((new_predictions.status == "NOT_SCORED").sum()))
assert (new_predictions.status == "SCORED").sum() >= 5
_ = new_predictions.to_sql("new_sample_predictions", engine, if_exists="replace", index=False)
new_predictions.to_csv(OUTPUT_DIR / "new_sample_predictions.csv", index=False)

# %% [markdown]
# ## 23. Save and reload the pipeline
# Save the whole fitted pipeline with metadata and a checksum, then reload and compare predictions.

# %%
MODEL_VERSION = "1.0.0"
model_path = ARTIFACT_DIR / "promotion_pipeline.joblib"
meta_path = ARTIFACT_DIR / "model_metadata.json"
joblib.dump(final_pipeline, model_path)

training_stats = {c: {"min": float(X_train[c].min()), "max": float(X_train[c].max()), "mean": float(X_train[c].mean()),
                      "std": float(X_train[c].std()), "p01": float(X_train[c].quantile(.01)), "p99": float(X_train[c].quantile(.99))}
                  for c in BASE_NUMERIC_FEATURES}
metadata = {
    "metadata_schema": "fa2-promotion-model/1",
    "model_name": "student_promotion_recommender",
    "model_version": MODEL_VERSION,
    "algorithm": selected_name,
    "best_params": {k.replace("model__", ""): (v if not isinstance(v, (np.generic,)) else v.item()) for k, v in final_search.best_params_.items()},
    "class_labels": CLASS_LABELS,
    "feature_schema": {"input_columns": MODEL_INPUT_COLUMNS, "categorical": ["programme"], "numeric": BASE_NUMERIC_FEATURES,
                       "engineered": ENGINEERED_FEATURES, "allowed_programmes": ALLOWED_PROGRAMMES, "allowed_levels": [5, 6, 7]},
    "excluded_inputs": ["student_id", "student_name", "age", "gender", "fees_balance_rwf", "admission_date",
                        "decision_recorded_at", "promotion_decision", "source_system", "ingestion_batch", "notes"],
    "training": {"database": TRAIN_DB, "table": "student_year_clean", "train_rows": int(len(X_train)),
                 "test_rows": int(len(X_test)), "split": "StratifiedGroupKFold(5) by student_id, fold 0 held out",
                 "cv": "StratifiedGroupKFold(5) inside training set", "random_state": RANDOM_STATE,
                 "cv_f1_macro": float(final_search.best_score_), "feature_stats": training_stats},
    "test_metrics": test_metrics,
    "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "library_versions": {"python": platform.python_version(), "scikit_learn": sklearn.__version__,
                         "pandas": pd.__version__, "numpy": np.__version__, "joblib": joblib.__version__},
    "advisory_notice": "Advisory recommendation only. Scores are not calibrated probabilities. "
                       "Registrar confirmation and Administrator approval are required before any decision.",
    "artifact_file": model_path.name,
    "artifact_sha256": promotion_ml.inference.sha256_of(model_path),
}
meta_path.write_text(json.dumps(metadata, indent=2, default=float), encoding="utf-8")
_ = pd.DataFrame(comparison).assign(best_params=lambda d: d.best_params.astype(str)).to_sql("model_comparison_results", engine, if_exists="replace", index=False)
print("Saved:", model_path.name, f"({model_path.stat().st_size/1024:.0f} KB)")
print("SHA-256:", metadata["artifact_sha256"])

# %%
reloaded, reloaded_meta = load_trusted_pipeline(model_path, meta_path)
same_test = np.array_equal(reloaded.predict(X_test), final_pipeline.predict(X_test))
same_proba = np.allclose(reloaded.predict_proba(X_test), final_pipeline.predict_proba(X_test))
reloaded_new = predict_frame(reloaded, new_students)
same_new = reloaded_new[["status", "predicted_label"]].equals(new_predictions[["status", "predicted_label"]])
print("Reloaded hold-out labels identical :", same_test)
print("Reloaded hold-out scores identical :", same_proba)
print("Reloaded new-sample results identical:", same_new)
assert same_test and same_proba and same_new
reload_matrix = reloaded.named_steps["preprocess"].transform(X_all)
assert np.isfinite(reload_matrix).all(), "reloaded pipeline produced NaN/Inf"
print("Reloaded pipeline produces finite inputs for all", len(X_all), "clean rows.")

# %%
# Negative tests: a missing file, a tampered file and an incompatible version are all refused.
import shutil, tempfile
tmp = Path(tempfile.mkdtemp())
checks_refused = []
try:
    load_trusted_pipeline(tmp / "missing.joblib", meta_path)
except ModelArtifactError as e:
    checks_refused.append(("missing model file", str(e)))
tampered = tmp / "tampered.joblib"; shutil.copy(model_path, tampered)
with open(tampered, "ab") as fh:
    fh.write(b"tamper")
tmeta = dict(metadata); tmeta["artifact_file"] = tampered.name
(tmp / "meta.json").write_text(json.dumps(tmeta, default=float))
try:
    load_trusted_pipeline(tampered, tmp / "meta.json")
except ModelArtifactError as e:
    checks_refused.append(("tampered model file", str(e)))
vmeta = dict(metadata); vmeta["model_version"] = "2.0.0"
(tmp / "meta2.json").write_text(json.dumps(vmeta, default=float))
try:
    load_trusted_pipeline(model_path, tmp / "meta2.json")
except ModelArtifactError as e:
    checks_refused.append(("incompatible model version", str(e)))
shutil.rmtree(tmp)
assert len(checks_refused) == 3
pd.DataFrame(checks_refused, columns=["case", "error raised"])

# %% [markdown]
# ## 24. Metadata and conclusions

# %%
raw_checksums_after = table_checksums()
assert raw_checksums_after == raw_checksums_before, "RAW TABLES CHANGED!"
print("Raw tables unchanged (CHECKSUM TABLE before == after):")
print(pd.DataFrame({"before": raw_checksums_before, "after": raw_checksums_after}))
print()
print(json.dumps({k: metadata[k] for k in ["model_version", "algorithm", "best_params", "evaluated_at"]}, indent=2, default=float))
print("Hold-out metrics:", {k: round(v, 3) for k, v in test_metrics.items() if isinstance(v, float)})

# %% [markdown]
# ### Export the training report
# Real results for the web app's model charts (`training_report.json`).

# %%
training_report = {
    "model_version": metadata["model_version"],
    "generated_at": metadata["evaluated_at"],
    "label_distribution_raw": syr_raw["promotion_decision"].fillna("<NULL>").astype(str).str.strip().value_counts().to_dict(),
    "label_distribution_clean": student_year_clean["promotion_decision"].value_counts().to_dict(),
    "rows": {"raw": int(len(syr_raw)), "clean": int(len(student_year_clean)),
             "quarantined_yearly": int((quarantine_df["source_table"] == "student_year_raw").sum()),
             "quarantined_total": int(len(quarantine_df))},
    "data_quality": {str(k): {"raw": int(v["raw"]), "clean": int(v["clean"])}
                     for k, v in quality_compare.drop(index="rows").iterrows()},
    # cv_recall_macro is the mean recall of the three classes, which equals balanced accuracy.
    "model_comparison": [{"model": r.model, "cv_accuracy": float(r.cv_accuracy),
                          "cv_recall_macro": float(r.cv_balanced_accuracy),
                          "cv_f1_macro": float(r.cv_f1_macro), "cv_f1_macro_std": float(r.cv_f1_macro_std),
                          "cv_balanced_accuracy": float(r.cv_balanced_accuracy),
                          "train_f1_macro": float(r.train_f1_macro) if pd.notna(r.train_f1_macro) else None,
                          "selected": r.model == selected_name}
                         for r in comparison.itertuples()],
    "selected_model": selected_name,
    "test_metrics": metadata["test_metrics"],
}
(ARTIFACT_DIR / "training_report.json").write_text(json.dumps(training_report, indent=2, default=float), encoding="utf-8")
print("training_report.json written:", list(training_report))

# %% [markdown]
# ### Conclusions
# - Raw tables unchanged (checksums match); every cleaning step logged; no label invented.
# - Five models compared with grouped CV; the chosen model was tested once on the hold-out set.
# - New students with bad inputs return NOT_SCORED.
# - The model only recommends: the Registrar confirms and the Administrator approves.
# - To retrain: re-run this notebook, export a new version, it replaces the files in `model/`; restart the app (it checks the checksum and version at load).

# %% [markdown]
# ## 25. Requirement checklist (automatic)
# Every row below is re-computed from this run, not typed by hand. A row that fails stops the notebook.

# %%
def _db_names():
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(text("SHOW DATABASES"))]
dep_db = os.getenv("DEPLOY_DB_NAME", "student_promotion_deployment")
with engine.connect() as conn:
    train_tables = [r[0] for r in conn.execute(text("SHOW TABLES"))]
real_models = comparison[~comparison.model.str.startswith("Baseline")]
checks = [
    ("1", "Training DB is student_promotion_lo2_lab", info["db"] == "student_promotion_lo2_lab", info["db"]),
    ("1", "Deployment DB is a different schema", dep_db != TRAIN_DB, f"{dep_db} ({'exists' if dep_db in _db_names() else 'not visible to this user'})"),
    ("1", "No users/passwords table in the training DB", not any(t.lower() in ("users", "accounts_user", "auth_user") for t in train_tables), f"{len(train_tables)} tables"),
    ("1", "Raw tables unchanged (CHECKSUM before = after)", raw_checksums_after == raw_checksums_before, f"{len(RAW_TABLES)} raw tables"),
    ("2.3", "Clean, quarantine and log tables written", all(n in train_tables for n in derived), ", ".join(derived)),
    ("2.3", "Quarantine report and CSV files written", (OUTPUT_DIR / "quarantine_report.md").exists(), f"{len(quarantine_df)} quarantined records"),
    ("2.3", "Every raw yearly row accounted for", len(syr_raw) == len(student_year_clean) + (quarantine_df.source_table == "student_year_raw").sum() + (cleaning_log_df.rule == "C9").sum(), f"{len(syr_raw)} raw rows"),
    ("12", "No row trained without a valid label", student_year_clean.promotion_decision.isin(CLASS_LABELS).all(), "labels never invented"),
    ("2.4", "Analysis matrix has zero NaN and zero Inf", bool(np.isfinite(analysis_matrix.to_numpy(dtype=float)).all()), str(analysis_matrix.shape)),
    ("2.4", "Imputation flags exported per record", any(c.startswith("imputed_flag_") for c in export.columns), f"{int(flags.any(axis=1).sum())} rows flagged"),
    ("2.4", "Imputer is inside the pipeline (fitted on training folds only)", "impute" in str(final_pipeline.named_steps["preprocess"]), "SimpleImputer in Pipeline"),
    ("2.5", "Names, IDs, gender, dates and label are not model inputs", not set(metadata["excluded_inputs"]) & set(MODEL_INPUT_COLUMNS), f"{len(MODEL_INPUT_COLUMNS)} inputs"),
    ("3", "Four or more classifiers compared", len(real_models) >= 4, f"{len(real_models)} models + 2 baselines"),
    ("3", "Students never in both train and test", set(g_train).isdisjoint(set(g_test)), f"{len(X_train)} train / {len(X_test)} test rows"),
    ("3", "Hyperparameters tuned with grouped CV", all(len(s.cv_results_["params"]) > 1 for s in searches.values()), f"{sum(len(s.cv_results_['params']) for s in searches.values())} settings tried"),
    ("3", "Hold-out report has every required metric", all(k in test_metrics for k in ["accuracy", "balanced_accuracy", "f1_macro", "per_class", "confusion_matrix"]), f"macro-F1 {test_metrics['f1_macro']:.3f}"),
    ("3", "At least five new students scored", int((new_predictions.status == "SCORED").sum()) >= 5, f"{int((new_predictions.status == 'SCORED').sum())} scored"),
    ("3", "Invalid new students return NOT_SCORED with a reason", ((new_predictions.status == "NOT_SCORED") & (new_predictions.reason != "")).any(), f"{int((new_predictions.status == 'NOT_SCORED').sum())} blocked"),
    ("3", "Saved pipeline reloads with identical predictions", bool(same_test and same_proba and same_new), model_path.name),
    ("3", "Reloaded pipeline gives finite inputs", bool(np.isfinite(reload_matrix).all()), f"{len(X_all)} rows"),
    ("3", "Missing, tampered and wrong-version files refused", len(checks_refused) == 3, "3 negative tests"),
    ("3", "Metadata has version, schema, algorithm, date and metrics", all(k in metadata for k in ["model_version", "feature_schema", "algorithm", "evaluated_at", "test_metrics"]), metadata["model_version"]),
]
checklist = pd.DataFrame(checks, columns=["brief", "requirement", "passed", "evidence"])
with pd.option_context("display.max_colwidth", 90):
    display(checklist)
assert checklist.passed.all(), "A requirement failed: see the table above"
print(f"All {len(checklist)} checks passed.")

