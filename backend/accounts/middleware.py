from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

PUBLIC_PREFIXES = ("/accounts/login/", "/static/", "/health/")


class LoginRequiredMiddleware:
    """Every page needs a session, except login, static files and the health check."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated and not request.path.startswith(PUBLIC_PREFIXES):
            return redirect(f"{reverse(settings.LOGIN_URL)}?next={request.path}")
        if request.user.is_authenticated and request.user.must_change_password:
            # A starting password: only the dashboard (which shows the blocking pop-up), the pop-up's own
            # form, the full password page and sign-out are open. Everything else, any POST included, is refused.
            allowed = {reverse("dashboard:home"), reverse("accounts:first_password"),
                       reverse("accounts:password_change"), reverse("logout")}
            if request.path not in allowed and not request.path.startswith("/static/"):
                return redirect("dashboard:home")
            if request.method == "POST" and request.path == reverse("dashboard:home"):
                return redirect("dashboard:home")
        return self.get_response(request)
