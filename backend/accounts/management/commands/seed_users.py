"""Create departments, programmes and STAFF accounts (Administrator, Registrar, HoD, Lecturer) from a JSON seed file.

Students are never seeded: the Registrar registers each student in the app, which creates the student's login.

    python manage.py seed_users                       # uses backend/seed/users.json
    python manage.py seed_users --file other.json --password "Demo-Only-Pass-1"

Safe to run many times: existing departments, programmes and accounts are kept as they are
(passwords included). Nothing is ever deleted.
"""
import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from academics.models import Department, Programme
from accounts.audit import audit
from accounts.models import Role, User

DEFAULT_FILE = Path(settings.BASE_DIR) / "seed" / "users.json"


def load_seed(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CommandError(f"Seed file not found: {path}")
    except json.JSONDecodeError as exc:
        raise CommandError(f"Seed file is not valid JSON: {exc}")
    roles = set(Role.values)
    for u in data.get("users", []):
        if u.get("role") not in roles:
            raise CommandError(f"User {u.get('username')!r} has an unknown role {u.get('role')!r}. Use one of {sorted(roles)}.")
        if u["role"] in (Role.HOD, Role.LECTURER) and not u.get("department"):
            raise CommandError(f"User {u['username']!r} ({u['role']}) needs a department.")
        if u["role"] == Role.STUDENT:
            raise CommandError(f"User {u['username']!r} is a student. Students are not seeded: register them in the app "
                               "as the Registrar (Students → New student).")
    return data


def seed_users(data, password, stdout=None):
    """Create what is missing. Returns ({username: User}, number of new accounts)."""
    if len(password or "") < 10:
        raise CommandError("Give a demo password of at least 10 characters with --password or SEED_DEMO_PASSWORD in .env.")
    depts, progs, users, created = {}, {}, {}, 0
    with transaction.atomic():
        for d in data.get("departments", []):
            depts[d["code"]], _ = Department.objects.get_or_create(code=d["code"], defaults={"name": d["name"]})
            for p in d.get("programmes", []):
                progs[p["code"]], _ = Programme.objects.get_or_create(
                    code=p["code"], defaults={"name": p["name"], "department": depts[d["code"]]})
        for u in data.get("users", []):
            dept = depts.get(u.get("department")) or (Department.objects.filter(code=u.get("department")).first() if u.get("department") else None)
            user, is_new = User.objects.get_or_create(username=u["username"].lower(), defaults={
                "first_name": u.get("first_name", ""), "last_name": u.get("last_name", ""), "role": u["role"],
                "department": dept, "email": u.get("email") or f"{u['username'].lower()}@demo.invalid"})
            if is_new:
                user.set_password(password)
                user.save()
                created += 1
            users[user.username] = user
        if created:
            audit(None, "SEED_USERS", f"Created {created} account(s) from the seed file", user=users.get("admin1"))
    return users, created


class Command(BaseCommand):
    help = "Create departments, programmes and staff accounts from backend/seed/users.json (never deletes)."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_FILE), help="Path to the JSON seed file.")
        parser.add_argument("--password", default=None, help="Password for new accounts (default: SEED_DEMO_PASSWORD).")

    def handle(self, *args, **opts):
        data = load_seed(opts["file"])
        password = opts["password"] or os.environ.get("SEED_DEMO_PASSWORD", "")
        users, created = seed_users(data, password)
        self.stdout.write(self.style.SUCCESS(f"{created} new account(s); {len(users) - created} already existed and were left unchanged."))
        for u in users.values():
            self.stdout.write(f"  {u.username:14s} {u.get_role_display()}")
