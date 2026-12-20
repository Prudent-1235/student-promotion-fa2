from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from academics.models import Programme, Student
from accounts.models import Role
from accounts.permissions import ADMIN, REGISTRAR, role_required
from dashboard.tables import table
from promotion_ml import ModelArtifactError

from . import mlservice, services
from .models import LABELS, Prediction, PredictionBatch

YEAR = lambda: settings.ACADEMIC_SETTINGS["CURRENT_ACADEMIC_YEAR"]  # noqa: E731


@role_required(REGISTRAR, ADMIN)
def prediction_list(request):
    qs = Prediction.objects.select_related("student__user", "student__programme", "requested_by")
    default_filter = {}
    if "status" not in request.GET and not request.GET.get("q"):
        # Each role lands on its own queue by default.
        default_filter = {"status": "CONFIRMED" if request.user.role == Role.ADMIN else "PENDING"}
    t = table(request, qs.filter(**default_filter), search=("student__reg_number", "student__user__last_name"),
              sorts={"student": "student__reg_number", "created": "created_at", "status": "status",
                     "label": "predicted_label", "score": "top_score"},
              default_sort="-created", filters={"status": "status", "label": "predicted_label", "year": "academic_year"})
    ff = [{"name": "status", "label": "Status", "options": Prediction.Status.choices,
           "current": t["filters"].get("status", default_filter.get("status", ""))},
          {"name": "label", "label": "Recommendation", "options": [("PROMOTED", "Promoted"), ("REPEAT", "Repeat"), ("REVIEW", "Review")],
           "current": t["filters"].get("label", "")}]
    counts = dict(Prediction.objects.values_list("status").annotate(n=Count("id")))
    return render(request, "predictions/list.html", {"t": t, "filter_fields": ff, "counts": counts,
                                                     "default_filter": default_filter, "default_sort": "-created"})


@role_required(REGISTRAR, ADMIN)
def prediction_detail(request, pk):
    pred = get_object_or_404(Prediction.objects.select_related("student__user", "student__programme"), pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        note = request.POST.get("note", "")
        role = request.user.role
        try:
            if action == "confirm" and role == Role.REGISTRAR:
                services.registrar_confirm(pk, request.user, note, request.POST.get("final_outcome"), request)
                messages.success(request, "Outcome confirmed and sent to the Administrator for approval.")
            elif action == "return" and role == Role.REGISTRAR:
                services.registrar_return(pk, request.user, note, request)
                messages.success(request, "Prediction returned. Fix the records and run a new prediction.")
            elif action == "approve" and role == Role.ADMIN:
                services.admin_approve(pk, request.user, note, request)
                messages.success(request, "Outcome approved and published to the student.")
            elif action == "admin_return" and role == Role.ADMIN:
                services.admin_return(pk, request.user, note, request)
                messages.success(request, "Outcome returned to the Registrar.")
            else:
                raise PermissionDenied("Your role cannot take this action.")
        except services.WorkflowError as exc:
            messages.error(request, str(exc))
        # Actions taken from the batch report go back to it.
        nxt = request.POST.get("next", "")
        if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
            return redirect(nxt)
        return redirect("predictions:detail", pk=pk)
    history = Prediction.objects.filter(student=pred.student, academic_year=pred.academic_year).order_by("-version")
    ranked = sorted((pred.scores or {}).items(), key=lambda kv: kv[1], reverse=True)
    score_rows = [{"label": k, "score": v, "pct": round(v * 100), "top": i == 0} for i, (k, v) in enumerate(ranked)]
    lead = round((ranked[0][1] - ranked[1][1]) * 100) if len(ranked) > 1 else None
    acad = settings.ACADEMIC_SETTINGS
    return render(request, "predictions/detail.html", {
        "score_rows": score_rows, "lead": lead, "runner_up": ranked[1][0] if len(ranked) > 1 else None,
        "low_pct": round(acad["LOW_CONFIDENCE_THRESHOLD"] * 100), "high_pct": round(acad["HIGH_CONFIDENCE_THRESHOLD"] * 100),
        "mid_width": round((acad["HIGH_CONFIDENCE_THRESHOLD"] - acad["LOW_CONFIDENCE_THRESHOLD"]) * 100),
        "high_last": round(acad["HIGH_CONFIDENCE_THRESHOLD"] * 100) - 1,
        "pred": pred, "decisions": pred.decisions.select_related("actor"), "history": history,
        "record": pred.input_snapshot.get("record", {}), "details": pred.input_snapshot.get("details", {})})


@role_required(REGISTRAR, ADMIN)
@require_POST
def run_single(request, student_pk):
    student = get_object_or_404(Student, pk=student_pk)
    try:
        pred = services.run_prediction(student, student.academic_year, request.user, request)
    except ModelArtifactError as exc:
        messages.error(request, f"No prediction was made: the model is unavailable. {exc}")
        return redirect(request.POST.get("next") or "predictions:model_health")
    if pred.status == Prediction.Status.NOT_SCORED:
        messages.warning(request, f"{student.reg_number} was not scored: {pred.reason}")
    else:
        messages.success(request, f"{student.reg_number}: recommendation {pred.predicted_label} "
                                  f"({pred.top_score:.0%}). It now waits for the Registrar's confirmation.")
    return redirect("predictions:detail", pk=pred.pk)


@role_required(REGISTRAR, ADMIN)
def batch_new(request):
    year = request.POST.get("academic_year") or request.GET.get("academic_year") or YEAR()
    if request.method == "POST":
        students = Student.objects.filter(academic_year=year).select_related("programme").order_by("reg_number")
        prog, level = request.POST.get("programme"), request.POST.get("level")
        scope = [f"year {year}"]
        if prog:
            students = students.filter(programme_id=prog)
            scope.append(Programme.objects.get(pk=prog).name)
        if level:
            students = students.filter(level=level)
            scope.append(f"level {level}")
        students = list(students)
        if not students:
            messages.warning(request, "No students match that selection.")
            return redirect("predictions:batch_new")
        try:
            batch = services.run_batch(students, year, request.user, ", ".join(scope), request)
        except ModelArtifactError as exc:
            messages.error(request, f"No predictions were made: the model is unavailable. {exc}")
            return redirect("predictions:model_health")
        messages.success(request, f"Batch finished: {batch.scored} of {batch.total} student(s) predicted. "
                                  f"{len(batch.skipped)} did not meet the conditions and are listed with the reasons.")
        return redirect("predictions:batch_detail", pk=batch.pk)
    batches = PredictionBatch.objects.select_related("created_by")[:10]
    return render(request, "predictions/batch_new.html", {
        "programmes": Programme.objects.all(), "year": year, "batches": batches,
        "students": Student.objects.select_related("user").order_by("reg_number")})


@role_required(REGISTRAR, ADMIN)
def batch_detail(request, pk):
    batch = get_object_or_404(PredictionBatch.objects.select_related("created_by"), pk=pk)
    t = table(request, batch.predictions.select_related("student__user", "student__programme", "confirmed_by"),
              search=("student__reg_number", "reason"),
              sorts={"student": "student__reg_number", "status": "status", "label": "predicted_label", "score": "top_score"},
              default_sort="student", filters={"status": "status"}, per_page=50)
    ff = [{"name": "status", "label": "Status", "options": Prediction.Status.choices, "current": t["filters"].get("status", "")}]
    return render(request, "predictions/batch_detail.html", {
        "batch": batch, "t": t, "filter_fields": ff, "default_sort": "student", "labels": LABELS,
        "is_registrar": request.user.role == Role.REGISTRAR, "is_admin": request.user.role == Role.ADMIN})


@role_required(REGISTRAR, ADMIN)
def model_health(request):
    if request.method == "POST" and request.user.role == Role.ADMIN:
        mlservice.reset_cache()
        messages.info(request, "Model reloaded from disk and verified again.")
        return redirect("predictions:model_health")
    health = mlservice.model_health()
    report = mlservice.training_report()
    recent = Prediction.objects.exclude(drift_warnings=[]).select_related("student")[:10]
    selected = (report or {}).get("selected_model") or (health.get("metadata") or {}).get("algorithm")
    return render(request, "predictions/model_health.html", {"health": health, "report": report, "recent_drift": recent,
                                                             "evaluation": _evaluation_tables(report, selected),
                                                             "model_path": settings.MODEL_PATH,
                  "artifact_paths": [(label, path, path.exists()) for label, path in mlservice.artifact_paths()]})


def _evaluation_tables(report, selected):
    """Plain tables for the model health page, built only from the notebook's exported results."""
    if not report:
        return None
    tm = report.get("test_metrics", {})
    cm = tm.get("confusion_matrix", {})
    labels, matrix = cm.get("labels", []), cm.get("matrix", [])
    cm_rows, notes = [], []
    col_totals = [sum(r[j] for r in matrix) for j in range(len(labels))]
    for i, lab in enumerate(labels):
        row = matrix[i]
        total = sum(row)
        cm_rows.append({"label": lab, "total": total, "correct": row[i],
                        "cells": [{"value": v, "correct": i == j} for j, v in enumerate(row)]})
        notes.append(f"{row[i]} of the {total} students whose real decision was {lab} were predicted correctly.")
        for j, v in enumerate(row):
            if j != i and v:
                notes.append(f"{v} student{'s' if v != 1 else ''} whose real decision was {lab} "
                             f"{'were' if v != 1 else 'was'} predicted {labels[j]} by mistake.")
    total_all = sum(col_totals)
    correct_all = sum(matrix[i][i] for i in range(len(labels)))
    meaning = {
        "PROMOTED": "students who should move to the next level",
        "REPEAT": "students who should repeat the year",
        "REVIEW": "borderline cases sent to the academic review panel",
    }
    class_rows = [{"label": lab, "support": v.get("support"), "precision": v.get("precision"), "recall": v.get("recall"),
                   "f1": v.get("f1"), "meaning": meaning.get(lab, "")}
                  for lab, v in tm.get("per_class", {}).items()]
    models = []
    for m in report.get("model_comparison", []):
        models.append({"model": m["model"], "baseline": m["model"].startswith("Baseline"),
                       "accuracy": m.get("cv_accuracy"),
                       "recall": m.get("cv_recall_macro", m.get("cv_balanced_accuracy")),
                       "f1": m.get("cv_f1_macro"), "selected": m["model"] == selected})
    models.sort(key=lambda m: (m["baseline"], -(m["f1"] or 0), not m["selected"]))
    real = [m for m in models if not m["baseline"]]
    why = []
    if real:
        best_f1 = max(m["f1"] for m in real)
        top = [m["model"] for m in real if abs(m["f1"] - best_f1) < 0.0005]
        sel = next((m for m in real if m["selected"]), None)
        if sel:
            others = [m for m in real if not m["selected"]]
            next_best = max(others, key=lambda m: m["f1"]) if others else None
            why.append(f"{sel['model']} has the highest macro F1-score ({sel['f1']:.3f}), the score used to choose, "
                       f"because it treats the small REPEAT and REVIEW groups as fairly as the large PROMOTED group.")
            if len(top) > 1:
                why.append(f"{' and '.join(top)} tied on every score. The notebook keeps the first-ranked model unless a "
                           f"simpler one is within one standard deviation, so {sel['model']} was kept.")
            elif next_best:
                why.append(f"The next best was {next_best['model']} at {next_best['f1']:.3f}.")
            base = [m for m in models if m["baseline"] and m["accuracy"] is not None]
            if base:
                b = max(base, key=lambda m: m["accuracy"])
                why.append(f"Accuracy alone is misleading: the '{b['model'].replace('Baseline: ', '')}' baseline reaches "
                           f"{b['accuracy']:.3f} accuracy but only {b['f1']:.3f} macro F1, because most students are PROMOTED.")
    return {"labels": labels, "cm_rows": cm_rows, "col_totals": col_totals, "total": total_all, "correct": correct_all,
            "notes": notes, "class_rows": class_rows, "models": models, "why": why, "selected": selected,
            "test_rows": tm.get("n_test_rows"), "accuracy": tm.get("accuracy"), "f1_macro": tm.get("f1_macro"),
            "balanced_accuracy": tm.get("balanced_accuracy"),
            "precision_macro": (sum(c["precision"] for c in class_rows) / len(class_rows)) if class_rows else None}


@role_required(ADMIN)
def model_rules(request):
    """Every rule a student-year must meet before the model scores it, read from the app's settings,
    the model schema and the saved model's metadata (no numbers typed by hand)."""
    from promotion_ml import schema
    from promotion_ml.validation import LABELS as FIELD_LABELS
    acad = settings.ACADEMIC_SETTINGS
    health = mlservice.model_health()
    meta = health.get("metadata") or {}
    stats = meta.get("training", {}).get("feature_stats", {})
    n = acad["REQUIRED_MODULES_PER_YEAR"]

    def seen(field, unit=""):
        st = stats.get(field)
        if not st:
            return "—"
        lo, hi = round(st["min"], 1), round(st["max"], 1)
        return f"{lo:g}{unit}" if lo == hi else f"{lo:g}–{hi:g}{unit}"

    def usual(field, unit=""):
        st = stats.get(field)
        return f"{round(st['p01'], 1):g}–{round(st['p99'], 1):g}{unit}" if st else "—"

    conditions = [
        ("Registration", f"Exactly {n} modules registered for the student's programme, level and academic year",
         "Registrar sees the student's registrations", "Not scored: incomplete or too many registrations"),
        ("Compulsory modules", "Every compulsory module of that year is among the registrations",
         "Module list from the HoD", "Not scored: names the missing modules"),
        ("Marks", "Each module has CAT and SA entered, submitted by the lecturer and forwarded by the HoD",
         "Mark sheet status FORWARDED", "Not scored: names the module whose marks are not forwarded"),
        ("Year record", "Attendance, previous repeats and reassessment modules entered by the Registrar",
         "Student detail page", "Not scored: names the missing value"),
        ("Programme", ", ".join(schema.ALLOWED_PROGRAMMES), "Student record",
         "Not scored: the model never learned that programme"),
        ("Level", " or ".join(str(x) for x in schema.ALLOWED_LEVELS), "Student and module records", "Not scored"),
        ("Model", "The saved model loads and passes its checksum, version and schema checks", "Model health page",
         "No prediction is recorded until it is fixed"),
    ]
    inputs = [
        ("CAT mark", "Entered by the lecturer", f"0–{acad['CAT_MAX']}", "—"),
        ("SA mark", "Entered by the lecturer", f"0–{acad['SA_MAX']}", "—"),
        ("Final mark", "CAT + SA", f"0–{acad['CAT_MAX'] + acad['SA_MAX']}; pass mark {acad['PASS_MARK']:g}", "—"),
        ("Module credits", "Set by the HoD on the module", "1–60 (training used 12 per module)", "—"),
        ("Registered modules", "Count of registrations", f"exactly {n}", seen("registered_modules")),
        ("Passed / failed modules", f"Final mark at least {acad['PASS_MARK']:g} counts as passed",
         "passed + failed = registered", f"failed {seen('failed_modules')}"),
        ("Core modules failed", "Failed modules marked core", "0 up to the number failed", seen("core_modules_failed")),
        ("Registered credits", "Sum of module credits", f"1–{schema.MAX_CREDITS}", seen("registered_credits")),
        ("Earned credits", "Credits of passed modules", "0 up to registered credits", seen("earned_credits")),
        ("Semester 1 and 2 averages", "Credit-weighted mean of final marks in each semester", "0–100",
         f"{seen('semester_1_avg')} and {seen('semester_2_avg')}"),
        ("Annual average", "Mean of the two semester averages",
         f"0–100, within {schema.ANNUAL_AVG_TOLERANCE:g} point of that mean", seen("annual_avg")),
        ("Attendance", "Entered by the Registrar (%)", "0–100%", seen("attendance", "%")),
        ("Previous repeats", "Entered by the Registrar", "whole number, 0–10", seen("previous_repeats")),
        ("Reassessment modules", "Entered by the Registrar", "whole number, 0 up to registered modules (max 20)",
         seen("reassessment_modules")),
    ]
    drift = [(FIELD_LABELS.get(f, f.replace("_", " ")).capitalize(), usual(f, "%" if f == "attendance" else ""))
             for f in schema.BASE_NUMERIC_FEATURES if f in stats and stats[f]["p01"] != stats[f]["p99"]]
    confidence = [
        ("High", f"{acad['HIGH_CONFIDENCE_THRESHOLD'] * 100:.0f}% or more", "success",
         "Registrar checks the official records and regulations, then confirms or returns."),
        ("Medium", f"{acad['LOW_CONFIDENCE_THRESHOLD'] * 100:.0f}–{acad['HIGH_CONFIDENCE_THRESHOLD'] * 100 - 1:.0f}%",
         "warning", "Same checks, with extra care on the inputs."),
        ("Low", f"under {acad['LOW_CONFIDENCE_THRESHOLD'] * 100:.0f}%", "danger",
         "Registrar does a full manual review before confirming."),
    ]
    return render(request, "predictions/rules.html", {
        "conditions": conditions, "inputs": inputs, "drift": drift, "confidence": confidence, "meta": meta,
        "excluded": meta.get("excluded_inputs", []), "engineered": schema.ENGINEERED_FEATURES, "health": health})


def health_json(request):
    """Unauthenticated liveness check: reports only whether the model loaded, never any data."""
    h = mlservice.model_health()
    body = {"status": "ok" if h["ok"] else "degraded", "model_loaded": h["ok"]}
    if h["ok"]:
        body["model_version"] = h["metadata"]["model_version"]
    return JsonResponse(body, status=200 if h["ok"] else 503)
