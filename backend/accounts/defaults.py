"""The starting password that new and reset accounts receive (from .env, never typed into a form)."""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


class DefaultPasswordMissing(Exception):
    pass


def default_password():
    pw = settings.DEFAULT_ACCOUNT_PASSWORD
    if not pw:
        raise DefaultPasswordMissing("Set DEFAULT_ACCOUNT_PASSWORD in .env (for example Demo-Pass-2026) and restart the server.")
    try:
        validate_password(pw)
    except ValidationError as exc:
        raise DefaultPasswordMissing("DEFAULT_ACCOUNT_PASSWORD in .env is too weak: " + " ".join(exc.messages))
    return pw


def set_default_password(user):
    """Give the account the default password and make it choose its own at the next sign-in."""
    user.set_password(default_password())
    user.must_change_password = True
