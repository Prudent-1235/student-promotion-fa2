from django import forms
from django.conf import settings
from django.contrib.auth.forms import SetPasswordForm

from academics.models import Department
from .models import Role, User


class UserForm(forms.ModelForm):

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "role", "department", "is_active"]

    def __init__(self, *args, creating=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.creating = creating
        self.fields["department"].queryset = Department.objects.all()
        self.fields["is_active"].help_text = "Untick to deactivate: the account cannot sign in, but its records stay."
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["last_name"].help_text = ("The username is made from the last name, for example uwase "
                                              "(uwase2 if that is taken)." if creating else "")
        # Students are created by the Registrar with their student record, so the Administrator's
        # role list leaves Student out. A student account being edited keeps its own role.
        is_student = bool(self.instance.pk and self.instance.role == Role.STUDENT)
        self.fields["role"].choices = [("", "Choose a role")] + [
            c for c in Role.choices if c[0] != Role.STUDENT or is_student]
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-check-input" if isinstance(f.widget, forms.CheckboxInput) else "form-control")
        self.fields["role"].widget.attrs["class"] = "form-select"
        self.fields["department"].widget.attrs["class"] = "form-select"
        for f in self.fields.values():
            f.widget.attrs["autocomplete"] = "off"

    def clean(self):
        data = super().clean()
        role = data.get("role")
        if role in (Role.HOD, Role.LECTURER) and not data.get("department"):
            self.add_error("department", "Heads of Department and lecturers need a department.")
        if role == Role.STUDENT and self.creating:
            self.add_error("role", "Create student accounts from the Registrar's student records page.")
        return data


class FirstPasswordForm(SetPasswordForm):
    """First sign-in: choose a new password. It cannot stay the default starting password."""

    def clean_new_password1(self):
        pw = self.cleaned_data.get("new_password1")
        if pw and pw == settings.DEFAULT_ACCOUNT_PASSWORD:
            raise forms.ValidationError("Choose a password of your own, not the starting password.")
        return pw
