from django.urls import path
from . import views

app_name = "dashboard"
urlpatterns = [
    path("", views.home, name="home"),
    path("testing/reset/", views.reset_test_data, name="reset_test_data"),
]
