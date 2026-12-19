from django.contrib.auth import SESSION_KEY
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin

from .google_workspace import ADMIN_AUTH_SESSION_KEY, ADMIN_AUTH_SESSION_VALUE


class RejectedAuthenticationSessionMiddleware:
    """Remove stale DB sessions when Django rejects their authenticated user."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.session.get(SESSION_KEY) and not request.user.is_authenticated:
            request.session.flush()
        return self.get_response(request)


class MustChangePasswordMiddleware(MiddlewareMixin):
    """Keep authenticated users in the initial password-change flow."""

    allowed_url_names = {"initial_password_change", "logout", "health"}

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = request.user
        if (
            not user.is_authenticated
            or not user.must_change_password
            or not user.attendance_enabled
        ):
            return None
        # A dual-role user may use the Google Workspace session for management
        # while completing the initial local-password change before attendance use.
        if (
            request.path.startswith("/management/")
            and request.session.get(ADMIN_AUTH_SESSION_KEY) == ADMIN_AUTH_SESSION_VALUE
        ):
            return None
        match = request.resolver_match
        if match and match.url_name in self.allowed_url_names:
            return None
        return redirect("initial_password_change")
