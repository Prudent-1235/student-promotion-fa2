from django.contrib import messages
from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from dashboard.tables import table
from .audit import audit
from .defaults import DefaultPasswordMissing, set_default_password
from .forms import FirstPasswordForm, UserForm
from .models import AuditLog, Role, User
from .permissions import ADMIN, role_required
from .usernames import username_from_last_name


class LoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.request.POST.get("remember") == "on":
            self.request.session.set_expiry(settings.REMEMBER_ME_DAYS * 24 * 60 * 60)
        else:
            self.request.session.set_expiry(0)  # ends when the browser closes
        return response


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "registration/password_change.html"
    success_url = reverse_lazy("dashboard:home")

    def form_valid(self, form):
        if form.cleaned_data.get("new_password1") == settings.DEFAULT_ACCOUNT_PASSWORD:
            form.add_error("new_password1", "Choose a password of your own, not the starting password.")
            return self.form_invalid(form)
        response = super().form_valid(form)
        user = self.request.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        audit(self.request, "PASSWORD_CHANGE", f"{user.username} changed their password", obj=user)
        messages.success(self.request, "Your password was changed.")
        return response


@role_required(ADMIN)
def user_list(request):
    t = table(request, User.objects.select_related("department"),
              search=("username", "first_name", "last_name", "email"),
              sorts={"username": "username", "name": "last_name", "role": "role", "joined": "date_joined",
                     "last": "last_login"},
              default_sort="username", filters={"role": "role", "active": "is_active"})
    filter_fields = [{"name": "role", "label": "Role", "options": Role.choices, "current": t["filters"].get("role", "")},
                     {"name": "active", "label": "Status", "options": [("True", "Active"), ("False", "Deactivated")],
                      "current": t["filters"].get("active", "")}]
    return render(request, "accounts/user_list.html", {"t": t, "filter_fields": filter_fields, "default_sort": "username"})


@role_required(ADMIN)
def user_create(request):
    form = UserForm(request.POST or None, creating=True)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.username = username_from_last_name(user.last_name)
        try:
            set_default_password(user)
        except DefaultPasswordMissing as exc:
            messages.error(request, str(exc))
            return render(request, "accounts/user_form.html", {"form": form, "creating": True})
        user.save()
        audit(request, "USER_CREATE", f"Created {user.username} as {user.get_role_display()}", obj=user, role=user.role)
        messages.success(request, f"User created. {user.get_full_name()} signs in as {user.username} with the "
                                  "starting password and chooses their own at first sign-in.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html", {"form": form, "creating": True})


@role_required(ADMIN)
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    before = {"role": user.role, "is_active": user.is_active, "department": user.department_id}
    form = UserForm(request.POST or None, instance=user)
    if request.method == "POST" and form.is_valid():
        if user == request.user and (form.cleaned_data["role"] != Role.ADMIN or not form.cleaned_data["is_active"]):
            form.add_error(None, "You cannot remove your own administrator role or deactivate yourself.")
        elif user.role == Role.STUDENT and form.cleaned_data["role"] != Role.STUDENT:
            form.add_error("role", "A student account keeps the Student role.")
        else:
            user = form.save()
            after = {"role": user.role, "is_active": user.is_active, "department": user.department_id}
            audit(request, "USER_UPDATE", f"Updated {user.username}", obj=user, before=before, after=after)
            messages.success(request, f"User {user.username} updated.")
            return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html", {"form": form, "creating": False, "obj": user})


@role_required(ADMIN)
@require_POST
def user_toggle_active(request, pk):
    """Deactivate or reactivate an account from the users list. A deactivated account cannot sign in,
    but its records, marks and audit history stay."""
    user = get_object_or_404(User, pk=pk)
    nxt = request.POST.get("next", "")
    back = nxt if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}) else "accounts:user_list"
    if user == request.user:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect(back)
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    action = "USER_REACTIVATE" if user.is_active else "USER_DEACTIVATE"
    audit(request, action, f"{'Reactivated' if user.is_active else 'Deactivated'} {user.username}", obj=user,
          before={"is_active": not user.is_active}, after={"is_active": user.is_active})
    messages.success(request, f"{user.username} is now {'active and can sign in' if user.is_active else 'deactivated and cannot sign in'}.")
    return redirect(back)


@role_required(ADMIN)
@require_POST
def user_reset_password(request, pk):
    user = get_object_or_404(User, pk=pk)
    try:
        set_default_password(user)
    except DefaultPasswordMissing as exc:
        messages.error(request, str(exc))
        return redirect("accounts:user_edit", pk=pk)
    user.save()
    audit(request, "USER_PASSWORD_RESET", f"Reset password for {user.username} to the starting password", obj=user)
    messages.success(request, f"{user.username} now has the starting password and must choose a new one at next sign-in.")
    return redirect("accounts:user_edit", pk=pk)


@require_POST
def first_password(request):
    """The first-sign-in pop-up posts here. Only for accounts that still have a starting password."""
    user = request.user
    if not user.must_change_password:
        return redirect("dashboard:home")
    form = FirstPasswordForm(user, request.POST)
    if form.is_valid():
        form.save()
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        audit(request, "PASSWORD_CHANGE", f"{user.username} set their own password at first sign-in", obj=user)
        messages.success(request, "Your new password is saved. Welcome!")
    else:
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
    return redirect("dashboard:home")


@role_required(ADMIN)
def audit_log(request):
    actions = AuditLog.objects.values_list("action", flat=True).distinct().order_by("action")
    t = table(request, AuditLog.objects.select_related("actor"),
              search=("summary", "actor__username", "object_id"),
              sorts={"time": "created_at", "action": "action", "actor": "actor__username"},
              default_sort="-time", filters={"action": "action", "role": "actor_role"}, per_page=25)
    filter_fields = [{"name": "action", "label": "Action", "options": [(a, a) for a in actions], "current": t["filters"].get("action", "")},
                     {"name": "role", "label": "Role", "options": Role.choices, "current": t["filters"].get("role", "")}]
    return render(request, "accounts/audit_log.html", {"t": t, "filter_fields": filter_fields, "default_sort": "-time"})
