from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .google_workspace import ADMIN_AUTH_SESSION_KEY, ADMIN_AUTH_SESSION_VALUE


def attendance_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.user.password_reset_required:
            messages.error(request, "先にパスワード再設定メールから新しいパスワードを登録してください")
            return redirect("password_reset")
        if not request.user.can_use_attendance:
            messages.error(request, "勤怠機能を利用できるアカウントではありません")
            return redirect("user_login")
        return view(request, *args, **kwargs)

    return wrapped


def admin_required(view):
    @login_required(login_url="admin_login")
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.session.get(ADMIN_AUTH_SESSION_KEY) != ADMIN_AUTH_SESSION_VALUE:
            return redirect("admin_login")
        if request.user.password_reset_required:
            messages.error(request, "先にパスワード再設定を完了してください")
            return redirect("password_reset")
        if not request.user.is_active or not request.user.is_admin:
            messages.error(request, "管理者権限がありません")
            return redirect("admin_login")
        return view(request, *args, **kwargs)

    return wrapped
