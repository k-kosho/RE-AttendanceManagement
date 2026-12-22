from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path

from accounts import views as account_views
from accounts.admin_site import management_site
from frontend import views as frontend_views
from operations import views as operation_views

urlpatterns = [
    path("health/", operation_views.health, name="health"),
    path("", account_views.home, name="home"),
    path("login/", account_views.user_login, name="user_login"),
    path("management/login/", account_views.admin_login, name="admin_login"),
    path("management/login/google/", account_views.google_workspace_login, name="google_workspace_login"),
    path(
        "management/login/google/callback/", account_views.google_workspace_callback, name="google_workspace_callback"
    ),
    path("logout/", account_views.logout_view, name="logout"),
    path("password/change/", account_views.InitialPasswordChangeView.as_view(), name="initial_password_change"),
    path("password-reset/", account_views.PasswordResetRequestView.as_view(), name="password_reset"),
    path(
        "password-reset/sent/",
        auth_views.PasswordResetDoneView.as_view(template_name="registration/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/", account_views.PasswordResetConfirm.as_view(), name="password_reset_confirm"
    ),
    path(
        "password-reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(template_name="registration/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    path("attendance/", include("attendance.urls")),
    path("billing/", include("billing.urls")),
    path("management/", operation_views.dashboard, name="management_dashboard"),
    path("management/operations/", include("operations.urls")),
    path("management/db/", management_site.urls),
    path("api/v1/", include("api.urls")),
    path("app", frontend_views.app_shell, name="frontend_app_no_slash"),
    path("app/", frontend_views.app_shell, name="frontend_app"),
    re_path(r"^app/.+$", frontend_views.app_shell, name="frontend_app_route"),
]
