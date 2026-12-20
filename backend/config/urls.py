from django.contrib.auth import views as auth_views
from django.urls import include, path

from accounts.views import LoginView
from predictions.views import health_json

urlpatterns = [
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/", include("accounts.urls")),
    path("predictions/", include("predictions.urls")),
    path("health/", health_json, name="health"),
    path("", include("academics.urls")),
    path("", include("dashboard.urls")),
]

handler403 = "dashboard.views.forbidden"
handler404 = "dashboard.views.not_found"
