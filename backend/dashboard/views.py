from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.db.models import Count, F, Q
from django.shortcuts import render

from academics.models import Enrollment, MarkSheet, Module, Student
from accounts.models import AuditLog, Role, User
from predictions import mlservice
from predictions.models import Prediction
from predictions.services import WorkflowError
from academics import services as academic_services
from accounts.permissions import ADMIN, demo_tools_required, role_required
from predictions.services import published_prediction


def _count_by(qs, field, choices):
    raw = dict(qs.values_list(field).annotate(n=Count("id")))
    return {"labels": [label for value, label in choices], "values": [raw.get(value, 0) for value, label in choices]}


def _regs_line(n_regs, n_modules):
    """Explains the student count: students are counted once, registrations once per module."""
    return (f"{n_regs} module registration{'s' if n_regs != 1 else ''} in "
            f"{n_modules} module{'s' if n_modules != 1 else ''}")


def home(request):
    user = request.user
    ctx = {"year": settings.ACADEMIC_SETTINGS["CURRENT_ACADEMIC_YEAR"]}
    if user.role in (Role.ADMIN, Role.REGISTRAR):
        preds = Prediction.objects.all()
        ctx.update(
            health=mlservice.model_health(),
            n_students=Student.objects.count(),
            n_pending=preds.filter(status=Prediction.Status.PENDING).count(),
            n_confirmed=preds.filter(status=Prediction.Status.CONFIRMED).count(),
            n_published=preds.filter(status=Prediction.Status.APPROVED).count(),
            n_not_scored=preds.filter(status=Prediction.Status.NOT_SCORED).count(),
            n_forwarded=MarkSheet.objects.filter(status=MarkSheet.Status.FORWARDED).count(),
            n_modules=Module.objects.count(),
            sub_forwarded=f"of {Module.objects.count()} modules",
            charts={
                "status": _count_by(preds, "status", Prediction.Status.choices),
                "labels": _count_by(preds.exclude(predicted_label=""), "predicted_label",
                                    [("PROMOTED", "Promoted"), ("REPEAT", "Repeat"), ("REVIEW", "Review")]),
                "published": _count_by(preds.filter(status=Prediction.Status.APPROVED), "final_outcome",
                                       [("PROMOTED", "Promoted"), ("REPEAT", "Repeat"), ("REVIEW", "Review")]),
                "sheets": _count_by(MarkSheet.objects.all(), "status", MarkSheet.Status.choices),
            },
        )
        if user.role == Role.ADMIN:
            ctx["users_by_role"] = _count_by(User.objects.filter(is_active=True), "role", Role.choices)
            ctx["recent_audit"] = AuditLog.objects.select_related("actor")[:8]
        template = "dashboard/staff.html"
    elif user.role == Role.HOD:
        mods = Module.objects.filter(department=user.department)
        sheets = MarkSheet.objects.filter(module__department=user.department)
        regs = Enrollment.objects.filter(module__department=user.department)
        n_regs = regs.count()
        # Count each student once: 4 students in 5 modules is 4 students and 20 module registrations.
        n_students = regs.order_by().values("student").distinct().count()
        ctx.update(n_modules=mods.count(), n_waiting=sheets.filter(status=MarkSheet.Status.SUBMITTED).count(),
                   n_unassigned=mods.filter(lecturer__isnull=True).count(),
                   n_students=n_students, sub_students=_regs_line(n_regs, mods.count()),
                   charts={"sheets": _count_by(sheets, "status", MarkSheet.Status.choices)},
                   waiting=sheets.filter(status=MarkSheet.Status.SUBMITTED).select_related("module", "module__lecturer"))
        template = "dashboard/hod.html"
    elif user.role == Role.LECTURER:
        mods = (Module.objects.filter(lecturer=user).select_related("marksheet")
                .annotate(n=Count("enrollments"), done=Count("enrollments", filter=Q(enrollments__result__final__isnull=False))))
        regs = Enrollment.objects.filter(module__lecturer=user)
        n_regs = regs.count()
        n_students = regs.order_by().values("student").distinct().count()  # each student once
        n_complete = (regs.order_by().values("student").annotate(t=Count("id"), d=Count("id", filter=Q(result__final__isnull=False)))
                      .filter(t=F("d")).count())
        ctx.update(modules=mods, n_returned=sum(1 for m in mods if m.marksheet.status == MarkSheet.Status.RETURNED),
                   n_students=n_students, sub_students=_regs_line(n_regs, len(mods)),
                   n_done=sum(m.done for m in mods), sub_done=f"of {n_regs} module marks · {n_complete} of {n_students} students complete")
        template = "dashboard/lecturer.html"
    else:
        student = getattr(user, "student_profile", None)
        ctx["student"] = student
        if student:
            eligible = student.eligible_modules()
            ctx.update(n_eligible=eligible.count(), n_compulsory=eligible.filter(is_compulsory=True).count(),
                       n_registered=Enrollment.objects.filter(student=student, module__academic_year=student.academic_year).count(),
                       published=published_prediction(student, student.academic_year))
            ctx["sub_registered"] = f"of {ctx['n_eligible']} open to you"
        template = "dashboard/student.html"
    return render(request, template, ctx)


def forbidden(request, exception=None):
    return render(request, "403.html", {"reason": str(exception) if exception else ""}, status=403)


def not_found(request, exception=None):
    return render(request, "404.html", status=404)


@demo_tools_required
@role_required(ADMIN)
def reset_test_data(request):
    """Administrator-only page that clears marks, year records and predictions so a demonstration can run
    again. Only exists when SHOW_DEMO_TOOLS is true in .env."""
    if request.method == "POST":
        clear_regs = request.POST.get("clear_registrations") == "1"
        try:
            done = academic_services.reset_test_data(request.user, request.POST.get("confirm_word"),
                                                     request.POST.get("reason"), clear_regs, request)
        except WorkflowError as exc:
            messages.error(request, str(exc))
            return redirect("dashboard:reset_test_data")
        msg = (f"Test data reset: the marks of {done['marks']} module result(s), {done['year_records']} year record(s) and "
               f"{done['predictions']} prediction(s) cleared, and every mark sheet is back to Draft.")
        msg += (f" {done['registrations']} module registration(s) were removed, so students register again."
                if clear_regs else " Students keep their module registrations.")
        messages.success(request, msg)
        return redirect("dashboard:reset_test_data")
    return render(request, "dashboard/reset_test_data.html",
                  {"impact": academic_services.reset_impact(), "word": academic_services.RESET_CONFIRM_WORD})
