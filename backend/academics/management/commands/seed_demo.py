"""Create SYNTHETIC demonstration records in the deployment database.

* Never deletes or resets anything: every object is created with get_or_create, so it is safe to run twice.
* Never touches the training database. Students are flagged is_synthetic=True and use DEMO- numbers.
* The demo password comes from SEED_DEMO_PASSWORD (default shown in the README) and is for local demos only.

Cohorts created for 2025/2026:
* Software Engineering, level 6: 10 modules, all marks forwarded. Ready for a batch prediction, with three
  deliberate NOT_SCORED cases (missing attendance, incomplete registration, a missing mark).
* Information Technology, level 6: 9 modules forwarded. The 10th module (ITLRM610) is created live in the
  demonstration by the Head of Department, so the full workflow can be shown end to end.
"""
import os
import random
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academics.models import (Department, Enrollment, MarkSheet, Module, ModuleResult, Programme, Student,
                              YearRecord)
from accounts.audit import audit
from accounts.management.commands.seed_users import DEFAULT_FILE, load_seed, seed_users
from accounts.models import Role, User

YEAR = "2025/2026"


SE_MODULES = [  # code, title, semester, core
    ("SELSD601", "Software Design Patterns", 1, True), ("SELDB602", "Database Systems", 1, True),
    ("SELWA603", "Web Application Development", 1, False), ("SELOS604", "Operating Systems", 1, False),
    ("SELMA605", "Discrete Mathematics", 1, False), ("SELML606", "Machine Learning", 2, True),
    ("SELST607", "Software Testing", 2, False), ("SELMD608", "Mobile Development", 2, False),
    ("SELPM609", "Project Management", 2, False), ("SELCC610", "Cloud Computing", 2, False),
]
IT_MODULES = [
    ("ITLDB601", "Advanced Databases", 1, True), ("ITLWD602", "Web Technologies", 1, False),
    ("ITLNS603", "Network Security", 1, True), ("ITLSA604", "Systems Analysis", 1, False),
    ("ITLMT605", "Applied Statistics", 1, False), ("ITLML606", "Machine Learning Applications", 2, True),
    ("ITLCC607", "Cloud Infrastructure", 2, False), ("ITLMD608", "Mobile Computing", 2, False),
    ("ITLPM609", "IT Project Management", 2, False),
    # ITLRM610 Research Methods is created live during the demonstration.
]

FIRST = ["Aline", "Brian", "Chantal", "David", "Esther", "Fabrice", "Gloria", "Henry", "Irene", "Jean", "Kevin",
         "Linda", "Moses", "Nadia", "Olivier", "Patience", "Queen", "Roger", "Sandrine", "Thierry"]
LAST = ["Mutesi", "Kamanzi", "Uwera", "Gasana", "Iradukunda", "Niyonsaba", "Ishimwe", "Byiringiro", "Umutoni",
        "Hakizimana", "Mugabo", "Ndayisaba", "Keza", "Rukundo", "Shema", "Tuyisenge", "Murekatete", "Ganza",
        "Ineza", "Bizimana"]

# profile: (mean final, spread, attendance, previous repeats)
PROFILES = {"strong": (74, 7, 92, 0), "good": (65, 7, 86, 0), "borderline": (57, 6, 76, 0), "weak": (50, 7, 66, 1)}
SE_COHORT = ["strong", "good", "good", "borderline", "weak", "strong", "borderline", "good", "weak", "good", "good", "strong"]
IT_COHORT = ["good", "strong", "borderline", "weak", "good", "good", "borderline", "strong"]


def split_final(final, rng):
    cat = min(Decimal("40"), max(Decimal("0"), (Decimal(final) * Decimal("0.4") + Decimal(rng.randint(-3, 3))).quantize(Decimal("0.1"))))
    sa = min(Decimal("60"), max(Decimal("0"), Decimal(final) - cat))
    return cat, sa


class Command(BaseCommand):
    help = "Create synthetic demonstration accounts and records (never deletes anything)."

    def handle(self, *args, **opts):
        password = os.environ.get("SEED_DEMO_PASSWORD", "")
        if len(password) < 10:
            raise CommandError("Set SEED_DEMO_PASSWORD in .env (at least 10 characters) before seeding demo accounts.")
        with transaction.atomic():
            # Departments, programmes and staff come from the user seed file (backend/seed/users.json).
            users, _ = seed_users(load_seed(DEFAULT_FILE), password)
            depts = {d.code: d for d in Department.objects.all()}
            progs = {p.code: p for p in Programme.objects.all()}
            se = self._modules(SE_MODULES, progs["SE"], depts["ICT"], users["lect_bob"], users["hod_ict"])
            it = self._modules(IT_MODULES, progs["IT"], depts["ICT"], users["lect_alice"], users["hod_ict"])
            n_se = self._cohort("SE", SE_COHORT, progs["SE"], se, users, password, special=True)
            n_it = self._cohort("IT", IT_COHORT, progs["IT"], it, users, password, special=False)
            for mods, lect in ((se, users["lect_bob"]), (it, users["lect_alice"])):
                for m in mods:
                    sheet, _ = MarkSheet.objects.get_or_create(module=m)
                    if sheet.status == MarkSheet.Status.DRAFT:
                        now = timezone.now()
                        sheet.status = MarkSheet.Status.FORWARDED
                        sheet.submitted_by, sheet.submitted_at = lect, now
                        sheet.reviewed_by, sheet.reviewed_at, sheet.forwarded_at = users["hod_ict"], now, now
                        sheet.save()
            audit(None, "SEED_DEMO", f"Seeded synthetic demo data ({n_se} SE and {n_it} IT students)", user=users["admin1"])
        self.stdout.write(self.style.SUCCESS(
            f"Synthetic demo data ready: {n_se} Software Engineering and {n_it} Information Technology students, "
            f"{len(se) + len(it)} modules. Demo password for every seeded account: {password}"))
        self.stdout.write("Accounts: admin1, registrar1, hod_ict, hod_eng, lect_alice, lect_bob, lect_carol, "
                          "demo-se-001 … demo-se-012, demo-it-001 … demo-it-008")

    def _user(self, username, first, last, role, password, dept=None):
        user, created = User.objects.get_or_create(username=username, defaults={
            "first_name": first, "last_name": last, "role": role, "department": dept,
            "email": f"{username}@demo.invalid"})
        if created:
            user.set_password(password)
            user.save()
        return user

    def _modules(self, spec, programme, dept, lecturer, hod):
        mods = []
        for code, title, sem, core in spec:
            m, _ = Module.objects.get_or_create(code=code, academic_year=YEAR, defaults={
                "title": title, "credits": 12, "level": 6, "semester": sem, "department": dept, "programme": programme,
                "lecturer": lecturer, "is_compulsory": True, "is_core": core, "created_by": hod})
            mods.append(m)
        return mods

    def _cohort(self, tag, profiles, programme, modules, users, password, special):
        for i, profile in enumerate(profiles, start=1):
            reg = f"DEMO-{tag}-{i:03d}"
            rng = random.Random(f"{reg}-fa2")
            first = FIRST[(i * 3 + len(tag)) % len(FIRST)]
            last = LAST[(i * 7 + len(tag) * 2) % len(LAST)]
            user = self._user(reg.lower(), first, last, Role.STUDENT, password)
            student, created = Student.objects.get_or_create(reg_number=reg, defaults={
                "user": user, "programme": programme, "level": 6, "academic_year": YEAR, "is_synthetic": True,
                "created_by": users["registrar1"]})
            if not created:
                continue
            mean, spread, attendance, repeats = PROFILES[profile]
            registered = modules
            if special and i == 11:  # incomplete registration: one compulsory module missing
                registered = modules[:-1]
            failures = 0
            for j, m in enumerate(registered):
                e = Enrollment.objects.create(student=student, module=m)
                final = max(15, min(98, round(rng.gauss(mean, spread))))
                if special and i == 12 and j == 3:  # lecturer left one mark blank
                    ModuleResult.objects.create(enrollment=e, updated_by=m.lecturer)
                    continue
                cat, sa = split_final(final, rng)
                ModuleResult.objects.create(enrollment=e, cat=cat, sa=sa, updated_by=m.lecturer)
                failures += int(cat + sa < 50)
            att = None if (special and i == 10) else Decimal(str(round(min(99.0, max(50.0, rng.gauss(attendance, 3))), 1)))
            YearRecord.objects.create(student=student, academic_year=YEAR, attendance=att, previous_repeats=repeats,
                                      reassessment_modules=min(failures, 2), updated_by=users["registrar1"],
                                      evidence_note="Synthetic demo record")
        return len(profiles)
