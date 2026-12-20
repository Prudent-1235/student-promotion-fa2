"""Usernames are made automatically from the last name, so nobody types them by hand.

"Uwase" becomes "uwase"; if that is taken the next one is "uwase2", then "uwase3", and so on.
Accents and spaces are dropped ("Nkurunziza-Habimana" becomes "nkurunzizahabimana").
"""
import re
import unicodedata

from .models import User


def base_from_last_name(last_name):
    text = unicodedata.normalize("NFKD", last_name or "").encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]", "", text.lower())[:140]
    return base or "user"


def username_from_last_name(last_name):
    base = base_from_last_name(last_name)
    taken = {u.lower() for u in User.objects.filter(username__istartswith=base).values_list("username", flat=True)}
    if base not in taken:
        return base
    n = 2
    while f"{base}{n}" in taken:
        n += 1
    return f"{base}{n}"
