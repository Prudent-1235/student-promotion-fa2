from django.urls import path
from . import views

app_name = "predictions"
urlpatterns = [
    path("", views.prediction_list, name="list"),
    path("<int:pk>/", views.prediction_detail, name="detail"),
    path("run/<int:student_pk>/", views.run_single, name="run"),
    path("batch/", views.batch_new, name="batch_new"),
    path("batch/<int:pk>/", views.batch_detail, name="batch_detail"),
    path("model/", views.model_health, name="model_health"),
    path("rules/", views.model_rules, name="rules"),
]
