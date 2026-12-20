"""Prediction workflow: build live inputs, score, version, mark stale, confirm, approve.

Official live marks are never imputed. When an input is missing, invalid, unsubmitted or unforwarded, or
a compulsory module is not registered, the result is NOT_SCORED with a reason the Registrar can act on.
"""
import hashlib
import json
from decimal import Decimal

import pandas as pd
from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from academics.models import Enrollment, MarkSheet, Module, Student, YearRecord
from accounts.audit import audit
from promotion_ml import predict_frame, review_action, validate_record

from . import mlservice
from .models import Prediction, PredictionBatch, PredictionDecision

ACTIVE_STATUSES = (Prediction.Status.PENDING, Prediction.Status.CONFIRMED)


class WorkflowError(Exception):
    """A business rule stopped the action; the message is shown to the user."""


def _num(v):
    if v is None:
        return None
    return float(v) if isinstance(v, Decimal) else v


def build_inputs(student: Student, academic_year: str):
    """Return (record, blockers, details) for one student-year from live, forwarded data only."""
    acad = settings.ACADEMIC_SETTINGS
    blockers = []
    enrollments = list(Enrollment.objects.filter(student=student, module__academic_year=academic_year)
                       .select_related("module", "module__marksheet", "result"))
    compulsory = Module.objects.filter(programme=student.programme, level=student.level,
                                       academic_year=academic_year, is_compulsory=True)
    registered_ids = {e.module_id for e in enrollments}
    missing_compulsory = [m.code for m in compulsory if m.id not in registered_ids]
    if missing_compulsory:
        blockers.append("Compulsory curriculum modules not registered: " + ", ".join(sorted(missing_compulsory)) + ".")
    if not enrollments:
        blockers.append("No module registrations for this academic year.")
    elif len(enrollments) < acad["REQUIRED_MODULES_PER_YEAR"]:
        blockers.append(f"Incomplete registration: {len(enrollments)} of the {acad['REQUIRED_MODULES_PER_YEAR']} "
                        "modules required for the year are registered.")
    elif len(enrollments) > acad["REQUIRED_MODULES_PER_YEAR"]:
        blockers.append(f"Too many registrations: {len(enrollments)} modules, but the model was trained on exactly "
                        f"{acad['REQUIRED_MODULES_PER_YEAR']} a year. Ask the Head of Department to delete the extra module.")

    modules, sem_points = [], {1: [0.0, 0], 2: [0.0, 0]}
    passed = failed = core_failed = earned = reg_credits = 0
    for e in enrollments:
        m = e.module
        sheet = getattr(m, "marksheet", None)
        result = getattr(e, "result", None)
        status = sheet.status if sheet else "NO MARKSHEET"
        row = {"module": m.code, "title": m.title, "semester": m.semester, "credits": m.credits, "core": m.is_core,
               "sheet_status": status, "cat": None, "sa": None, "final": None}
        reg_credits += m.credits
        if sheet is None or sheet.status != MarkSheet.Status.FORWARDED:
            label = {"DRAFT": "not yet submitted by the lecturer", "SUBMITTED": "awaiting HoD review",
                     "RETURNED": "returned to the lecturer"}.get(status, "has no marks")
            blockers.append(f"{m.code}: marks {label} (not forwarded).")
        elif result is None or result.final is None:
            blockers.append(f"{m.code}: CAT or SA mark is missing.")
        else:
            row.update(cat=_num(result.cat), sa=_num(result.sa), final=_num(result.final))
            fin = float(result.final)
            sem_points[m.semester][0] += fin * m.credits
            sem_points[m.semester][1] += m.credits
            if fin >= acad["PASS_MARK"]:
                passed += 1
                earned += m.credits
            else:
                failed += 1
                core_failed += int(m.is_core)
        modules.append(row)

    year = YearRecord.objects.filter(student=student, academic_year=academic_year).first()
    attendance = _num(year.attendance) if year else None
    repeats = year.previous_repeats if year else None
    reassess = year.reassessment_modules if year else None
    if year is None:
        blockers.append("Registrar has not entered the year record (attendance, previous repeats, reassessments).")
    else:
        if attendance is None:
            blockers.append("Attendance is missing in the year record.")
        if repeats is None:
            blockers.append("Previous repeats is missing in the year record.")
        if reassess is None:
            blockers.append("Reassessment count is missing in the year record.")

    def sem_avg(s):
        pts, cr = sem_points[s]
        return round(pts / cr, 2) if cr else None

    s1, s2 = sem_avg(1), sem_avg(2)
    record = {
        "programme": student.programme.name,
        "level": student.level,
        "semester_1_avg": s1,
        "semester_2_avg": s2,
        # Same definition as the training data (annual = mean of the two semester averages, cleaning rule C8).
        "annual_avg": round((s1 + s2) / 2, 2) if s1 is not None and s2 is not None else None,
        "registered_modules": len(enrollments),
        "passed_modules": passed,
        "failed_modules": failed,
        "registered_credits": reg_credits,
        "earned_credits": earned,
        "attendance": attendance,
        "core_modules_failed": core_failed,
        "reassessment_modules": reassess,
        "previous_repeats": repeats,
    }
    if not blockers:
        blockers.extend(validate_record(record))
    details = {"modules": modules, "pass_mark": acad["PASS_MARK"]}
    return record, blockers, details


def snapshot_hash(record: dict, details: dict) -> str:
    payload = json.dumps({"record": record, "details": details}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def _next_version(student, academic_year):
    current = (Prediction.objects.select_for_update().filter(student=student, academic_year=academic_year)
               .aggregate(v=Max("version"))["v"])
    return (current or 0) + 1


@transaction.atomic
def run_prediction(student: Student, academic_year: str, user, request=None, batch=None) -> Prediction:
    """Score one student-year. Always records a versioned Prediction (SCORED or NOT_SCORED)."""
    Student.objects.select_for_update().get(pk=student.pk)  # serialise concurrent runs for one student
    pipeline, meta = mlservice.get_model()  # raises ModelArtifactError: no prediction is recorded
    record, blockers, details = build_inputs(student, academic_year)
    h = snapshot_hash(record, details)
    # Earlier pending/confirmed recommendations are superseded by this new version.
    for old in Prediction.objects.filter(student=student, academic_year=academic_year, status__in=ACTIVE_STATUSES):
        _mark_stale(old, "Superseded by a newer prediction run.", user)
    pred = Prediction(student=student, academic_year=academic_year, version=_next_version(student, academic_year),
                      batch=batch, input_snapshot={"record": record, "details": details}, input_hash=h,
                      model_version=meta["model_version"], model_sha256=meta["artifact_sha256"], requested_by=user)
    if blockers:
        pred.status = Prediction.Status.NOT_SCORED
        pred.reason = " ".join(blockers)
    else:
        out = predict_frame(pipeline, pd.DataFrame([record])).iloc[0]
        if out["status"] != "SCORED":
            pred.status, pred.reason = Prediction.Status.NOT_SCORED, out["reason"]
        else:
            labels = meta["class_labels"]
            pred.scores = {lab: round(float(out[f"score_{lab}"]), 4) for lab in labels}
            pred.predicted_label = out["predicted_label"]
            pred.top_score = max(pred.scores.values())
            pred.review_action = review_action(pred.predicted_label, pred.top_score)
            pred.drift_warnings = mlservice.drift_warnings(record, meta)
            pred.status = Prediction.Status.PENDING
    pred.save()
    audit(request, "PREDICTION_RUN", f"{student.reg_number} v{pred.version}: {pred.status} {pred.predicted_label}".strip(),
          obj=pred, user=user, status=pred.status, label=pred.predicted_label, reason=pred.reason,
          model_version=pred.model_version, batch=batch.pk if batch else None)
    return pred


def run_batch(students, academic_year, user, scope, request=None):
    """Score the eligible students of a selection and skip the rest.

    A student is eligible when the live inputs are complete: all compulsory modules registered, exactly the
    required number of modules, every mark forwarded by the HoD, and the Registrar's year record saved. Only
    eligible students get a prediction. The others are listed in the batch report with the reasons, so the
    Registrar knows what to fix; nothing is recorded for them and nothing is imputed.
    """
    mlservice.get_model()  # fail fast before creating a batch if the model is unusable
    with transaction.atomic():
        batch = PredictionBatch.objects.create(created_by=user, scope=scope)
    results, skipped = [], []
    for s in students:
        _record, blockers, _details = build_inputs(s, academic_year)
        if blockers:
            skipped.append({"student_id": s.pk, "reg_number": s.reg_number, "name": s.user.get_full_name(),
                            "programme": s.programme.name, "level": s.level, "reasons": blockers})
            continue
        results.append(run_prediction(s, academic_year, user, request=request, batch=batch))
    with transaction.atomic():
        batch.total = len(students)
        batch.scored = sum(1 for p in results if p.status == Prediction.Status.PENDING)
        batch.not_scored = batch.total - batch.scored
        batch.skipped = skipped
        batch.save()
        audit(request, "PREDICTION_BATCH", f"Batch {batch.pk}: {batch.scored} predicted, {len(skipped)} skipped "
              "(conditions not met)", obj=batch, user=user, scope=scope,
              skipped=[x["reg_number"] for x in skipped])
    return batch


def _mark_stale(pred, reason, user=None, request=None):
    pred.status = Prediction.Status.STALE
    pred.reason = reason
    pred.save(update_fields=["status", "reason"])
    PredictionDecision.objects.create(prediction=pred, actor=user, action=PredictionDecision.Action.STALE, note=reason)
    audit(request, "PREDICTION_STALE", f"{pred.student.reg_number} v{pred.version} marked stale", obj=pred, user=user,
          reason=reason)


def mark_student_year_stale(student, academic_year, reason, user=None, request=None):
    """Called whenever marks, registrations or year inputs change for a student-year."""
    count = 0
    for p in Prediction.objects.filter(student=student, academic_year=academic_year, status__in=ACTIVE_STATUSES):
        _mark_stale(p, reason, user, request)
        count += 1
    return count


def withdraw_published(pred, reason, user=None, request=None):
    """Administrator only: take back a published decision whose inputs no longer exist (e.g. a deleted module).

    The record, its input snapshot and its decision history are kept; it is marked STALE so the student no
    longer sees it as official, and a new prediction has to be run, confirmed and approved again.
    """
    if pred.status != Prediction.Status.APPROVED:
        return 0
    audit(request, "PREDICTION_WITHDRAWN", f"{pred.student.reg_number} v{pred.version} published decision withdrawn",
          obj=pred, user=user, reason=reason)
    _mark_stale(pred, reason, user, request)
    return 1


def mark_module_stale(module, reason, user=None, request=None):
    total = 0
    for e in module.enrollments.select_related("student"):
        total += mark_student_year_stale(e.student, module.academic_year, reason, user, request)
    return total


STALE_MESSAGE = ("The marks or records changed after this prediction, so it is now stale. "
                 "Run a new prediction before deciding.")


def _ensure_fresh(pred_id, user, request):
    """Re-check the stored snapshot against live data in its own savepoint, so a stale mark is kept even
    though the decision is refused."""
    with transaction.atomic():
        pred = Prediction.objects.select_for_update().select_related("student").get(pk=pred_id)
        if pred.status not in ACTIVE_STATUSES:
            return
        record, blockers, details = build_inputs(pred.student, pred.academic_year)
        if not blockers and snapshot_hash(record, details) == pred.input_hash:
            return
        _mark_stale(pred, "Inputs changed after this prediction was made. Run a new prediction.", user, request)
    raise WorkflowError(STALE_MESSAGE)


def registrar_confirm(pred_id, user, evidence, final_outcome, request=None):
    _ensure_fresh(pred_id, user, request)
    return _registrar_confirm(pred_id, user, evidence, final_outcome, request)


@transaction.atomic
def _registrar_confirm(pred_id, user, evidence, final_outcome, request=None):
    pred = Prediction.objects.select_for_update().select_related("student").get(pk=pred_id)
    if pred.status != Prediction.Status.PENDING:
        raise WorkflowError(f"Only predictions awaiting the Registrar can be confirmed (this one is {pred.get_status_display().lower()}).")
    if not evidence.strip():
        raise WorkflowError("Evidence is required to confirm.")
    final_outcome = final_outcome or pred.predicted_label
    if final_outcome not in ("PROMOTED", "REPEAT", "REVIEW"):
        raise WorkflowError("Choose a valid outcome.")
    pred.status = Prediction.Status.CONFIRMED
    pred.final_outcome = final_outcome
    pred.confirmed_by, pred.confirmed_at = user, timezone.now()
    pred.save()
    PredictionDecision.objects.create(prediction=pred, actor=user, action=PredictionDecision.Action.CONFIRM,
                                      note=evidence.strip(), final_outcome=final_outcome)
    audit(request, "PREDICTION_CONFIRM", f"{pred.student.reg_number} v{pred.version} confirmed as {final_outcome}",
          obj=pred, user=user, overridden=final_outcome != pred.predicted_label)
    return pred


@transaction.atomic
def registrar_return(pred_id, user, evidence, request=None):
    pred = Prediction.objects.select_for_update().select_related("student").get(pk=pred_id)
    if pred.status != Prediction.Status.PENDING:
        raise WorkflowError("Only predictions awaiting the Registrar can be returned.")
    if not evidence.strip():
        raise WorkflowError("Evidence is required to return a prediction.")
    pred.status = Prediction.Status.RETURNED
    pred.reason = f"Returned by Registrar: {evidence.strip()}"
    pred.save()
    PredictionDecision.objects.create(prediction=pred, actor=user, action=PredictionDecision.Action.REGISTRAR_RETURN,
                                      note=evidence.strip())
    audit(request, "PREDICTION_RETURN", f"{pred.student.reg_number} v{pred.version} returned by Registrar", obj=pred, user=user)
    return pred


def admin_approve(pred_id, user, justification, request=None):
    _ensure_fresh(pred_id, user, request)
    return _admin_approve(pred_id, user, justification, request)


@transaction.atomic
def _admin_approve(pred_id, user, justification, request=None):
    pred = Prediction.objects.select_for_update().select_related("student").get(pk=pred_id)
    if pred.status != Prediction.Status.CONFIRMED or not pred.confirmed_at:
        raise WorkflowError("The Administrator can only approve outcomes the Registrar has confirmed.")
    if not justification.strip():
        raise WorkflowError("A justification is required to approve.")
    pred.status = Prediction.Status.APPROVED
    pred.published_by, pred.published_at = user, timezone.now()
    pred.save()
    PredictionDecision.objects.create(prediction=pred, actor=user, action=PredictionDecision.Action.APPROVE,
                                      note=justification.strip(), final_outcome=pred.final_outcome)
    audit(request, "PREDICTION_PUBLISH", f"{pred.student.reg_number} {pred.academic_year} published as {pred.final_outcome}",
          obj=pred, user=user)
    return pred


@transaction.atomic
def admin_return(pred_id, user, justification, request=None):
    pred = Prediction.objects.select_for_update().select_related("student").get(pk=pred_id)
    if pred.status != Prediction.Status.CONFIRMED:
        raise WorkflowError("The Administrator can only return outcomes the Registrar has confirmed.")
    if not justification.strip():
        raise WorkflowError("A justification is required to return.")
    pred.status = Prediction.Status.RETURNED
    pred.reason = f"Returned by Administrator: {justification.strip()}"
    pred.save()
    PredictionDecision.objects.create(prediction=pred, actor=user, action=PredictionDecision.Action.ADMIN_RETURN,
                                      note=justification.strip())
    audit(request, "PREDICTION_ADMIN_RETURN", f"{pred.student.reg_number} v{pred.version} returned by Administrator",
          obj=pred, user=user)
    return pred


def published_prediction(student, academic_year):
    return (Prediction.objects.filter(student=student, academic_year=academic_year, status=Prediction.Status.APPROVED)
            .order_by("-version").first())


def latest_prediction(student, academic_year):
    return Prediction.objects.filter(student=student, academic_year=academic_year).order_by("-version").first()
