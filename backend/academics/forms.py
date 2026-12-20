import re

from django import forms
from django.conf import settings

from accounts.models import Role, User
from .models import Module, Programme, Student, YearRecord

YEAR_RE = re.compile(r"^(\d{4})/(\d{4})$")


def style(form):
    for f in form.fields.values():
        w = f.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs.setdefault("class", "form-check-input")
        elif isinstance(w, (forms.Select,)):
            w.attrs.setdefault("class", "form-select")
        else:
            w.attrs.setdefault("class", "form-control")


def clean_year(value):
    m = YEAR_RE.match(value or "")
    if not m or int(m.group(2)) != int(m.group(1)) + 1:
        raise forms.ValidationError("Use the form 2025/2026 (second year = first year + 1).")
    return value


class ModuleForm(forms.ModelForm):
    class Meta:
        model = Module
        fields = ["code", "title", "credits", "level", "academic_year", "semester", "programme", "lecturer",
                  "is_compulsory", "is_core"]

    department_name = forms.ChoiceField(label="Department", required=False, disabled=True, choices=(),
                                      help_text="Your department. A Head of Department records modules only for it.")

    field_order = ["department_name", "code", "title", "credits", "level", "academic_year", "semester",
                   "programme", "lecturer", "is_compulsory", "is_core"]

    def __init__(self, *args, department=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.department = department
        # Shown read-only: the department always comes from the signed-in HoD, never from the form.
        if department:
            self.fields["department_name"].choices = [(department.pk, str(department))]
            self.fields["department_name"].initial = department.pk
        self.fields["programme"].help_text = "Only programmes of your department are listed."
        self.fields["programme"].queryset = Programme.objects.filter(department=department)
        self.fields["lecturer"].queryset = User.objects.filter(role=Role.LECTURER, department=department, is_active=True)
        self.fields["lecturer"].required = True
        self.fields["lecturer"].help_text = "Only active lecturers of your department are listed."
        if not self.instance.pk:
            self.initial.setdefault("academic_year", settings.ACADEMIC_SETTINGS["CURRENT_ACADEMIC_YEAR"])
            self.initial.setdefault("credits", 12)
        self.fields["credits"].help_text = "Training data: 12 credits a module, 10 modules and 120 credits a year."
        style(self)
        for f in self.fields.values():
            f.widget.attrs["autocomplete"] = "off"

    def _check_year_limit(self, data):
        limit = settings.ACADEMIC_SETTINGS["REQUIRED_MODULES_PER_YEAR"]
        if data.get("is_compulsory") and data.get("programme") and data.get("level") and data.get("academic_year"):
            others = Module.objects.filter(programme=data["programme"], level=data["level"],
                                           academic_year=data["academic_year"], is_compulsory=True)
            if self.instance.pk:
                others = others.exclude(pk=self.instance.pk)
            if others.count() >= limit:
                raise forms.ValidationError(
                    f"{data['programme']} level {data['level']} already has {limit} compulsory modules for "
                    f"{data['academic_year']}, the full year the model was trained on. Delete a module created by "
                    "mistake first, or untick Compulsory.")

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if not re.fullmatch(r"[A-Z]{3,6}[0-9]{3,4}", code):
            raise forms.ValidationError("Use letters followed by digits, for example ITLDB601.")
        return code

    def clean_academic_year(self):
        return clean_year(self.cleaned_data["academic_year"])

    def clean(self):
        data = super().clean()
        prog, lec = data.get("programme"), data.get("lecturer")
        if prog and prog.department_id != self.department.id:
            self.add_error("programme", "Choose a programme of your department.")
        if lec and lec.department_id != self.department.id:
            self.add_error("lecturer", "Choose a lecturer of your department.")
        self._check_year_limit(data)
        return data


class StudentCreateForm(forms.Form):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField(required=False)
    reg_number = forms.CharField(max_length=20, label="Registration number")
    programme = forms.ModelChoiceField(queryset=Programme.objects.all())
    level = forms.TypedChoiceField(choices=[(5, "Level 5"), (6, "Level 6"), (7, "Level 7")], coerce=int)
    academic_year = forms.CharField(max_length=9)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("academic_year", settings.ACADEMIC_SETTINGS["CURRENT_ACADEMIC_YEAR"])
        self.fields["last_name"].help_text = "The username is made from the last name, for example uwase (uwase2 if taken)."
        style(self)
        for f in self.fields.values():
            f.widget.attrs["autocomplete"] = "off"

    def clean_reg_number(self):
        r = self.cleaned_data["reg_number"].strip().upper()
        if not re.fullmatch(r"[0-9A-Z-]{5,20}", r):
            raise forms.ValidationError("Use 5–20 letters, digits or hyphens.")
        if Student.objects.filter(reg_number=r).exists():
            raise forms.ValidationError("A student with this registration number exists.")
        return r

    def clean_academic_year(self):
        return clean_year(self.cleaned_data["academic_year"])

class YearRecordForm(forms.ModelForm):
    class Meta:
        model = YearRecord
        fields = ["attendance", "previous_repeats", "reassessment_modules", "evidence_note"]
        labels = {"attendance": "Attendance (%)", "previous_repeats": "Previous repeats",
                  "reassessment_modules": "Modules sent to reassessment", "evidence_note": "Source or evidence"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style(self)
