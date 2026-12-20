"""Django settings for the FA2 Student Automatic Promotion deployment.

All secrets and environment-specific values come from environment variables (loaded from a local,
git-ignored `.env` file). The only operational database is the separate MySQL database
`student_promotion_deployment`; the training database is never used here.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

from config.paths import path_from_env

BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
PROJECT_ROOT = BASE_DIR.parent                              # fa2/
load_dotenv(PROJECT_ROOT / ".env")

# The web app never imports the notebook or training code. It loads the exported final model from the
# top-level `model/` folder, and its own runtime package `backend/promotion_ml` holds the feature code the
# saved pipeline needs (the same module the notebook used when it exported the model).
# Relative values in .env are read from PROJECT_ROOT, never from the folder the server was started in.
MODEL_DIR = path_from_env("MODEL_DIR", PROJECT_ROOT / "model", PROJECT_ROOT)


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Missing required environment variable {name}. See .env.example.")
    return value


SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = env("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "accounts",
    "academics",
    "predictions",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.LoginRequiredMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "dashboard.context_processors.navigation",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": env("DEPLOY_DB_NAME", "student_promotion_deployment"),
        "USER": env("DEPLOY_DB_USER", "root"),
        "PASSWORD": env("DEPLOY_DB_PASSWORD", ""),
        "HOST": env("DEPLOY_DB_HOST", "localhost"),
        "PORT": env("DEPLOY_DB_PORT", "3306"),
        "ATOMIC_REQUESTS": True,
        "OPTIONS": {"charset": "utf8mb4", "sql_mode": "STRICT_TRANS_TABLES"},
        "TEST": {"NAME": "test_student_promotion_deployment", "CHARSET": "utf8mb4", "COLLATION": "utf8mb4_general_ci"},
    }
}
if DATABASES["default"]["NAME"] == "student_promotion_lo2_lab":
    raise RuntimeError("The training database must never be used as operational storage.")

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = "en-gb"
TIME_ZONE = env("APP_TIME_ZONE", "Africa/Kigali")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Sessions and cookies
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = int(env("SESSION_COOKIE_AGE", 60 * 60 * 2))
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
# "Keep me signed in" on the login page keeps the session for this many days on that browser.
REMEMBER_ME_DAYS = int(env("REMEMBER_ME_DAYS", 14))
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = env("COOKIE_SECURE", "0") == "1"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# Machine-learning artifact (trained offline in the notebook; never trained here)
MODEL_PATH = path_from_env("MODEL_PATH", MODEL_DIR / "promotion_pipeline.joblib", PROJECT_ROOT)
MODEL_METADATA_PATH = path_from_env("MODEL_METADATA_PATH", MODEL_DIR / "model_metadata.json", PROJECT_ROOT)
TRAINING_REPORT_PATH = path_from_env("TRAINING_REPORT_PATH", MODEL_DIR / "training_report.json", PROJECT_ROOT)
MODEL_EXPECTED_MAJOR_VERSION = int(env("MODEL_EXPECTED_MAJOR_VERSION", 1))

# Starting password for every account an Administrator or the Registrar creates (and for a password reset).
# Nobody types it into a form: the account gets it and must choose a new password at first sign-in.
# Kept in .env, never in code. Falls back to SEED_DEMO_PASSWORD.
DEFAULT_ACCOUNT_PASSWORD = env("DEFAULT_ACCOUNT_PASSWORD", "") or env("SEED_DEMO_PASSWORD", "")

# Testing and demonstration tools: the module delete buttons and the Administrator's "Reset test data"
# page. Off unless SHOW_DEMO_TOOLS is true in .env. When off, the buttons are hidden and the pages
# return 404, so nobody can reach them by typing the address.
SHOW_DEMO_TOOLS = env("SHOW_DEMO_TOOLS", "false").strip().lower() in ("1", "true", "yes", "on")

# Documented academic settings (decision 5): change here, not in code.
ACADEMIC_SETTINGS = {
    "PASS_MARK": float(env("PASS_MARK", 50)),
    "CAT_MAX": 40,
    "SA_MAX": 60,
    "CURRENT_ACADEMIC_YEAR": env("CURRENT_ACADEMIC_YEAR", "2025/2026"),
    # Confidence bands for the top class score shown on predictions. Below LOW the Registrar does a full
    # manual review. Scores are model outputs, not calibrated probabilities.
    "LOW_CONFIDENCE_THRESHOLD": 0.6,
    "HIGH_CONFIDENCE_THRESHOLD": 0.8,
    # Every training record has 10 modules / 120 credits per year, so a year with fewer registrations is
    # an incomplete registration and is not scored.
    "REQUIRED_MODULES_PER_YEAR": int(env("REQUIRED_MODULES_PER_YEAR", 10)),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"promotion": {"handlers": ["console"], "level": "INFO"}},
}
