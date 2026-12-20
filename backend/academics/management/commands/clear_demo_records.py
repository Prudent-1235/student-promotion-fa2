"""Delete students, modules and everything recorded about them from the DEPLOYMENT database, so you can
start the workflow from scratch.

    python manage.py clear_demo_records             # shows what will be deleted, then asks you to confirm
    python manage.py clear_demo_records --dry-run   # only shows the counts, deletes nothing

Deleted: prediction reviews (decisions), predictions, prediction batches, module results, mark sheets,
year records, module registrations, modules, students and the student login accounts.
Kept: the Administrator, Registrar, HoD and Lecturer accounts, departments, programmes and the audit log.
Audit entries made by a deleted student account are kept, with no user attached.

It only connects to the deployment database configured in .env (DEPLOY_DB_NAME) and refuses to run
against the training database. Everything happens in one transaction: if any step fails, nothing is deleted.
"""
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from academics.models import Enrollment, MarkSheet, Module, ModuleResult, Student, YearRecord
from accounts.audit import audit
from accounts.models import Role, User
from predictions.models import Prediction, PredictionBatch, PredictionDecision

DB = "default"
TRAINING_DB_NAMES = {"student_promotion_lo2_lab", os.environ.get("TRAIN_DB_NAME", "student_promotion_lo2_lab")}


def plan():
    """Delete order: children before the rows they point to (every link is PROTECT)."""
    return [
        ("Prediction reviews", PredictionDecision.objects.using(DB).all()),
        ("Predictions", Prediction.objects.using(DB).all()),
        ("Prediction batches", PredictionBatch.objects.using(DB).all()),
        ("Module results (marks)", ModuleResult.objects.using(DB).all()),
        ("Mark sheets", MarkSheet.objects.using(DB).all()),
        ("Year records", YearRecord.objects.using(DB).all()),
        ("Module registrations", Enrollment.objects.using(DB).all()),
        ("Modules", Module.objects.using(DB).all()),
        ("Students", Student.objects.using(DB).all()),
        ("Student login accounts", User.objects.using(DB).filter(role=Role.STUDENT)),
    ]


class Command(BaseCommand):
    help = "Delete students, modules, registrations, marks, year records and predictions; keep staff and the audit log."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show the counts only; delete nothing.")
        parser.add_argument("--yes", action="store_true", help="Skip the confirmation question (for scripts and tests).")

    def handle(self, *args, **opts):
        db_name = connections[DB].settings_dict["NAME"]
        if db_name in TRAINING_DB_NAMES:
            raise CommandError(f"Refusing to run: {db_name} is the training database.")
        counts = [(label, qs.count()) for label, qs in plan()]
        self.stdout.write(f"Deployment database: {db_name}")
        self.stdout.write("Will delete:")
        for label, n in counts:
            self.stdout.write(f"  {label:26s} {n}")
        staff = User.objects.using(DB).exclude(role=Role.STUDENT).count()
        self.stdout.write(f"Will keep: {staff} staff account(s), departments, programmes and the audit log.")
        if opts["dry_run"]:
            self.stdout.write("Dry run: nothing was deleted.")
            return
        if not sum(n for _, n in counts):
            self.stdout.write(self.style.SUCCESS("Nothing to delete."))
            return
        if not opts["yes"]:
            answer = input(f"Type the database name ({db_name}) to delete these records: ").strip()
            if answer != db_name:
                raise CommandError("Not confirmed. Nothing was deleted.")
        deleted = {}
        with transaction.atomic(using=DB):
            for label, qs in plan():
                deleted[label] = qs.count()
                qs.delete()
            admin = User.objects.using(DB).filter(role=Role.ADMIN).order_by("pk").first()
            audit(None, "CLEAR_DEMO_RECORDS", "Deleted students, modules, registrations, marks and predictions",
                  user=admin, deleted=deleted)
        self.stdout.write(self.style.SUCCESS("Deleted:"))
        for label, n in deleted.items():
            self.stdout.write(f"  {label:26s} {n}")
        self.stdout.write("Staff accounts, departments, programmes and the audit log were kept.")
