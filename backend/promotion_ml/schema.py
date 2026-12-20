"""Model input schema: the single source of truth for inputs, ranges and labels."""

# Academic inputs taken from the yearly student record. These are the only
# numeric columns the model may see. Names, IDs, age, gender, fees balance,
# dates, source system and the promotion label are deliberately excluded.
BASE_NUMERIC_FEATURES = [
    "level",
    "semester_1_avg",
    "semester_2_avg",
    "annual_avg",
    "registered_modules",
    "passed_modules",
    "failed_modules",
    "registered_credits",
    "earned_credits",
    "attendance",
    "core_modules_failed",
    "reassessment_modules",
    "previous_repeats",
]

CATEGORICAL_FEATURES = ["programme"]

MODEL_INPUT_COLUMNS = CATEGORICAL_FEATURES + BASE_NUMERIC_FEATURES

# Engineered features computed inside the pipeline (see features.py).
ENGINEERED_FEATURES = [
    "pass_rate",
    "fail_rate",
    "credit_completion_rate",
    "credit_shortfall",
    "semester_change",
    "reassessment_rate",
    "has_core_failure",
]

CLASS_LABELS = ["PROMOTED", "REPEAT", "REVIEW"]

ALLOWED_PROGRAMMES = [
    "Civil Engineering",
    "Electrical Engineering",
    "Information Technology",
    "Mechanical Engineering",
    "Software Engineering",
]

ALLOWED_LEVELS = [5, 6, 7]

# Valid ranges used both for cleaning the historical data and for blocking
# invalid live or new inputs (NOT_SCORED).
PERCENT_FIELDS = ["semester_1_avg", "semester_2_avg", "annual_avg", "attendance"]
COUNT_FIELDS = [
    "registered_modules", "passed_modules", "failed_modules",
    "registered_credits", "earned_credits", "core_modules_failed",
    "reassessment_modules", "previous_repeats",
]
MAX_REGISTERED_MODULES = 20
MAX_CREDITS = 240
ANNUAL_AVG_TOLERANCE = 1.0  # points between annual avg and mean of semesters
