from urllib.parse import urlencode

from django.contrib.admin import AdminSite
from django.shortcuts import redirect

from .google_workspace import ADMIN_AUTH_SESSION_KEY, ADMIN_AUTH_SESSION_VALUE


class AllowlistAdminSite(AdminSite):
    site_header = "勤怠管理"
    site_title = "勤怠管理"
    index_title = "管理データ"
    login_url = "/management/login/"

    def has_permission(self, request):
        user = request.user
        return bool(
            user.is_authenticated
            and request.session.get(ADMIN_AUTH_SESSION_KEY) == ADMIN_AUTH_SESSION_VALUE
            and user.is_active
            and user.is_admin
            and not user.password_reset_required
        )

    def login(self, request, extra_context=None):
        next_url = request.GET.get("next", "/management/db/")
        return redirect(f"/management/login/?{urlencode({'next': next_url})}")


management_site = AllowlistAdminSite(name="management_admin")
