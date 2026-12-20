"""Academic workflow rules: registration, mark entry, submission, HoD review and Registrar inputs.

Every function runs in a transaction, checks ownership in the backend and writes an audit entry.
"""
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.audit import audit
from accounts.models import Role
from predictions.models import Prediction
from predictions.services import (ACTIVE_STATUSES, WorkflowError, mark_module_stale, mark_student_year_stale,
                                  withdraw_published)

from .models import Enrollment, MarkSheet, Module, ModuleResult, YearRecord


def lecturer_owns(user, module):
    return user.role == Role.LECTURER and module.lecturer_id == user.id


def hod_owns(user, module):
    return user.role == Role.HOD and user.department_id is not None and module.department_id == user.department_id


def sheet_for(module):
    sheet, _ = MarkSheet.objects.get_or_create(module=module)
    return sheet


@transaction.atomic
def register_student(student, module, request=None):
    module = Module.objects.select_for_update().get(pk=module.pk)
    if not student.eligible_modules().filter(pk=module.pk).exists():
        raise WorkflowError("You can only register for modules of your own programme, level and academic year.")
    if Enrollment.objects.filter(student=student, module=module).exists():
        raise WorkflowError(f"You are already registered for {module.code}.")
    sheet = getattr(module, "marksheet", None)
    if sheet and sheet.status in (MarkSheet.Status.SUBMITTED, MarkSheet.Status.FORWARDED):
        raise WorkflowError(f"Registration for {module.code} is closed because its marks were already submitted.")
    limit = settings.ACADEMIC_SETTINGS["REQUIRED_MODULES_PER_YEAR"]
    if Enrollment.objects.filter(student=student, module__academic_year=module.academic_year).count() >= limit:
        raise WorkflowError(f"You are already registered for {limit} modules, the full year. The prediction model "
                            f"was trained on exactly {limit} modules a year, so a further module cannot be added. "
                            "If a module was created by mistake, ask your Head of Department to delete it.")
    enrollment = Enrollment.objects.create(student=student, module=module)
    ModuleResult.objects.create(enrollment=enrollment)
    mark_student_year_stale(student, module.academic_year, f"New registration for {module.code}.",
                            getattr(request, "user", None), request)
    audit(request, "ENROLL", f"{student.reg_number} registered for {module.code}", obj=enrollment)
    return enrollment


def _parse_mark(raw, maximum, label, who):
    raw = (raw or "").strip()
    if raw == "":
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise WorkflowError(f"{who}: {label} '{raw}' is not a number.")
    if value != value.quantize(Decimal("0.1")):
        raise WorkflowError(f"{who}: {label} can have at most one decimal place.")
    if not (Decimal("0") <= value <= Decimal(maximum)):
        raise WorkflowError(f"{who}: {label} must be between 0 and {maximum}.")
    return value


@transaction.atomic
def save_marks(module, user, marks: dict, request=None):
    """marks = {enrollment_id: (cat_text, sa_text)}. Validates everything before saving anything."""
    module = Module.objects.select_for_update().get(pk=module.pk)
    if not lecturer_owns(user, module):
        raise WorkflowError("You can only enter marks for modules assigned to you.")
    sheet = sheet_for(module)
    if not sheet.editable:
        raise WorkflowError("These marks were submitted and are read-only until the HoD returns them.")
    acad = settings.ACADEMIC_SETTINGS
    roster = {e.id: e for e in module.enrollments.select_related("student", "result")}
    parsed = {}
    for eid, (cat_raw, sa_raw) in marks.items():
        enrollment = roster.get(int(eid))
        if enrollment is None:
            raise WorkflowError("A mark was sent for a student who is not registered for this module.")
        who = enrollment.student.reg_number
        parsed[enrollment.id] = (_parse_mark(cat_raw, acad["CAT_MAX"], "CAT", who),
                                 _parse_mark(sa_raw, acad["SA_MAX"], "SA", who))
    changed = 0
    for eid, (cat, sa) in parsed.items():
        result, _ = ModuleResult.objects.select_for_update().get_or_create(enrollment=roster[eid])
        if result.cat != cat or result.sa != sa:
            result.cat, result.sa, result.updated_by = cat, sa, user
            result.save()
            changed += 1
            mark_student_year_stale(roster[eid].student, module.academic_year, f"Marks changed in {module.code}.", user, request)
    if changed:
        audit(request, "MARKS_SAVE", f"{module.code}: {changed} mark rows saved as draft", obj=sheet, changed=changed)
    return changed


@transaction.atomic
def submit_marks(module, user, request=None):
    module = Module.objects.select_for_update().get(pk=module.pk)
    if not lecturer_owns(user, module):
        raise WorkflowError("You can only submit marks for modules assigned to you.")
    sheet = sheet_for(module)
    if not sheet.editable:
        raise WorkflowError("These marks are already submitted.")
    enrollments = module.enrollments.select_related("result")
    if not enrollments.exists():
        raise WorkflowError("No students are registered for this module yet.")
    incomplete = [e.student.reg_number for e in enrollments.select_related("student")
                  if not hasattr(e, "result") or e.result.final is None]
    sheet.status = MarkSheet.Status.SUBMITTED
    sheet.submitted_by, sheet.submitted_at = user, timezone.now()
    sheet.save()
    audit(request, "MARKS_SUBMIT", f"{module.code} marks submitted to HoD (revision {sheet.revision})", obj=sheet,
          incomplete=incomplete)
    return sheet, incomplete


@transaction.atomic
def hod_return(module, user, reason, request=None):
    module = Module.objects.select_for_update().get(pk=module.pk)
    if not hod_owns(user, module):
        raise WorkflowError("You can only review modules of your own department.")
    sheet = sheet_for(module)
    if sheet.status != MarkSheet.Status.SUBMITTED:
        raise WorkflowError("Only submitted marks can be returned.")
    if not (reason or "").strip():
        raise WorkflowError("A reason is required to return marks to the lecturer.")
    sheet.status = MarkSheet.Status.RETURNED
    sheet.return_reason = reason.strip()
    sheet.reviewed_by, sheet.reviewed_at = user, timezone.now()
    sheet.revision += 1
    sheet.save()
    mark_module_stale(module, f"{module.code} marks returned to the lecturer.", user, request)
    audit(request, "MARKS_RETURN", f"{module.code} marks returned to lecturer", obj=sheet, reason=reason.strip())
    return sheet


@transaction.atomic
def hod_forward(module, user, request=None):
    module = Module.objects.select_for_update().get(pk=module.pk)
    if not hod_owns(user, module):
        raise WorkflowError("You can only review modules of your own department.")
    sheet = sheet_for(module)
    if sheet.status != MarkSheet.Status.SUBMITTED:
        raise WorkflowError("Only submitted marks can be forwarded.")
    sheet.status = MarkSheet.Status.FORWARDED
    sheet.reviewed_by, sheet.reviewed_at = user, timezone.now()
    sheet.forwarded_at = timezone.now()
    sheet.return_reason = ""
    sheet.save()
    mark_module_stale(module, f"{module.code} marks forwarded.", user, request)
    audit(request, "MARKS_FORWARD", f"{module.code} marks forwarded to Registrar and Administrator", obj=sheet)
    return sheet


@transaction.atomic
def save_year_record(student, academic_year, user, data, request=None):
    record, created = YearRecord.objects.select_for_update().get_or_create(student=student, academic_year=academic_year)
    before = {f: getattr(record, f) for f in ("attendance", "previous_repeats", "reassessment_modules")}
    for f, v in data.items():
        setattr(record, f, v)
    record.updated_by = user
    record.full_clean()
    record.save()
    after = {f: getattr(record, f) for f in before}
    if created or before != after:
        mark_student_year_stale(student, academic_year, "Year record (attendance, repeats or reassessments) changed.",
                                user, request)
        audit(request, "YEAR_RECORD_SAVE", f"{student.reg_number} {academic_year} year record saved", obj=record,
              before={k: str(v) for k, v in before.items()}, after={k: str(v) for k, v in after.items()})
    return record


# --------------------------------------------------------------------------- Deleting a module
def can_delete_module(user, module):
    return user.role == Role.ADMIN or hod_owns(user, module)


def module_delete_impact(module):
    """Everything a delete would remove or change, shown on the confirmation page."""
    enrollments = list(module.enrollments.select_related("student__user", "result"))
    students = [e.student for e in enrollments]
    marks = sum(1 for e in enrollments if getattr(e, "result", None) and
                (e.result.cat is not None or e.result.sa is not None))
    preds = Prediction.objects.filter(student__in=students, academic_year=module.academic_year)
    sheet = getattr(module, "marksheet", None)
    return {
        "students": students,
        "registrations": len(enrollments),
        "marks": marks,
        "sheet_status": sheet.get_status_display() if sheet else "No mark sheet",
        "active_predictions": preds.filter(status__in=ACTIVE_STATUSES).count(),
        "published": list(preds.filter(status=Prediction.Status.APPROVED).select_related("student")),
    }


def delete_module(module_id, user, reason, confirm_code, request=None):
    """Delete a module with its registrations, marks and mark sheet, in one transaction.

    Predictions are never deleted: those waiting for review become STALE. A published decision that used the
    module can only be withdrawn by the Administrator (it becomes STALE too); a Head of Department is refused.
    """
    reason = (reason or "").strip()
    with transaction.atomic():
        module = Module.objects.select_for_update().get(pk=module_id)
        if not can_delete_module(user, module):
            raise WorkflowError("You can only delete modules of your own department.")
        if (confirm_code or "").strip().upper() != module.code.upper():
            raise WorkflowError(f"Type the module code {module.code} to confirm the delete.")
        if len(reason) < 10:
            raise WorkflowError("Give a reason of at least 10 characters; it is kept in the audit log.")
        impact = module_delete_impact(module)
        if impact["published"] and user.role != Role.ADMIN:
            names = ", ".join(p.student.reg_number for p in impact["published"])
            raise WorkflowError(f"{module.code} was used in a published decision ({names}). Only the Administrator "
                                "can delete it, which withdraws that decision.")
        note = f"Module {module.code} was deleted: {reason}"
        withdrawn = sum(withdraw_published(p, note, user, request) for p in impact["published"])
        stale = mark_module_stale(module, note, user, request)
        enrollments = Enrollment.objects.filter(module=module)
        ModuleResult.objects.filter(enrollment__in=enrollments).delete()
        enrollments.delete()
        MarkSheet.objects.filter(module=module).delete()
        code, title, year = module.code, module.title, module.academic_year
        module.delete()
        audit(request, "MODULE_DELETE", f"Deleted module {code} ({year}) with {impact['registrations']} registration(s) "
              f"and {impact['marks']} mark(s)", user=user, module_code=code, title=title, academic_year=year,
              students=[s.reg_number for s in impact["students"]], registrations=impact["registrations"],
              marks=impact["marks"], mark_sheet=impact["sheet_status"], predictions_marked_stale=stale,
              decisions_withdrawn=withdrawn, reason=reason)
    return {"code": code, "registrations": impact["registrations"], "marks": impact["marks"], "stale": stale,
            "withdrawn": withdrawn}


RESET_CONFIRM_WORD = "RESET"


def reset_impact():
    """Counts for the "Reset test data" page."""
    from predictions.models import PredictionBatch, PredictionDecision
    results = ModuleResult.objects.all()
    return {
        "marks": results.exclude(cat__isnull=True, sa__isnull=True).count(),
        "students_with_marks": results.exclude(cat__isnull=True, sa__isnull=True).order_by().values("enrollment__student").distinct().count(),
        "sheets_moved": MarkSheet.objects.exclude(status=MarkSheet.Status.DRAFT).count(),
        "sheets_closed": MarkSheet.objects.filter(status__in=[MarkSheet.Status.SUBMITTED, MarkSheet.Status.FORWARDED]).count(),
        "year_records": YearRecord.objects.count(),
        "predictions": Prediction.objects.count(),
        "published": Prediction.objects.filter(status=Prediction.Status.APPROVED).count(),
        "decisions": PredictionDecision.objects.count(),
        "batches": PredictionBatch.objects.count(),
        "registrations": Enrollment.objects.count(),
        "modules": Module.objects.count(),
        "students": Enrollment.objects.order_by().values("student").distinct().count(),
    }


def reset_test_data(user, confirm_word, reason, clear_registrations=False, request=None):
    """Clear the workflow so the demonstration can start again, in one transaction.

    Cleared: every entered mark (CAT and SA), the mark sheets' progress (all back to Draft, so lecturers can
    enter marks and students can register again), the Registrar's year records, and all predictions with their
    reviews and batches. With clear_registrations, module registrations are removed too.
    Kept: modules, students and their accounts, staff accounts, departments, programmes and the audit log.
    """
    from predictions.models import PredictionBatch, PredictionDecision
    reason = (reason or "").strip()
    if user.role != Role.ADMIN:
        raise WorkflowError("Only the Administrator can reset the test data.")
    if (confirm_word or "").strip().upper() != RESET_CONFIRM_WORD:
        raise WorkflowError(f"Type {RESET_CONFIRM_WORD} to confirm. Nothing was changed.")
    if len(reason) < 10:
        raise WorkflowError("Give a reason of at least 10 characters; it is kept in the audit log.")
    with transaction.atomic():
        impact = reset_impact()
        PredictionDecision.objects.all().delete()
        Prediction.objects.all().delete()
        PredictionBatch.objects.all().delete()
        YearRecord.objects.all().delete()
        if clear_registrations:
            ModuleResult.objects.all().delete()
            Enrollment.objects.all().delete()
        else:
            ModuleResult.objects.update(cat=None, sa=None, final=None, updated_by=None)
        MarkSheet.objects.update(status=MarkSheet.Status.DRAFT, revision=1, submitted_by=None, submitted_at=None,
                                 reviewed_by=None, reviewed_at=None, return_reason="", forwarded_at=None)
        summary = (f"Reset test data: marks of {impact['marks']} module result(s), {impact['year_records']} year record(s) and "
                   f"{impact['predictions']} prediction(s) cleared; mark sheets reopened"
                   + (f"; {impact['registrations']} registration(s) removed" if clear_registrations else ""))
        audit(request, "TEST_DATA_RESET", summary, user=user, reason=reason, clear_registrations=clear_registrations,
              marks_cleared=impact["marks"], sheets_reopened=impact["sheets_moved"],
              year_records_deleted=impact["year_records"], predictions_deleted=impact["predictions"],
              published_deleted=impact["published"], reviews_deleted=impact["decisions"],
              batches_deleted=impact["batches"],
              registrations_removed=impact["registrations"] if clear_registrations else 0)
    return impact


def registration_summary(modules):
    """Students counted once across a set of modules, beside the module registrations.
    Four students who each take five modules are 4 students and 20 module registrations."""
    regs = Enrollment.objects.filter(module__in=modules)
    return {"modules": modules.count(), "registrations": regs.count(),
            "students": regs.order_by().values("student").distinct().count()}
