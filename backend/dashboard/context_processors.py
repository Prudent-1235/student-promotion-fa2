"""Role-based sidebar. Hiding a link is cosmetic: every view enforces the role again in the backend."""
from django.conf import settings
from django.urls import reverse

MENUS = {
    "ADMIN": [
        ("Overview", [("Dashboard", "dashboard:home", "bi-speedometer2")]),
        ("Administration", [("Users and roles", "accounts:user_list", "bi-people"),
                            ("Audit log", "accounts:audit_log", "bi-journal-text")]),
        ("Results", [("Forwarded marks", "academics:forwarded", "bi-inboxes"),
                     ("Module rosters", "academics:roster_list", "bi-list-check")]),
        ("Promotion", [("Predictions", "predictions:list", "bi-cpu"),
                       ("Run batch prediction", "predictions:batch_new", "bi-collection-play"),
                       ("Model health", "predictions:model_health", "bi-heart-pulse"),
                       ("Model rules", "predictions:rules", "bi-card-checklist")]),
    ],
    "REGISTRAR": [
        ("Overview", [("Dashboard", "dashboard:home", "bi-speedometer2")]),
        ("Records", [("Students", "academics:student_list", "bi-person-vcard"),
                     ("Module rosters", "academics:roster_list", "bi-list-check"),
                     ("Forwarded marks", "academics:forwarded", "bi-inboxes")]),
        ("Promotion", [("Predictions", "predictions:list", "bi-cpu"),
                       ("Run batch prediction", "predictions:batch_new", "bi-collection-play"),
                       ("Model health", "predictions:model_health", "bi-heart-pulse")]),
    ],
    "HOD": [
        ("Overview", [("Dashboard", "dashboard:home", "bi-speedometer2")]),
        ("Department", [("Modules", "academics:module_list", "bi-journal-bookmark"),
                        ("Mark reviews", "academics:review_list", "bi-clipboard-check")]),
    ],
    "LECTURER": [
        ("Overview", [("Dashboard", "dashboard:home", "bi-speedometer2")]),
        ("Teaching", [("My modules", "academics:my_modules", "bi-journal-bookmark")]),
    ],
    "STUDENT": [
        ("Overview", [("Dashboard", "dashboard:home", "bi-speedometer2")]),
        ("My studies", [("Module registration", "academics:registration", "bi-pencil-square"),
                        ("My results", "academics:my_results", "bi-award")]),
    ],
}


def navigation(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    sections = []
    menu = list(MENUS.get(user.role, []))
    if settings.SHOW_DEMO_TOOLS and user.role == "ADMIN":
        menu.append(("Testing", [("Reset test data", "dashboard:reset_test_data", "bi-arrow-counterclockwise")]))
    for title, items in menu:
        links = []
        for label, name, icon in items:
            url = reverse(name)
            active = request.path == url or (url != "/" and request.path.startswith(url))
            links.append({"label": label, "url": url, "icon": icon, "active": active})
        sections.append({"title": title, "links": links})
    ctx = {"nav_sections": sections, "show_demo_tools": settings.SHOW_DEMO_TOOLS}
    if user.must_change_password:
        from accounts.forms import FirstPasswordForm
        ctx["first_password_form"] = FirstPasswordForm(user)
    return ctx
