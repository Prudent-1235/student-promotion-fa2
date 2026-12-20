"""Acceptance tests for the FA2 deployment (section 7 of the brief), including negative cases.

Run with:  python manage.py test   (uses the throw-away MySQL database test_student_promotion_deployment)
All records are synthetic and created by dashboard/testdata.py inside the temporary test database.
"""
import io
from html.parser import HTMLParser
import json
import os
import secrets
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.hashers import identify_hasher
from django.core.management import CommandError, call_command
from django.db import connections
from django.test import Client, TestCase, override_settings
from django.urls import reverse

# Synthetic test accounts get a random password for each test run.
TEST_PASSWORD = os.environ.setdefault("SEED_DEMO_PASSWORD", "test-" + secrets.token_urlsafe(12))

from academics.models import (Department, Enrollment, MarkSheet, Module, ModuleResult, Programme, Student,
                              YearRecord)
from accounts.models import AuditLog, Role, User
from predictions import mlservice
from predictions.models import Prediction, PredictionBatch, PredictionDecision

from dashboard.testdata import build_test_data

YEAR = "2025/2026"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_test_data(TEST_PASSWORD)

    def setUp(self):
        mlservice.reset_cache()

    def login(self, username):
        c = Client()
        c.force_login(User.objects.get(username=username))
        return c

    def student(self, reg):
        return Student.objects.get(reg_number=reg)

    def run_pred(self, reg, who="registrar1"):
        s = self.student(reg)
        r = self.login(who).post(reverse("predictions:run", args=[s.pk]))
        self.assertEqual(r.status_code, 302)
        return Prediction.objects.filter(student=s).order_by("-version").first()


class DatabaseSeparationTests(Base):
    def test_operational_database_is_separate_mysql_schema(self):
        db = settings.DATABASES["default"]
        self.assertEqual(db["ENGINE"], "django.db.backends.mysql")
        self.assertNotIn("lo2_lab", db["NAME"])
        self.assertNotIn("sqlite", db["ENGINE"])

    def test_passwords_are_hashed(self):
        u = User.objects.get(username="registrar1")
        self.assertNotIn(TEST_PASSWORD, u.password)
        self.assertEqual(identify_hasher(u.password).algorithm, "pbkdf2_sha256")


class RoleIsolationTests(Base):
    ROUTES = {
        "accounts:user_list": {Role.ADMIN}, "accounts:audit_log": {Role.ADMIN},
        "academics:student_list": {Role.REGISTRAR}, "academics:student_create": {Role.REGISTRAR},
        "academics:module_list": {Role.HOD}, "academics:module_create": {Role.HOD}, "academics:review_list": {Role.HOD},
        "academics:my_modules": {Role.LECTURER},
        "academics:registration": {Role.STUDENT}, "academics:my_results": {Role.STUDENT},
        "academics:forwarded": {Role.ADMIN, Role.REGISTRAR}, "predictions:list": {Role.ADMIN, Role.REGISTRAR},
        "predictions:batch_new": {Role.ADMIN, Role.REGISTRAR}, "predictions:model_health": {Role.ADMIN, Role.REGISTRAR},
        "predictions:rules": {Role.ADMIN},
    }
    USERS = {Role.ADMIN: "admin1", Role.REGISTRAR: "registrar1", Role.HOD: "hod_ict", Role.LECTURER: "lect_alice",
             Role.STUDENT: "demo-it-001"}

    def test_each_role_sees_only_its_pages_and_others_get_403(self):
        for role, username in self.USERS.items():
            c = self.login(username)
            self.assertEqual(c.get(reverse("dashboard:home")).status_code, 200)
            for name, allowed in self.ROUTES.items():
                code = c.get(reverse(name)).status_code
                self.assertEqual(code, 200 if role in allowed else 403, f"{username} → {name} gave {code}")

    def test_anonymous_is_redirected_to_login(self):
        r = Client().get(reverse("predictions:list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_csrf_is_enforced(self):
        c = Client(enforce_csrf_checks=True)
        r = c.post(reverse("login"), {"username": "admin1", "password": TEST_PASSWORD})
        self.assertEqual(r.status_code, 403)

    def test_lecturer_cannot_open_another_lecturers_module(self):
        it_module = Module.objects.get(code="ITLDB601")  # taught by lect_alice
        self.assertEqual(self.login("lect_bob").get(reverse("academics:marks", args=[it_module.pk])).status_code, 403)

    def test_hod_cannot_edit_another_departments_module(self):
        m = Module.objects.get(code="SELSD601")
        self.assertEqual(self.login("hod_eng").get(reverse("academics:module_edit", args=[m.pk])).status_code, 403)

    def test_hod_and_lecturer_cannot_decide_predictions(self):
        pred = self.run_pred("DEMO-SE-001")
        for username in ("hod_ict", "lect_bob", "demo-se-001"):
            r = self.login(username).post(reverse("predictions:detail", args=[pred.pk]), {"action": "approve", "note": "x"})
            self.assertEqual(r.status_code, 403)
        # The Registrar cannot use the Administrator's approve action.
        r = self.login("registrar1").post(reverse("predictions:detail", args=[pred.pk]), {"action": "approve", "note": "x"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Prediction.objects.get(pk=pred.pk).status, Prediction.Status.PENDING)


class LecturerAndHodWorkflowTests(Base):
    def _create_rm610(self):
        hod = self.login("hod_ict")
        r = hod.post(reverse("academics:module_create"), {
            "code": "ITLRM610", "title": "Research Methods", "credits": 12, "level": 6, "academic_year": YEAR,
            "semester": 2, "programme": Module.objects.get(code="ITLDB601").programme_id,
            "lecturer": User.objects.get(username="lect_alice").pk, "is_compulsory": "on"})
        self.assertEqual(r.status_code, 302, r.content[:500])
        return Module.objects.get(code="ITLRM610")

    def test_lecturer_cannot_create_modules(self):
        self.assertEqual(self.login("lect_alice").get(reverse("academics:module_create")).status_code, 403)

    def test_hod_cannot_assign_lecturer_from_another_department(self):
        r = self.login("hod_ict").post(reverse("academics:module_create"), {
            "code": "ITLXX699", "title": "X", "credits": 12, "level": 6, "academic_year": YEAR, "semester": 1,
            "programme": Module.objects.get(code="ITLDB601").programme_id,
            "lecturer": User.objects.get(username="lect_carol").pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Module.objects.filter(code="ITLXX699").exists())

    def test_marks_constraints_draft_submit_return_forward(self):
        m = self._create_rm610()
        s = self.student("DEMO-IT-001")
        self.login("demo-it-001").post(reverse("academics:registration"), {"module": m.pk})
        e = Enrollment.objects.get(student=s, module=m)
        lect = self.login("lect_alice")
        url = reverse("academics:marks", args=[m.pk])
        # Out of range CAT is rejected and nothing is saved.
        lect.post(url, {f"cat_{e.pk}": "41", f"sa_{e.pk}": "50", "action": "save"})
        self.assertIsNone(ModuleResult.objects.get(enrollment=e).cat)
        lect.post(url, {f"cat_{e.pk}": "30", f"sa_{e.pk}": "61", "action": "save"})
        self.assertIsNone(ModuleResult.objects.get(enrollment=e).sa)
        lect.post(url, {f"cat_{e.pk}": "abc", f"sa_{e.pk}": "40", "action": "save"})
        self.assertIsNone(ModuleResult.objects.get(enrollment=e).cat)
        # Valid draft: final = CAT + SA.
        lect.post(url, {f"cat_{e.pk}": "31.5", f"sa_{e.pk}": "40", "action": "save"})
        res = ModuleResult.objects.get(enrollment=e)
        self.assertEqual(res.final, Decimal("71.5"))
        self.assertEqual(m.marksheet.status, MarkSheet.Status.DRAFT)
        lect.post(url, {f"cat_{e.pk}": "31.5", f"sa_{e.pk}": "40", "action": "submit"})
        self.assertEqual(MarkSheet.objects.get(module=m).status, MarkSheet.Status.SUBMITTED)
        # Submitted marks are read-only.
        lect.post(url, {f"cat_{e.pk}": "10", f"sa_{e.pk}": "10", "action": "save"})
        self.assertEqual(ModuleResult.objects.get(enrollment=e).final, Decimal("71.5"))
        hod = self.login("hod_ict")
        review = reverse("academics:review_detail", args=[m.pk])
        hod.post(review, {"action": "return", "reason": ""})  # reason is mandatory
        self.assertEqual(MarkSheet.objects.get(module=m).status, MarkSheet.Status.SUBMITTED)
        hod.post(review, {"action": "return", "reason": "Please recheck the SA marks."})
        self.assertEqual(MarkSheet.objects.get(module=m).status, MarkSheet.Status.RETURNED)
        lect.post(url, {f"cat_{e.pk}": "32", f"sa_{e.pk}": "40", "action": "submit"})
        hod.post(review, {"action": "forward"})
        sheet = MarkSheet.objects.get(module=m)
        self.assertEqual(sheet.status, MarkSheet.Status.FORWARDED)
        self.assertEqual(sheet.revision, 2)
        self.assertTrue(AuditLog.objects.filter(action="MARKS_FORWARD").exists())

    def test_student_registers_once_and_only_for_eligible_modules(self):
        m = self._create_rm610()
        c = self.login("demo-it-002")
        c.post(reverse("academics:registration"), {"module": m.pk})
        c.post(reverse("academics:registration"), {"module": m.pk})
        self.assertEqual(Enrollment.objects.filter(student__reg_number="DEMO-IT-002", module=m).count(), 1)
        se_module = Module.objects.get(code="SELSD601")
        c.post(reverse("academics:registration"), {"module": se_module.pk})
        self.assertFalse(Enrollment.objects.filter(student__reg_number="DEMO-IT-002", module=se_module).exists())

    def test_end_to_end_publish_and_student_privacy(self):
        m = self._create_rm610()
        s = self.student("DEMO-IT-002")
        student = self.login("demo-it-002")
        student.post(reverse("academics:registration"), {"module": m.pk})
        e = Enrollment.objects.get(student=s, module=m)
        lect = self.login("lect_alice")
        lect.post(reverse("academics:marks", args=[m.pk]), {f"cat_{e.pk}": "34", f"sa_{e.pk}": "45", "action": "submit"})
        # Before forwarding the prediction is blocked.
        p = self.run_pred("DEMO-IT-002")
        self.assertEqual(p.status, Prediction.Status.NOT_SCORED)
        self.assertIn("awaiting HoD review", p.reason)
        self.login("hod_ict").post(reverse("academics:review_detail", args=[m.pk]), {"action": "forward"})
        p = self.run_pred("DEMO-IT-002")
        self.assertEqual(p.status, Prediction.Status.PENDING)
        self.assertIn(p.predicted_label, ("PROMOTED", "REPEAT", "REVIEW"))
        # Nothing is visible to the student yet.
        page = student.get(reverse("academics:my_results")).content.decode()
        self.assertIn("not published yet", page)
        self.assertNotIn("79.0", page)
        # Administrator cannot approve before the Registrar confirms.
        admin = self.login("admin1")
        admin.post(reverse("predictions:detail", args=[p.pk]), {"action": "approve", "note": "ok"})
        self.assertEqual(Prediction.objects.get(pk=p.pk).status, Prediction.Status.PENDING)
        # Registrar confirms with evidence (empty evidence is refused).
        reg = self.login("registrar1")
        reg.post(reverse("predictions:detail", args=[p.pk]), {"action": "confirm", "note": "", "final_outcome": p.predicted_label})
        self.assertEqual(Prediction.objects.get(pk=p.pk).status, Prediction.Status.PENDING)
        reg.post(reverse("predictions:detail", args=[p.pk]), {"action": "confirm", "note": "Checked records", "final_outcome": p.predicted_label})
        self.assertEqual(Prediction.objects.get(pk=p.pk).status, Prediction.Status.CONFIRMED)
        self.assertIn("not published yet", student.get(reverse("academics:my_results")).content.decode())
        admin.post(reverse("predictions:detail", args=[p.pk]), {"action": "approve", "note": "Approved by board"})
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.APPROVED)
        page = student.get(reverse("academics:my_results")).content.decode()
        self.assertIn("Official outcome", page)
        self.assertIn("ITLRM610", page)
        self.assertNotIn("DEMO-IT-001", page)  # only own records
        other = self.login("demo-it-001").get(reverse("academics:my_results")).content.decode()
        self.assertIn("not published yet", other)


class PredictionRuleTests(Base):
    def test_not_scored_reasons_are_specific(self):
        self.assertIn("Attendance is missing", self.run_pred("DEMO-SE-010").reason)
        self.assertIn("Compulsory curriculum modules not registered", self.run_pred("DEMO-SE-011").reason)
        self.assertIn("CAT or SA mark is missing", self.run_pred("DEMO-SE-012").reason)
        self.assertIn("Incomplete registration", self.run_pred("DEMO-IT-003").reason)
        # Missing marks are never imputed: the year record and marks stay as they were.
        self.assertIsNone(YearRecord.objects.get(student__reg_number="DEMO-SE-010").attendance)

    def test_batch_predicts_only_eligible_students_and_lists_the_rest(self):
        c = self.login("admin1")
        r = c.post(reverse("predictions:batch_new"), {"academic_year": YEAR})
        batch = PredictionBatch.objects.latest("created_at")
        self.assertRedirects(r, reverse("predictions:batch_detail", args=[batch.pk]))
        self.assertEqual(batch.total, Student.objects.filter(academic_year=YEAR).count())
        # SE-001..009 meet every condition; SE-010..012 and all IT students do not.
        self.assertEqual(batch.scored, 9)
        self.assertEqual(batch.predictions.count(), 9)
        for p in batch.predictions.all():
            self.assertEqual(p.status, Prediction.Status.PENDING)
            self.assertTrue(p.predicted_label and p.review_action)
        self.assertEqual(len(batch.skipped), batch.total - 9)
        skipped_regs = {x["reg_number"] for x in batch.skipped}
        self.assertIn("DEMO-SE-010", skipped_regs)
        self.assertTrue(all(x["reasons"] for x in batch.skipped))
        # Nothing is recorded for a skipped student.
        self.assertFalse(Prediction.objects.filter(student__reg_number__in=skipped_regs).exists())
        page = c.get(reverse("predictions:batch_detail", args=[batch.pk]))
        self.assertContains(page, "Skipped: conditions not met")
        self.assertContains(page, "DEMO-SE-010")

    def test_registrar_confirms_and_admin_approves_from_the_batch_report(self):
        self.login("registrar1").post(reverse("predictions:batch_new"), {"academic_year": YEAR})
        batch = PredictionBatch.objects.latest("created_at")
        url = reverse("predictions:batch_detail", args=[batch.pk])
        pred = batch.predictions.order_by("student__reg_number").first()
        reg = self.login("registrar1")
        self.assertContains(reg.get(url), 'value="confirm"')
        r = reg.post(reverse("predictions:detail", args=[pred.pk]),
                     {"action": "confirm", "note": "Checked marks and attendance", "final_outcome": pred.predicted_label,
                      "next": url})
        self.assertRedirects(r, url)
        pred.refresh_from_db()
        self.assertEqual(pred.status, Prediction.Status.CONFIRMED)
        admin = self.login("admin1")
        self.assertContains(admin.get(url), 'value="approve"')
        r = admin.post(reverse("predictions:detail", args=[pred.pk]),
                       {"action": "approve", "note": "Approved after review", "next": url})
        self.assertRedirects(r, url)
        pred.refresh_from_db()
        self.assertEqual(pred.status, Prediction.Status.APPROVED)
        # An outside address in "next" is ignored.
        r = reg.post(reverse("predictions:detail", args=[pred.pk]), {"action": "confirm", "note": "x",
                                                                    "next": "https://example.com/"})
        self.assertRedirects(r, reverse("predictions:detail", args=[pred.pk]))

    def test_prediction_versions_and_supersede(self):
        p1 = self.run_pred("DEMO-SE-001")
        p2 = self.run_pred("DEMO-SE-001")
        self.assertEqual((p1.version, p2.version), (1, 2))
        self.assertEqual(Prediction.objects.get(pk=p1.pk).status, Prediction.Status.STALE)
        self.assertEqual(p1.input_hash, p2.input_hash)

    def test_changed_marks_make_prediction_stale_and_block_decisions(self):
        p = self.run_pred("DEMO-SE-002")
        res = ModuleResult.objects.filter(enrollment__student=p.student).first()
        res.sa = res.sa - 5
        res.save()  # e.g. a correction applied after the prediction was made
        r = self.login("registrar1").post(reverse("predictions:detail", args=[p.pk]),
                                          {"action": "confirm", "note": "ok", "final_outcome": "PROMOTED"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.STALE)

    def test_year_record_change_marks_prediction_stale(self):
        p = self.run_pred("DEMO-SE-003")
        self.login("registrar1").post(reverse("academics:student_detail", args=[p.student.pk]), {
            "attendance": "60.0", "previous_repeats": 0, "reassessment_modules": 0, "evidence_note": "register"})
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.STALE)

    def test_stale_confirmed_prediction_cannot_be_published(self):
        p = self.run_pred("DEMO-SE-001")
        self.login("registrar1").post(reverse("predictions:detail", args=[p.pk]),
                                      {"action": "confirm", "note": "ok", "final_outcome": p.predicted_label})
        YearRecord.objects.filter(student=p.student).update(attendance=Decimal("70.0"))
        self.login("admin1").post(reverse("predictions:detail", args=[p.pk]), {"action": "approve", "note": "ok"})
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.STALE)
        self.assertIsNone(p.published_at)


class ModelArtifactTests(Base):
    def test_missing_model_blocks_prediction_without_recording_one(self):
        with override_settings(MODEL_PATH=Path("/nonexistent/model.joblib")):
            mlservice.reset_cache()
            before = Prediction.objects.count()
            r = self.login("registrar1").post(reverse("predictions:run", args=[self.student("DEMO-SE-001").pk]))
            self.assertEqual(r.status_code, 302)
            self.assertEqual(Prediction.objects.count(), before)
            self.assertEqual(Client().get(reverse("health")).status_code, 503)
        mlservice.reset_cache()

    def _temp_artifacts(self, mutate_meta=None, tamper=False):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        shutil.copy(settings.MODEL_PATH, d / "m.joblib")
        meta = json.loads(settings.MODEL_METADATA_PATH.read_text())
        if mutate_meta:
            mutate_meta(meta)
        (d / "meta.json").write_text(json.dumps(meta))
        if tamper:
            with open(d / "m.joblib", "ab") as f:
                f.write(b"tamper")
        return d / "m.joblib", d / "meta.json"

    def test_incompatible_model_version_is_refused(self):
        model, meta = self._temp_artifacts(lambda m: m.update(model_version="2.0.0"))
        with override_settings(MODEL_PATH=model, MODEL_METADATA_PATH=meta):
            mlservice.reset_cache()
            h = mlservice.model_health()
            self.assertFalse(h["ok"])
            self.assertIn("version", h["error"].lower())
        mlservice.reset_cache()

    def test_tampered_model_is_never_loaded(self):
        model, meta = self._temp_artifacts(tamper=True)
        with override_settings(MODEL_PATH=model, MODEL_METADATA_PATH=meta):
            mlservice.reset_cache()
            h = mlservice.model_health()
            self.assertFalse(h["ok"])
            self.assertIn("checksum", h["error"].lower())
        mlservice.reset_cache()

    def test_relative_model_paths_are_read_from_the_project_folder(self):
        from config.paths import resolve_project_path
        root = settings.PROJECT_ROOT
        self.assertEqual(resolve_project_path("model", root / "x", root), (root / "model").resolve())
        self.assertEqual(resolve_project_path(' "model" ', root / "x", root), (root / "model").resolve())
        self.assertEqual(resolve_project_path("", root / "model", root), (root / "model").resolve())
        self.assertEqual(resolve_project_path(None, "model", root), (root / "model").resolve())
        absolute = Path(tempfile.gettempdir()).resolve()
        self.assertEqual(resolve_project_path(str(absolute), root / "x", root), absolute)
        self.assertTrue(settings.MODEL_PATH.is_absolute())

    def test_missing_model_error_and_health_page_show_the_full_path(self):
        missing = Path(tempfile.gettempdir()).resolve() / "no_such_folder" / "promotion_pipeline.joblib"
        with override_settings(MODEL_PATH=missing):
            mlservice.reset_cache()
            h = mlservice.model_health()
            self.assertFalse(h["ok"])
            self.assertIn(str(missing), h["error"])
            r = self.login("admin1").get(reverse("predictions:model_health"))
            self.assertContains(r, str(missing))
            self.assertContains(r, "Missing")
            with self.assertRaises(CommandError):
                call_command("check_model", stdout=io.StringIO())
        # Once the file is back, the next call loads it without a restart.
        self.assertTrue(mlservice.model_health()["ok"])

    def test_check_model_command_reports_paths_and_loads(self):
        out = io.StringIO()
        call_command("check_model", stdout=out)
        text = out.getvalue()
        self.assertIn(str(settings.MODEL_PATH), text)
        self.assertIn("found", text)
        self.assertIn("loads and is verified", text)

    def test_health_endpoint_reports_loaded_model(self):
        r = Client().get(reverse("health"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["model_loaded"], True)

    def test_web_loaded_model_gives_finite_inputs_and_same_scores(self):
        """Brief 12: repeat the no-NaN/Inf check after loading the saved model in the web application."""
        import numpy as np
        import pandas as pd
        from promotion_ml import MODEL_INPUT_COLUMNS, predict_frame
        from predictions.services import build_inputs
        pipeline, _ = mlservice.get_model()
        record, blockers, _ = build_inputs(self.student("DEMO-SE-001"), YEAR)
        self.assertEqual(blockers, [])
        frame = pd.DataFrame([record])
        Z = np.asarray(pipeline.named_steps["preprocess"].transform(frame[MODEL_INPUT_COLUMNS]), dtype=float)
        self.assertTrue(np.isfinite(Z).all())
        out = predict_frame(pipeline, frame).iloc[0]
        self.assertEqual(out["status"], "SCORED")
        # The scores stored for a live prediction are the scores of the reloaded pipeline.
        p = self.run_pred("DEMO-SE-001")
        self.assertAlmostEqual(p.scores[p.predicted_label], float(out[f"score_{p.predicted_label}"]), places=4)

    def test_non_finite_model_inputs_are_not_scored(self):
        import numpy as np
        import pandas as pd
        from sklearn.dummy import DummyClassifier
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import FunctionTransformer
        from promotion_ml import MODEL_INPUT_COLUMNS, predict_frame
        from predictions.services import build_inputs
        record, _, _ = build_inputs(self.student("DEMO-SE-001"), YEAR)
        frame = pd.DataFrame([record])
        broken = Pipeline([("preprocess", FunctionTransformer(lambda X: np.full((len(X), 2), np.inf))),
                           ("model", DummyClassifier())])
        broken.fit(frame[MODEL_INPUT_COLUMNS].iloc[:0].reindex(range(3)).fillna(0), ["PROMOTED", "REPEAT", "REVIEW"])
        out = predict_frame(broken, frame).iloc[0]
        self.assertEqual(out["status"], "NOT_SCORED")
        self.assertIn("not finite", out["reason"])

    def test_model_is_validated_when_the_server_starts(self):
        from django.apps import apps
        with mock.patch("sys.argv", ["manage.py", "runserver", "--noreload"]), \
                self.assertLogs("promotion", "INFO") as logs:
            apps.get_app_config("predictions").ready()
        self.assertTrue(any("verified and ready" in line for line in logs.output))
        with override_settings(MODEL_PATH=Path("/nonexistent/model.joblib")), \
                mock.patch("sys.argv", ["manage.py", "runserver", "--noreload"]), \
                self.assertLogs("promotion", "ERROR") as logs:
            mlservice.reset_cache()
            apps.get_app_config("predictions").ready()
        self.assertTrue(any("prediction is unavailable" in line for line in logs.output))
        mlservice.reset_cache()


@override_settings(SHOW_DEMO_TOOLS=True)
class ModuleDeleteTests(Base):
    def _extra_se_module(self, compulsory=False, enrol=("DEMO-SE-001",)):
        """An 11th Software Engineering module, as if created by mistake, with marks for some students."""
        hod = User.objects.get(username="hod_ict")
        se = Module.objects.get(code="SELSD601")
        m = Module.objects.create(code="SELXX611", title="Duplicate module", credits=15, level=6, semester=2,
                                  academic_year=YEAR, department=se.department, programme=se.programme,
                                  lecturer=se.lecturer, is_compulsory=compulsory, created_by=hod)
        MarkSheet.objects.create(module=m)
        for reg in enrol:  # bypasses the 10-module limit on purpose, to reproduce existing bad data
            e = Enrollment.objects.create(student=self.student(reg), module=m)
            ModuleResult.objects.create(enrollment=e, cat=Decimal("30"), sa=Decimal("40"))
        return m

    def test_student_cannot_register_beyond_ten_modules(self):
        m = self._extra_se_module(enrol=())
        r = self.login("demo-se-001").post(reverse("academics:registration"), {"module": m.pk}, follow=True)
        self.assertContains(r, "already registered for 10 modules")
        self.assertEqual(Enrollment.objects.filter(student__reg_number="DEMO-SE-001").count(), 10)

    def test_eleven_registrations_are_not_scored(self):
        self._extra_se_module()
        p = self.run_pred("DEMO-SE-001")
        self.assertEqual(p.status, Prediction.Status.NOT_SCORED)
        self.assertIn("Too many registrations: 11 modules", p.reason)

    def test_eleventh_compulsory_module_is_refused(self):
        from academics.forms import ModuleForm
        hod = User.objects.get(username="hod_ict")
        se = Module.objects.get(code="SELSD601")
        form = ModuleForm({"code": "SELXX612", "title": "One too many", "credits": 12, "level": 6, "academic_year": YEAR,
                           "semester": 2, "programme": se.programme_id, "lecturer": se.lecturer_id,
                           "is_compulsory": "on"}, department=hod.department)
        self.assertFalse(form.is_valid())
        self.assertIn("already has 10 compulsory modules", str(form.errors))

    def test_hod_deletes_module_with_all_its_records_after_confirming(self):
        m = self._extra_se_module(enrol=("DEMO-SE-001", "DEMO-SE-002"))
        pending = self.run_pred("DEMO-SE-003")  # unaffected student
        hod = self.login("hod_ict")
        self.assertContains(hod.get(reverse("academics:module_delete", args=[m.pk])), "DEMO-SE-002")
        # Wrong confirmation code: nothing is deleted.
        hod.post(reverse("academics:module_delete", args=[m.pk]), {"reason": "Created twice by mistake", "confirm_code": "NOPE"})
        self.assertTrue(Module.objects.filter(pk=m.pk).exists())
        # A reason is required.
        hod.post(reverse("academics:module_delete", args=[m.pk]), {"reason": "", "confirm_code": "SELXX611"})
        self.assertTrue(Module.objects.filter(pk=m.pk).exists())
        r = hod.post(reverse("academics:module_delete", args=[m.pk]), {"reason": "Created twice by mistake",
                                                                       "confirm_code": "selxx611"})
        self.assertRedirects(r, reverse("academics:module_list"))
        self.assertFalse(Module.objects.filter(pk=m.pk).exists())
        self.assertFalse(Enrollment.objects.filter(module_id=m.pk).exists())
        self.assertFalse(MarkSheet.objects.filter(module_id=m.pk).exists())
        self.assertEqual(Enrollment.objects.filter(student__reg_number="DEMO-SE-001").count(), 10)
        entry = AuditLog.objects.get(action="MODULE_DELETE")
        self.assertEqual(entry.details["module_code"], "SELXX611")
        self.assertEqual(entry.details["marks"], 2)
        self.assertEqual(sorted(entry.details["students"]), ["DEMO-SE-001", "DEMO-SE-002"])
        pending.refresh_from_db()
        self.assertEqual(pending.status, Prediction.Status.PENDING)
        # Back to 10 modules: the student is scored again, with no module or credit warnings.
        p = self.run_pred("DEMO-SE-001")
        self.assertEqual(p.status, Prediction.Status.PENDING)
        self.assertFalse([w for w in p.drift_warnings if "modules" in w or "credits" in w])

    def test_pending_prediction_becomes_stale_when_its_module_is_deleted(self):
        m = self._extra_se_module(enrol=())
        p = self.run_pred("DEMO-SE-001")
        Enrollment.objects.create(student=self.student("DEMO-SE-001"), module=m)
        p.status = Prediction.Status.PENDING
        p.save(update_fields=["status"])
        self.login("hod_ict").post(reverse("academics:module_delete", args=[m.pk]),
                                   {"reason": "Created twice by mistake", "confirm_code": "SELXX611"})
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.STALE)
        self.assertIn("SELXX611 was deleted", p.reason)

    def test_only_owning_hod_and_admin_can_delete(self):
        m = self._extra_se_module(enrol=())
        url = reverse("academics:module_delete", args=[m.pk])
        for username in ("hod_eng", "lect_bob", "registrar1", "demo-se-001"):
            self.assertEqual(self.login(username).post(url, {"reason": "x" * 12, "confirm_code": "SELXX611"}).status_code,
                             403, username)
        self.assertTrue(Module.objects.filter(pk=m.pk).exists())
        self.assertEqual(self.login("admin1").get(url).status_code, 200)

    def test_published_decision_blocks_hod_and_admin_delete_withdraws_it(self):
        m = self._extra_se_module(enrol=())
        s = self.student("DEMO-SE-004")
        p = self.run_pred("DEMO-SE-004")
        self.login("registrar1").post(reverse("predictions:detail", args=[p.pk]),
                                      {"action": "confirm", "note": "Checked records", "final_outcome": p.predicted_label})
        self.login("admin1").post(reverse("predictions:detail", args=[p.pk]), {"action": "approve", "note": "Board approved"})
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.APPROVED)
        Enrollment.objects.create(student=s, module=m)
        data = {"reason": "Created twice by mistake", "confirm_code": "SELXX611"}
        self.login("hod_ict").post(reverse("academics:module_delete", args=[m.pk]), data)
        self.assertTrue(Module.objects.filter(pk=m.pk).exists())
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.APPROVED)
        self.login("admin1").post(reverse("academics:module_delete", args=[m.pk]), data)
        self.assertFalse(Module.objects.filter(pk=m.pk).exists())
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.STALE)
        self.assertTrue(AuditLog.objects.filter(action="PREDICTION_WITHDRAWN").exists())
        self.assertIn("not published yet", self.login("demo-se-004").get(reverse("academics:my_results")).content.decode())


class _TagChecker(HTMLParser):
    VOID = {"br", "img", "input", "meta", "link", "hr", "source", "col", "area", "base", "wbr", "path", "circle",
            "rect", "line", "polyline", "polygon", "use", "stop"}

    def __init__(self):
        super().__init__()
        self.stack, self.errors = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"line {self.getpos()[0]}: </{tag}> while <{self.stack[-1] if self.stack else '-'}> is open")
            if tag in self.stack:
                del self.stack[len(self.stack) - 1 - self.stack[::-1].index(tag):]
        else:
            self.stack.pop()


@override_settings(SHOW_DEMO_TOOLS=True)
class LayoutTests(Base):
    """Every page renders well-formed HTML, so no page can close the layout early and overlap the header."""

    def _check(self, client, url):
        r = client.get(url)
        self.assertEqual(r.status_code, 200, url)
        checker = _TagChecker()
        checker.feed(r.content.decode())
        self.assertEqual(checker.errors, [], url)
        self.assertEqual(checker.stack, [], url)

    def test_every_page_for_every_role_is_well_formed(self):
        se = Module.objects.get(code="SELSD601")
        pred = self.run_pred("DEMO-SE-001")
        batch = PredictionBatch.objects.create(scope="test", created_by=User.objects.get(username="registrar1"))
        pages = {
            "admin1": [reverse("dashboard:home"), reverse("predictions:list"), reverse("predictions:list") + "?status=CONFIRMED",
                       reverse("predictions:detail", args=[pred.pk]), reverse("predictions:model_health"),
                       reverse("predictions:rules"), reverse("predictions:batch_new"), reverse("academics:roster_list"),
                       reverse("academics:roster_detail", args=[se.pk]), reverse("academics:forwarded"),
                       reverse("academics:module_delete", args=[se.pk]), reverse("dashboard:reset_test_data"), reverse("accounts:user_list"),
                       reverse("accounts:user_create"), reverse("accounts:audit_log"), reverse("accounts:password_change"),
                       reverse("accounts:user_edit", args=[User.objects.get(username="lect_bob").pk])],
            "registrar1": [reverse("dashboard:home"), reverse("predictions:list") + "?status=CONFIRMED",
                           reverse("predictions:list") + "?status=", reverse("predictions:detail", args=[pred.pk]),
                           reverse("predictions:batch_detail", args=[batch.pk]),
                           reverse("academics:student_list"), reverse("academics:student_create"),
                           reverse("academics:student_detail", args=[self.student("DEMO-SE-001").pk])],
            "hod_ict": [reverse("dashboard:home"), reverse("academics:module_list"), reverse("academics:module_create"),
                        reverse("academics:module_edit", args=[se.pk]), reverse("academics:review_list"),
                        reverse("academics:review_detail", args=[se.pk]), reverse("academics:module_delete", args=[se.pk])],
            "lect_bob": [reverse("dashboard:home"), reverse("academics:my_modules"), reverse("academics:marks", args=[se.pk])],
            "demo-se-001": [reverse("dashboard:home"), reverse("academics:registration"), reverse("academics:my_results")],
        }
        for username, urls in pages.items():
            c = self.login(username)
            for url in urls:
                with self.subTest(user=username, url=url):
                    self._check(c, url)
        self._check(Client(), reverse("login"))


class DemoToolsTests(Base):
    """SHOW_DEMO_TOOLS in .env controls the module delete buttons and the "Reset test data" page."""

    def _new_se_student(self):
        se = self.student("DEMO-SE-001")
        u = User.objects.create_user(username="demo-se-099", password=TEST_PASSWORD, role=Role.STUDENT,
                                     first_name="New", last_name="Student")
        return Student.objects.create(user=u, reg_number="DEMO-SE-099", programme=se.programme, level=se.level,
                                      academic_year=se.academic_year, is_synthetic=True)

    @override_settings(SHOW_DEMO_TOOLS=False)
    def test_tools_are_hidden_and_unreachable_when_off(self):
        m = Module.objects.get(code="SELSD601")
        hod, admin = self.login("hod_ict"), self.login("admin1")
        self.assertNotContains(hod.get(reverse("academics:module_list")), "bi-trash")
        self.assertNotContains(admin.get(reverse("academics:roster_list")), "bi-trash")
        self.assertNotContains(admin.get(reverse("dashboard:home")), "Reset test data")
        self.assertEqual(hod.get(reverse("academics:module_delete", args=[m.pk])).status_code, 404)
        self.assertEqual(admin.post(reverse("dashboard:reset_test_data"),
                                    {"confirm_word": "RESET", "reason": "Rehearsal reset"}).status_code, 404)
        self.assertTrue(ModuleResult.objects.filter(final__isnull=False).exists())

    @override_settings(SHOW_DEMO_TOOLS=True)
    def test_tools_show_when_on_and_reset_is_admin_only(self):
        self.assertContains(self.login("hod_ict").get(reverse("academics:module_list")), "bi-trash")
        self.assertContains(self.login("admin1").get(reverse("dashboard:home")), "Reset test data")
        for username in ("registrar1", "hod_ict", "lect_bob", "demo-se-001"):
            r = self.login(username).post(reverse("dashboard:reset_test_data"),
                                          {"confirm_word": "RESET", "reason": "Rehearsal reset"})
            self.assertEqual(r.status_code, 403, username)
        self.assertTrue(ModuleResult.objects.filter(final__isnull=False).exists())

    @override_settings(SHOW_DEMO_TOOLS=True)
    def test_reset_reopens_modules_and_keeps_registrations(self):
        newcomer = self._new_se_student()
        m = Module.objects.get(code="SELSD601")
        self.assertEqual(m.marksheet.status, MarkSheet.Status.FORWARDED)
        c = self.login("demo-se-099")
        self.assertContains(c.post(reverse("academics:registration"), {"module": m.pk}, follow=True), "is closed")
        self.run_pred("DEMO-SE-001")
        admin = self.login("admin1")
        url = reverse("dashboard:reset_test_data")
        admin.post(url, {"confirm_word": "nope", "reason": "Rehearsal reset"})
        admin.post(url, {"confirm_word": "RESET", "reason": "short"})
        self.assertTrue(Prediction.objects.exists())
        regs, modules, students = Enrollment.objects.count(), Module.objects.count(), Student.objects.count()
        r = admin.post(url, {"confirm_word": "reset", "reason": "Rehearsal before the presentation"}, follow=True)
        self.assertContains(r, "Test data reset")
        self.assertFalse(Prediction.objects.exists() or PredictionDecision.objects.exists()
                         or PredictionBatch.objects.exists() or YearRecord.objects.exists())
        self.assertFalse(ModuleResult.objects.filter(cat__isnull=False).exists())
        self.assertFalse(ModuleResult.objects.filter(final__isnull=False).exists())
        self.assertFalse(MarkSheet.objects.exclude(status=MarkSheet.Status.DRAFT).exists())
        self.assertEqual((Enrollment.objects.count(), Module.objects.count(), Student.objects.count()),
                         (regs, modules, students))
        entry = AuditLog.objects.filter(action="TEST_DATA_RESET").get()
        self.assertEqual(entry.actor.username, "admin1")
        self.assertEqual(entry.details["reason"], "Rehearsal before the presentation")
        # The newcomer can now register, and the lecturer can enter marks again.
        c.post(reverse("academics:registration"), {"module": m.pk})
        self.assertTrue(Enrollment.objects.filter(student=newcomer, module=m).exists())
        e = Enrollment.objects.get(student=self.student("DEMO-SE-001"), module=m)
        self.login("lect_bob").post(reverse("academics:marks", args=[m.pk]),
                                    {f"cat_{e.pk}": "30", f"sa_{e.pk}": "40", "action": "save"})
        self.assertEqual(ModuleResult.objects.get(enrollment=e).final, Decimal("70.0"))

    @override_settings(SHOW_DEMO_TOOLS=True)
    def test_reset_can_also_remove_registrations(self):
        self.login("admin1").post(reverse("dashboard:reset_test_data"),
                                  {"confirm_word": "RESET", "reason": "Start registration again", "clear_registrations": "1"})
        self.assertFalse(Enrollment.objects.exists() or ModuleResult.objects.exists())
        self.assertEqual(Module.objects.count(), 19)
        self.assertEqual(Student.objects.count(), 20)
        self.assertTrue(AuditLog.objects.get(action="TEST_DATA_RESET").details["clear_registrations"])


@override_settings(DEFAULT_ACCOUNT_PASSWORD="Start-Pass-Test-2026")
class AccountStartTests(Base):
    """New accounts get the starting password from .env, and must choose their own in a blocking pop-up."""

    def test_admin_creates_staff_without_typing_a_password(self):
        r = self.login("admin1").post(reverse("accounts:user_create"), {
            "first_name": "New", "last_name": "Mukamana", "email": "", "role": "LECTURER",
            "department": User.objects.get(username="lect_bob").department_id, "is_active": "on"})
        self.assertRedirects(r, reverse("accounts:user_list"))
        u = User.objects.get(username="mukamana")  # made from the last name, nothing typed
        self.assertTrue(u.check_password("Start-Pass-Test-2026"))
        self.assertTrue(u.must_change_password)

    def test_registrar_creates_student_without_typing_a_password(self):
        se = self.student("DEMO-SE-001")
        r = self.login("registrar1").post(reverse("academics:student_create"), {
            "first_name": "Ada", "last_name": "Testère", "email": "", "reg_number": "DEMO-SE-050",
            "programme": se.programme_id, "level": se.level, "academic_year": YEAR})
        u = User.objects.get(username="testere")
        self.assertRedirects(r, reverse("academics:student_detail", args=[u.student_profile.pk]))
        self.assertTrue(u.check_password("Start-Pass-Test-2026") and u.must_change_password)

    def test_first_sign_in_popup_blocks_until_a_new_password_is_set(self):
        u = User.objects.get(username="lect_bob")
        u.set_password("Start-Pass-Test-2026"); u.must_change_password = True; u.save()
        c = self.login("lect_bob")
        self.assertRedirects(c.get(reverse("academics:my_modules")), reverse("dashboard:home"))
        self.assertContains(c.get(reverse("dashboard:home")), "firstPasswordModal")
        url = reverse("accounts:first_password")
        c.post(url, {"new_password1": "Start-Pass-Test-2026", "new_password2": "Start-Pass-Test-2026"})
        u.refresh_from_db()
        self.assertTrue(u.must_change_password)
        c.post(url, {"new_password1": "Bob-Own-Secret-77", "new_password2": "Bob-Own-Secret-77"})
        u.refresh_from_db()
        self.assertFalse(u.must_change_password)
        self.assertTrue(u.check_password("Bob-Own-Secret-77"))
        self.assertEqual(c.get(reverse("academics:my_modules")).status_code, 200)
        self.assertNotContains(c.get(reverse("dashboard:home")), "firstPasswordModal")

    def test_admin_reset_gives_the_starting_password(self):
        u = User.objects.get(username="lect_bob")
        self.login("admin1").post(reverse("accounts:user_reset_password", args=[u.pk]))
        u.refresh_from_db()
        self.assertTrue(u.check_password("Start-Pass-Test-2026") and u.must_change_password)

    def test_keep_me_signed_in(self):
        c = Client()
        c.post(reverse("login"), {"username": "admin1", "password": TEST_PASSWORD, "remember": "on"})
        self.assertEqual(c.session.get_expiry_age(), settings.REMEMBER_ME_DAYS * 86400)
        self.assertFalse(c.session.get_expire_at_browser_close())
        c2 = Client()
        c2.post(reverse("login"), {"username": "admin1", "password": TEST_PASSWORD})
        self.assertTrue(c2.session.get_expire_at_browser_close())


class DisplayTests(Base):
    def test_modules_show_code_and_title(self):
        r = self.login("lect_bob").get(reverse("academics:my_modules"))
        self.assertContains(r, 'title="SELSD601 (Software Design Patterns)"')
        self.assertContains(r, '<span class="mod-title">(Software Design Patterns)</span>', html=False)

    def test_filters_list_each_value_once(self):
        r = self.login("hod_ict").get(reverse("academics:module_list"))
        self.assertEqual(r.content.decode().count(f'<option value="{YEAR}"'), 1)
        r = self.login("registrar1").get(reverse("academics:forwarded"))
        html = r.content.decode()
        self.assertEqual(html.count('<option value="SELSD601"'), 1)
        self.assertIn("SELSD601 (Software Design Patterns)", html)

    def test_lecturer_marks_page_has_filters(self):
        m = Module.objects.get(code="SELSD601")
        r = self.login("lect_bob").get(reverse("academics:marks", args=[m.pk]))
        self.assertContains(r, "data-marks-filter")
        self.assertContains(r, 'data-search="demo-se-001')


class SeedAndClearTests(Base):
    def test_seed_file_creates_staff_only(self):
        from accounts.management.commands.seed_users import DEFAULT_FILE, load_seed
        data = load_seed(DEFAULT_FILE)
        roles = {u["role"] for u in data["users"]}
        self.assertEqual(roles, {Role.ADMIN, Role.REGISTRAR, Role.HOD, Role.LECTURER})
        self.assertFalse(any("student" in u for u in data["users"]))

    def test_seed_users_refuses_student_entries(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        f = d / "users.json"
        f.write_text(json.dumps({"departments": [], "users": [
            {"username": "kid1", "role": "STUDENT", "student": {"reg_number": "X1", "programme": "IT", "level": 6}}]}))
        with self.assertRaises(CommandError):
            call_command("seed_users", file=str(f), password=TEST_PASSWORD, stdout=io.StringIO())
        self.assertFalse(User.objects.filter(username="kid1").exists())

    def test_clear_demo_records_keeps_staff_departments_and_audit_log(self):
        # Give the data a published prediction with a review so every table has rows to clear.
        registrar = self.login("registrar1")
        registrar.post(reverse("predictions:run", args=[self.student("DEMO-SE-001").pk]))
        self.assertTrue(Prediction.objects.exists())
        staff = set(User.objects.exclude(role=Role.STUDENT).values_list("username", flat=True))
        audit_before = AuditLog.objects.count()
        depts, progs = Department.objects.count(), Programme.objects.count()

        out = io.StringIO()
        call_command("clear_demo_records", yes=True, stdout=out)

        for model in (PredictionDecision, Prediction, PredictionBatch, ModuleResult, MarkSheet, YearRecord,
                      Enrollment, Module, Student):
            self.assertEqual(model.objects.count(), 0, model.__name__)
        self.assertFalse(User.objects.filter(role=Role.STUDENT).exists())
        self.assertEqual(set(User.objects.values_list("username", flat=True)), staff)
        self.assertEqual((Department.objects.count(), Programme.objects.count()), (depts, progs))
        self.assertEqual(AuditLog.objects.count(), audit_before + 1)
        self.assertTrue(AuditLog.objects.filter(action="CLEAR_DEMO_RECORDS").exists())
        self.assertIn("Students", out.getvalue())

    def test_clear_demo_records_needs_confirmation_and_dry_run_deletes_nothing(self):
        before = Student.objects.count()
        call_command("clear_demo_records", dry_run=True, stdout=io.StringIO())
        self.assertEqual(Student.objects.count(), before)
        with mock.patch("builtins.input", return_value="no"):
            with self.assertRaises(CommandError):
                call_command("clear_demo_records", stdout=io.StringIO())
        self.assertEqual(Student.objects.count(), before)
        with mock.patch("builtins.input", return_value=connections["default"].settings_dict["NAME"]):
            call_command("clear_demo_records", stdout=io.StringIO())
        self.assertEqual(Student.objects.count(), 0)


class AuditTests(Base):
    def test_login_and_workflow_actions_are_audited(self):
        Client().post(reverse("login"), {"username": "admin1", "password": TEST_PASSWORD})
        Client().post(reverse("login"), {"username": "admin1", "password": "wrong-password"})
        self.run_pred("DEMO-SE-001")
        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertTrue({"LOGIN", "LOGIN_FAILED", "PREDICTION_RUN"} <= actions)


class ModelExplanationTests(Base):
    """Model health tables, the confidence level and the rules page come from real data, not typed numbers."""

    def test_confidence_bands_follow_settings(self):
        from dashboard.templatetags.ui import confidence_band
        self.assertEqual(confidence_band(0.92)[0], "High")
        self.assertEqual(confidence_band(0.80)[0], "High")
        self.assertEqual(confidence_band(0.79)[0], "Medium")
        self.assertEqual(confidence_band(0.60)[0], "Medium")
        self.assertEqual(confidence_band(0.59)[0], "Low")

    def test_model_health_explains_comparison_and_confusion_matrix(self):
        report = json.loads((settings.MODEL_METADATA_PATH.parent / "training_report.json").read_text())
        selected = report["selected_model"]
        row = next(m for m in report["model_comparison"] if m["model"] == selected)
        html = self.login("registrar1").get(reverse("predictions:model_health")).content.decode()
        for text in ("Accuracy", "Recall (macro)", "F1-score (macro)", "Selected", "Confusion matrix",
                     "How to read", f"Why {selected}", f"{row['cv_f1_macro']:.3f}", f"{row['cv_accuracy']:.3f}"):
            self.assertIn(text, html)
        cm = report["test_metrics"]["confusion_matrix"]["matrix"]
        self.assertIn(f">{sum(map(sum, cm))}<", html.replace(" ", ""))

    def test_prediction_page_shows_confidence_level(self):
        p = self.run_pred("DEMO-SE-001")
        html = self.login("registrar1").get(reverse("predictions:detail", args=[p.pk])).content.decode()
        self.assertIn("Prediction confidence", html)
        self.assertIn(f"{round(p.top_score * 100)}%", html)
        self.assertRegex(html, r"(High|Medium|Low) confidence")

    def test_rules_page_lists_rules_from_settings_and_training(self):
        meta = json.loads(settings.MODEL_METADATA_PATH.read_text())
        html = self.login("admin1").get(reverse("predictions:rules")).content.decode()
        for text in ("Conditions before scoring", "exactly 10", "Attendance", "Confidence levels",
                     "Never used by the model", "NOT_SCORED"):
            self.assertIn(text, html)
        att = meta["training"]["feature_stats"]["attendance"]
        self.assertIn(f"{att['min']:g}", html)
        for other in ("registrar1", "hod_ict", "lect_alice", "demo-it-001"):
            self.assertEqual(self.login(other).get(reverse("predictions:rules")).status_code, 403, other)


class BriefAcceptanceTests(Base):
    """Section 13 'Additional acceptance tests' of the brief, one test per bullet that was not covered above."""
    _create_rm610 = LecturerAndHodWorkflowTests._create_rm610

    def _registered_draft(self, reg="DEMO-IT-001"):
        m = self._create_rm610()
        s = self.student(reg)
        self.login(reg.lower()).post(reverse("academics:registration"), {"module": m.pk})
        e = Enrollment.objects.get(student=s, module=m)
        self.login("lect_alice").post(reverse("academics:marks", args=[m.pk]),
                                      {f"cat_{e.pk}": "33", f"sa_{e.pk}": "44", "action": "save"})
        return m, e

    def test_hod_cannot_forward_draft_marks(self):
        m, _ = self._registered_draft()
        self.login("hod_ict").post(reverse("academics:review_detail", args=[m.pk]), {"action": "forward"})
        self.assertEqual(MarkSheet.objects.get(module=m).status, MarkSheet.Status.DRAFT)

    def test_hod_cannot_forward_another_departments_marks(self):
        m, e = self._registered_draft()
        self.login("lect_alice").post(reverse("academics:marks", args=[m.pk]),
                                      {f"cat_{e.pk}": "33", f"sa_{e.pk}": "44", "action": "submit"})
        r = self.login("hod_eng").post(reverse("academics:review_detail", args=[m.pk]), {"action": "forward"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(MarkSheet.objects.get(module=m).status, MarkSheet.Status.SUBMITTED)

    def test_prediction_rejected_while_a_mark_is_draft(self):
        self._registered_draft("DEMO-IT-002")
        p = self.run_pred("DEMO-IT-002")
        self.assertEqual(p.status, Prediction.Status.NOT_SCORED)
        self.assertFalse(p.predicted_label)
        self.assertTrue(p.reason)

    def test_forwarded_marks_screen_shows_cat_exam_and_final(self):
        m, e = self._registered_draft()
        self.login("lect_alice").post(reverse("academics:marks", args=[m.pk]),
                                      {f"cat_{e.pk}": "33", f"sa_{e.pk}": "44", "action": "submit"})
        self.login("hod_ict").post(reverse("academics:review_detail", args=[m.pk]), {"action": "forward"})
        for who in ("registrar1", "admin1"):
            html = self.login(who).get(reverse("academics:forwarded")).content.decode()
            self.assertIn("ITLRM610", html)
            for value in ("33", "44", "77"):
                self.assertIn(value, html)

    def test_admin_cannot_approve_own_prediction_before_registrar_confirms(self):
        p = self.run_pred("DEMO-SE-004", who="admin1")
        self.assertEqual(p.status, Prediction.Status.PENDING)
        self.login("admin1").post(reverse("predictions:detail", args=[p.pk]), {"action": "approve", "note": "ok"})
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.PENDING)
        self.assertIsNone(p.published_at)

    def test_returned_marks_reopen_and_invalidate_unapproved_prediction(self):
        p = self.run_pred("DEMO-SE-005")
        self.assertEqual(p.status, Prediction.Status.PENDING)
        module = Enrollment.objects.filter(student=p.student).first().module
        MarkSheet.objects.filter(module=module).update(status=MarkSheet.Status.SUBMITTED)
        hod_user = User.objects.filter(role=Role.HOD, department=module.programme.department).first()
        self.login(hod_user.username).post(reverse("academics:review_detail", args=[module.pk]),
                                           {"action": "return", "reason": "Recheck one exam mark."})
        self.assertEqual(MarkSheet.objects.get(module=module).status, MarkSheet.Status.RETURNED)
        p.refresh_from_db()
        self.assertEqual(p.status, Prediction.Status.STALE)

    def test_student_sees_no_other_students_data(self):
        r = self.login("demo-se-001").get(reverse("academics:student_detail", args=[self.student("DEMO-SE-002").pk]))
        self.assertEqual(r.status_code, 403)
        r = self.login("demo-se-001").get(reverse("academics:roster_list"))
        self.assertEqual(r.status_code, 403)


@override_settings(DEFAULT_ACCOUNT_PASSWORD="Start-Pass-Test-2026")
class AccountFormTests(Base):
    """Usernames come from the last name, the Administrator cannot make students, accounts can be deactivated,
    and student counts count each student once."""

    def new_staff(self, last, role="REGISTRAR"):
        return self.login("admin1").post(reverse("accounts:user_create"), {
            "first_name": "Jean", "last_name": last, "email": "", "role": role, "is_active": "on"})

    def test_username_is_the_last_name_with_a_number_when_taken(self):
        self.new_staff("Uwase")
        self.new_staff("Uwase")
        self.new_staff("UWASE")
        made = sorted(User.objects.filter(username__startswith="uwase").values_list("username", flat=True))
        self.assertEqual(made, ["uwase", "uwase2", "uwase3"])

    def test_typed_username_is_ignored(self):
        self.login("admin1").post(reverse("accounts:user_create"), {
            "username": "chosen", "first_name": "Ann", "last_name": "Keza", "role": "REGISTRAR", "is_active": "on"})
        self.assertFalse(User.objects.filter(username="chosen").exists())
        self.assertTrue(User.objects.filter(username="keza").exists())

    def test_student_is_not_in_the_administrators_role_list(self):
        page = self.login("admin1").get(reverse("accounts:user_create")).content.decode()
        self.assertNotIn('value="STUDENT"', page)
        self.assertIn('value="LECTURER"', page)
        before = User.objects.count()
        r = self.new_staff("Zaninka", role="STUDENT")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(User.objects.count(), before)

    def test_deactivate_and_reactivate_from_the_users_list(self):
        c = self.login("admin1")
        bob = User.objects.get(username="lect_bob")
        self.assertContains(c.get(reverse("accounts:user_list") + "?q=lect_bob"),
                            reverse("accounts:user_toggle_active", args=[bob.pk]))
        c.post(reverse("accounts:user_toggle_active", args=[bob.pk]))
        bob.refresh_from_db()
        self.assertFalse(bob.is_active)
        self.assertTrue(AuditLog.objects.filter(action="USER_DEACTIVATE", object_id=str(bob.pk)).exists())
        self.assertFalse(Client().login(username="lect_bob", password=TEST_PASSWORD))
        c.post(reverse("accounts:user_toggle_active", args=[bob.pk]))
        bob.refresh_from_db()
        self.assertTrue(bob.is_active)

    def test_admin_cannot_deactivate_themself_and_others_cannot_deactivate(self):
        admin = User.objects.get(username="admin1")
        self.login("admin1").post(reverse("accounts:user_toggle_active", args=[admin.pk]))
        admin.refresh_from_db()
        self.assertTrue(admin.is_active)
        bob = User.objects.get(username="lect_bob")
        r = self.login("registrar1").post(reverse("accounts:user_toggle_active", args=[bob.pk]))
        self.assertEqual(r.status_code, 403)

    def test_lecturer_dashboard_counts_each_student_once(self):
        lect = Module.objects.exclude(lecturer=None).values("lecturer").annotate().first()["lecturer"]
        user = User.objects.get(pk=lect)
        regs = Enrollment.objects.filter(module__lecturer=user)
        students = regs.values("student").distinct().count()
        page = self.login(user.username).get(reverse("dashboard:home"))
        self.assertEqual(page.context["n_students"], students)
        self.assertIn(f"{regs.count()} module registration", page.context["sub_students"])

    def test_registrar_student_list_shows_who_registered(self):
        page = self.login("registrar1").get(reverse("academics:student_list"))
        states = {s.reg["state"] for s in page.context["t"]["page"]}
        self.assertTrue(states <= {"COMPLETE", "PARTIAL", "NONE"})
        self.assertContains(page, "Module registration")
        none = self.login("registrar1").get(reverse("academics:student_list") + "?registration=NONE")
        for s in none.context["t"]["page"]:
            self.assertEqual(Enrollment.objects.filter(student=s, module__academic_year=s.academic_year).count(), 0)


class ModuleFormTests(Base):
    def test_hod_sees_only_own_department_read_only(self):
        hod = User.objects.get(username="hod_ict")
        page = self.login("hod_ict").get(reverse("academics:module_create")).content.decode()
        self.assertIn(str(hod.department), page)
        self.assertIn('name="department_name"', page)
        self.assertRegex(page, r'<select[^>]*name="department_name"[^>]*disabled')
        for other in Department.objects.exclude(pk=hod.department_id):
            self.assertNotIn(f'<option value="{other.pk}">{other}</option>', page)
