from django.urls import path
from . import views

app_name = "academics"
urlpatterns = [
    path("hod/modules/", views.module_list, name="module_list"),
    path("hod/modules/new/", views.module_form, name="module_create"),
    path("hod/modules/<int:pk>/", views.module_form, name="module_edit"),
    path("modules/<int:pk>/delete/", views.module_delete, name="module_delete"),
    path("hod/reviews/", views.review_list, name="review_list"),
    path("hod/reviews/<int:pk>/", views.review_detail, name="review_detail"),
    path("lecturer/modules/", views.my_modules, name="my_modules"),
    path("lecturer/modules/<int:pk>/marks/", views.marks, name="marks"),
    path("student/registration/", views.registration, name="registration"),
    path("student/results/", views.my_results, name="my_results"),
    path("registrar/students/", views.student_list, name="student_list"),
    path("registrar/students/new/", views.student_create, name="student_create"),
    path("registrar/students/<int:pk>/", views.student_detail, name="student_detail"),
    path("rosters/", views.roster_list, name="roster_list"),
    path("rosters/<int:pk>/", views.roster_detail, name="roster_detail"),
    path("results/forwarded/", views.forwarded, name="forwarded"),
]
