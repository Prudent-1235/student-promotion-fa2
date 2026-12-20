from collections import Counter

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.audit import audit
from accounts.defaults import DefaultPasswordMissing, default_password, set_default_password
from accounts.models import Role, User
from accounts.usernames import username_from_last_name
from accounts.permissions import ADMIN, HOD, LECTURER, REGISTRAR, STUDENT, demo_tools_required, role_required
from dashboard.tables import table
from predictions.models import Prediction
from predictions.services import WorkflowError, build_inputs, published_prediction

from . import services
from .forms import ModuleForm, StudentCreateForm, YearRecordForm
from .models import Enrollment, MarkSheet, Module, ModuleResult, Programme, Student, YearRecord

REG_STATES = [("COMPLETE", "Registered (all compulsory)"), ("PARTIAL", "Partly registered"),
              ("NONE", "Not registered")]
YEAR = lambda: settings.ACADEMIC_SETTINGS["CURRENT_ACADEMIC_YEAR"]  # noqa: E731


def _fail(request, exc):
    messages.error(request, str(exc))


# --------------------------------------------------------------------------- Head of Department
@role_required(HOD)
def module_list(request):
    qs = (Module.objects.filter(department=request.user.department)
          .select_related("programme", "lecturer", "marksheet").annotate(n=Count("enrollments")))
    t = table(request, qs, search=("code", "title", "lecturer__last_name", "lecturer__first_name"),
              sorts={"code": "code", "title": "title", "credits": "credits", "level": "level", "semester": "semester",
                     "students": "n"},
              default_sort="code", filters={"level": "level", "semester": "semester", "year": "academic_year"})
    years = (Module.objects.filter(department=request.user.department).order_by("academic_year")
             .values_list("academic_year", flat=True).distinct())  # order_by first, or Meta.ordering repeats each year
    ff = [{"name": "level", "label": "Level", "options": [(5, "5"), (6, "6"), (7, "7")], "current": t["filters"].get("level", "")},
          {"name": "semester", "label": "Semester", "options": [(1, "1"), (2, "2")], "current": t["filters"].get("semester", "")},
          {"name": "year", "label": "Year", "options": [(y, y) for y in years], "current": t["filters"].get("year", "")}]
    summary = services.registration_summary(Module.objects.filter(department=request.user.department))
    return render(request, "academics/module_list.html", {"t": t, "filter_fields": ff, "default_sort": "code",
                                                          "summary": summary})


@role_required(HOD)
def module_form(request, pk=None):
    module = None
    if pk:
        module = get_object_or_404(Module, pk=pk)
        if not services.hod_owns(request.user, module):
            raise PermissionDenied("This module belongs to another department.")
    form = ModuleForm(request.POST or None, instance=module, department=request.user.department)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            obj = form.save(commit=False)
            obj.department = request.user.department
            if not pk:
                obj.created_by = request.user
            obj.save()
            services.sheet_for(obj)
            audit(request, "MODULE_UPDATE" if pk else "MODULE_CREATE",
                  f"{'Updated' if pk else 'Created'} module {obj.code} ({obj.academic_year}), lecturer {obj.lecturer}",
                  obj=obj, lecturer=obj.lecturer_id, credits=obj.credits)
        messages.success(request, f"Module {obj.code} saved.")
        return redirect("academics:module_list")
    return render(request, "academics/module_form.html", {"form": form, "obj": module})


@demo_tools_required
@role_required(HOD, ADMIN)
def module_delete(request, pk):
    """Confirmation page and delete for a module created by mistake (HoD of the department, or Administrator)."""
    module = get_object_or_404(Module.objects.select_related("programme", "lecturer", "department"), pk=pk)
    if not services.can_delete_module(request.user, module):
        raise PermissionDenied("This module belongs to another department.")
    back = "academics:module_list" if request.user.role == Role.HOD else "academics:roster_list"
    if request.method == "POST":
        try:
            done = services.delete_module(module.pk, request.user, request.POST.get("reason"),
                                          request.POST.get("confirm_code"), request)
        except WorkflowError as exc:
            _fail(request, exc)
            return redirect("academics:module_delete", pk=module.pk)
        msg = (f"Module {done['code']} deleted with {done['registrations']} registration(s) and {done['marks']} mark(s).")
        if done["stale"]:
            msg += f" {done['stale']} prediction(s) waiting for review are now stale; run them again."
        if done["withdrawn"]:
            msg += f" {done['withdrawn']} published decision(s) were withdrawn and must be run and approved again."
        messages.success(request, msg)
        return redirect(back)
    impact = services.module_delete_impact(module)
    return render(request, "academics/module_delete.html", {"module": module, "impact": impact, "back": back,
                                                             "is_admin": request.user.role == Role.ADMIN})


@role_required(HOD)
def review_list(request):
    qs = (MarkSheet.objects.filter(module__department=request.user.department)
          .select_related("module", "module__lecturer", "submitted_by"))
    t = table(request, qs, search=("module__code", "module__title"),
              sorts={"module": "module__code", "status": "status", "submitted": "submitted_at"},
              default_sort="-submitted", filters={"status": "status"})
    ff = [{"name": "status", "label": "Status", "options": MarkSheet.Status.choices, "current": t["filters"].get("status", "")}]
    waiting = qs.filter(status=MarkSheet.Status.SUBMITTED).count()
    return render(request, "academics/review_list.html", {"t": t, "filter_fields": ff, "waiting": waiting, "default_sort": "-submitted"})


@role_required(HOD)
def review_detail(request, pk):
    module = get_object_or_404(Module.objects.select_related("marksheet", "lecturer", "programme"), pk=pk)
    if not services.hod_owns(request.user, module):
        raise PermissionDenied("This module belongs to another department.")
    sheet = services.sheet_for(module)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "forward":
                services.hod_forward(module, request.user, request)
                messages.success(request, f"{module.code} marks forwarded to the Registrar and the Administrator.")
            elif action == "return":
                services.hod_return(module, request.user, request.POST.get("reason", ""), request)
                messages.success(request, f"{module.code} marks returned to {module.lecturer}.")
            else:
                raise WorkflowError("Unknown action.")
            return redirect("academics:review_list")
        except WorkflowError as exc:
            _fail(request, exc)
    rows = module.enrollments.select_related("student__user", "result").order_by("student__reg_number")
    return render(request, "academics/review_detail.html", {"module": module, "sheet": sheet, "rows": rows,
                                                             "pass_mark": settings.ACADEMIC_SETTINGS["PASS_MARK"]})


# --------------------------------------------------------------------------- Lecturer
@role_required(LECTURER)
def my_modules(request):
    qs = (Module.objects.filter(lecturer=request.user).select_related("programme", "marksheet")
          .annotate(n=Count("enrollments"), done=Count("enrollments", filter=Q(enrollments__result__final__isnull=False))))
    t = table(request, qs, search=("code", "title"), sorts={"code": "code", "semester": "semester", "students": "n"},
              default_sort="code")
    summary = services.registration_summary(Module.objects.filter(lecturer=request.user))
    return render(request, "academics/my_modules.html", {"t": t, "default_sort": "code", "summary": summary})


@role_required(LECTURER)
def marks(request, pk):
    module = get_object_or_404(Module.objects.select_related("programme"), pk=pk)
    if not services.lecturer_owns(request.user, module):
        raise PermissionDenied("This module is not assigned to you.")
    sheet = services.sheet_for(module)
    rows = list(module.enrollments.select_related("student__user", "result").order_by("student__reg_number"))
    if request.method == "POST":
        action = request.POST.get("action", "save")
        data = {e.id: (request.POST.get(f"cat_{e.id}", ""), request.POST.get(f"sa_{e.id}", "")) for e in rows}
        try:
            changed = services.save_marks(module, request.user, data, request) if sheet.editable else 0
            if action == "submit":
                _, incomplete = services.submit_marks(module, request.user, request)
                msg = f"{module.code} marks submitted to the Head of Department."
                if incomplete:
                    msg += f" {len(incomplete)} student(s) have no complete mark, so they cannot be scored until this is fixed."
                messages.success(request, msg)
            else:
                messages.success(request, f"Draft saved ({changed} row{'s' if changed != 1 else ''} changed).")
            return redirect("academics:marks", pk=pk)
        except WorkflowError as exc:
            _fail(request, exc)
            for e in rows:  # keep what the lecturer typed so nothing is lost
                e.typed = data[e.id]
    return render(request, "academics/marks.html", {"module": module, "sheet": sheet, "rows": rows,
                                                     "pass_mark": settings.ACADEMIC_SETTINGS["PASS_MARK"]})


# --------------------------------------------------------------------------- Student
def _student(request):
    try:
        return request.user.student_profile
    except Student.DoesNotExist:
        raise PermissionDenied("No student record is linked to this account.")


@role_required(STUDENT)
def registration(request):
    student = _student(request)
    if request.method == "POST":
        module = get_object_or_404(Module, pk=request.POST.get("module"))
        try:
            services.register_student(student, module, request)
            messages.success(request, f"You are registered for {module.code} {module.title}.")
        except WorkflowError as exc:
            _fail(request, exc)
        return redirect("academics:registration")
    eligible = student.eligible_modules().select_related("lecturer", "marksheet").order_by("semester", "code")
    registered = set(Enrollment.objects.filter(student=student).values_list("module_id", flat=True))
    return render(request, "academics/registration.html", {"student": student, "modules": eligible, "registered": registered})


@role_required(STUDENT)
def my_results(request):
    student = _student(request)
    pred = published_prediction(student, student.academic_year)
    rows = []
    if pred:
        rows = (Enrollment.objects.filter(student=student, module__academic_year=student.academic_year,
                                          module__marksheet__status=MarkSheet.Status.FORWARDED)
                .select_related("module", "result").order_by("module__semester", "module__code"))
    enrolled = Enrollment.objects.filter(student=student).select_related("module").order_by("module__semester", "module__code")
    return render(request, "academics/my_results.html", {"student": student, "pred": pred, "rows": rows,
                                                          "enrolled": enrolled,
                                                          "pass_mark": settings.ACADEMIC_SETTINGS["PASS_MARK"]})


# --------------------------------------------------------------------------- Registrar (and Administrator views)
def registration_states():
    """For every student: modules registered in their academic year, compulsory ones registered and needed,
    and a state: COMPLETE (every compulsory module), PARTIAL (some) or NONE (nothing registered yet)."""
    needed = Counter(Module.objects.filter(is_compulsory=True)
                     .values_list("programme_id", "level", "academic_year"))
    regs, comp = Counter(), Counter()
    for sid, comp_flag in (Enrollment.objects.filter(module__academic_year=F("student__academic_year"))
                           .values_list("student_id", "module__is_compulsory")):
        regs[sid] += 1
        comp[sid] += 1 if comp_flag else 0
    out = {}
    for sid, prog, level, year in Student.objects.values_list("pk", "programme_id", "level", "academic_year"):
        need = needed[(prog, level, year)]
        state = "NONE" if not regs[sid] else ("COMPLETE" if comp[sid] >= need else "PARTIAL")
        out[sid] = {"regs": regs[sid], "comp": comp[sid], "needed": need, "state": state}
    return out


@role_required(REGISTRAR)
def student_list(request):
    states = registration_states()
    qs = Student.objects.select_related("user", "programme")
    want = request.GET.get("registration", "").strip()
    if want in dict(REG_STATES):
        qs = qs.filter(pk__in=[pk for pk, st in states.items() if st["state"] == want])
    t = table(request, qs, search=("reg_number", "user__first_name", "user__last_name"),
              sorts={"reg": "reg_number", "name": "user__last_name", "programme": "programme__name", "level": "level",
},
              default_sort="reg", filters={"programme": "programme_id", "level": "level", "year": "academic_year"})
    if want in dict(REG_STATES):
        t["filters"]["registration"] = want
    ff = [{"name": "programme", "label": "Programme", "options": [(p.id, p.name) for p in Programme.objects.all()], "current": t["filters"].get("programme", "")},
          {"name": "level", "label": "Level", "options": [(5, "5"), (6, "6"), (7, "7")], "current": t["filters"].get("level", "")},
          {"name": "registration", "label": "Registration", "options": REG_STATES, "current": t["filters"].get("registration", "")}]
    counts = Counter(st["state"] for st in states.values())
    latest = {}
    for p in Prediction.objects.filter(student__in=[s.pk for s in t["page"]]).order_by("student_id", "-version"):
        latest.setdefault(p.student_id, p)
    for s in t["page"]:
        s.latest = latest.get(s.pk)
        s.reg = states.get(s.pk)
    reg_counts = [(value, label, counts.get(value, 0)) for value, label in REG_STATES]
    return render(request, "academics/student_list.html", {"t": t, "filter_fields": ff, "default_sort": "reg",
                                                            "reg_counts": reg_counts})


@role_required(REGISTRAR)
def student_create(request):
    form = StudentCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            default_password()
        except DefaultPasswordMissing as exc:
            messages.error(request, str(exc))
            return render(request, "academics/student_form.html", {"form": form})
        with transaction.atomic():
            user = User(username=username_from_last_name(d["last_name"]), first_name=d["first_name"], last_name=d["last_name"], email=d["email"],
                        role=Role.STUDENT)
            set_default_password(user)
            user.save()
            student = Student.objects.create(user=user, reg_number=d["reg_number"], programme=d["programme"],
                                             level=d["level"], academic_year=d["academic_year"], created_by=request.user)
            audit(request, "STUDENT_CREATE", f"Created student {student.reg_number}", obj=student)
        messages.success(request, f"Student {student.reg_number} created. They sign in as {user.username} with the "
                                  "starting password and choose their own at first sign-in.")
        return redirect("academics:student_detail", pk=student.pk)
    return render(request, "academics/student_form.html", {"form": form})


@role_required(REGISTRAR)
def student_detail(request, pk):
    student = get_object_or_404(Student.objects.select_related("user", "programme"), pk=pk)
    year = student.academic_year
    record = YearRecord.objects.filter(student=student, academic_year=year).first()
    form = YearRecordForm(request.POST or None, instance=record or YearRecord(student=student, academic_year=year))
    if request.method == "POST" and form.is_valid():
        try:
            services.save_year_record(student, year, request.user,
                                      {k: form.cleaned_data[k] for k in YearRecordForm.Meta.fields}, request)
            messages.success(request, "Year record saved. Any open prediction for this year is now stale.")
            return redirect("academics:student_detail", pk=pk)
        except Exception as exc:  # validation inside the service
            _fail(request, exc)
    record_inputs, blockers, details = build_inputs(student, year)
    preds = Prediction.objects.filter(student=student).select_related("requested_by").order_by("-version")
    return render(request, "academics/student_detail.html", {
        "student": student, "form": form, "inputs": record_inputs, "blockers": blockers, "details": details,
        "preds": preds})


@role_required(REGISTRAR, ADMIN)
def roster_list(request):
    qs = Module.objects.select_related("programme", "lecturer", "marksheet").annotate(n=Count("enrollments"))
    t = table(request, qs, search=("code", "title"), sorts={"code": "code", "students": "n", "semester": "semester"},
              default_sort="code", filters={"status": "marksheet__status", "year": "academic_year"})
    ff = [{"name": "status", "label": "Marks", "options": MarkSheet.Status.choices, "current": t["filters"].get("status", "")}]
    summary = services.registration_summary(Module.objects.all())
    return render(request, "academics/roster_list.html", {"t": t, "filter_fields": ff, "default_sort": "code",
                                                          "summary": summary})


@role_required(REGISTRAR, ADMIN)
def roster_detail(request, pk):
    module = get_object_or_404(Module.objects.select_related("marksheet", "lecturer", "programme"), pk=pk)
    sheet = services.sheet_for(module)
    rows = module.enrollments.select_related("student__user", "result").order_by("student__reg_number")
    show_marks = sheet.status == MarkSheet.Status.FORWARDED
    return render(request, "academics/roster_detail.html", {"module": module, "sheet": sheet, "rows": rows,
                                                             "show_marks": show_marks,
                                                             "pass_mark": settings.ACADEMIC_SETTINGS["PASS_MARK"]})


@role_required(REGISTRAR, ADMIN)
def forwarded(request):
    qs = (ModuleResult.objects.filter(enrollment__module__marksheet__status=MarkSheet.Status.FORWARDED)
          .select_related("enrollment__student__user", "enrollment__module"))
    t = table(request, qs, search=("enrollment__student__reg_number", "enrollment__module__code",
                                   "enrollment__student__user__last_name"),
              sorts={"student": "enrollment__student__reg_number", "module": "enrollment__module__code", "final": "final"},
              default_sort="student", filters={"module": "enrollment__module__code"}, per_page=25)
    # One entry per module code, shown as CODE (Title), however many students it has.
    mods = {}
    for code, title in (Module.objects.filter(marksheet__status=MarkSheet.Status.FORWARDED)
                        .order_by("code").values_list("code", "title").distinct()):
        mods.setdefault(code, f"{code} ({title})")
    ff = [{"name": "module", "label": "Module", "options": list(mods.items()), "current": t["filters"].get("module", "")}]
    return render(request, "academics/forwarded.html", {"t": t, "filter_fields": ff, "default_sort": "student",
                                                         "pass_mark": settings.ACADEMIC_SETTINGS["PASS_MARK"]})
