from typing import cast

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password

from .models import User


class EmailAuthenticationForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "メールアドレスまたはパスワードを確認してください",
        "inactive": "メールアドレスまたはパスワードを確認してください",
    }
    username = forms.EmailField(label="メールアドレス", widget=forms.EmailInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(
        label="パスワード", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class AccountCreateForm(forms.ModelForm):
    password = forms.CharField(label="初期パスワード", widget=forms.PasswordInput, validators=[validate_password])

    class Meta:
        model = User
        fields = ["email", "name", "attendance_enabled", "slack_user_id", "legacy_id", "password"]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = user.email.strip().lower()
        user.set_password(self.cleaned_data["password"])
        # Only locally authenticated attendance users change an app password.
        user.must_change_password = bool(user.attendance_enabled)
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["name"]


class BillingProfileForm(forms.Form):
    legal_name = forms.CharField(label="請求書の発行者名/屋号", max_length=160)
    postal_code = forms.CharField(label="郵便番号", max_length=20, required=False)
    address = forms.CharField(label="住所", widget=forms.Textarea(attrs={"rows": 2}))
    phone_number = forms.CharField(label="電話番号", max_length=40, required=False)
    bank_name = forms.CharField(label="金融機関", max_length=120)
    branch_name = forms.CharField(label="支店", max_length=120)
    account_type = forms.CharField(label="口座種別", max_length=40)
    account_number = forms.CharField(label="口座番号", max_length=40)
    account_holder = forms.CharField(label="口座名義", max_length=120)
    is_invoice_registered = forms.BooleanField(label="適格請求書発行事業者", required=False)
    invoice_registration_number = forms.CharField(label="登録番号", max_length=20, required=False)

    def clean(self):
        cleaned = super().clean() or {}
        if cleaned.get("is_invoice_registered"):
            number = cleaned.get("invoice_registration_number", "").replace(" ", "")
            if len(number) != 14 or not number.startswith("T") or not number[1:].isdigit():
                self.add_error("invoice_registration_number", "Tに続く13桁の登録番号を入力してください")
        return cleaned


class InitialPasswordChangeForm(PasswordChangeForm):
    def save(self, commit=True):
        user = cast(User, super().save(commit=False))
        user.must_change_password = False
        if commit:
            user.save()
        return user


class ResetPasswordForm(SetPasswordForm):
    pass


class PasswordResetRequestForm(PasswordResetForm):
    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def save(self, *args, **kwargs):
        if not settings.PASSWORD_RESET_EMAIL_ENABLED:
            # Keep the same success response when mail is disabled or the
            # submitted address does not match an eligible account.
            return None
        extra_email_context = kwargs.pop("extra_email_context", None) or {}
        timeout = settings.PASSWORD_RESET_TIMEOUT
        extra_email_context["password_reset_timeout_hours"] = timeout // 3600
        extra_email_context["password_reset_timeout_minutes"] = (timeout + 59) // 60
        extra_email_context["password_reset_timeout_is_whole_hours"] = timeout % 3600 == 0
        kwargs["extra_email_context"] = extra_email_context
        return super().save(*args, **kwargs)


class AdminTemporaryPasswordResetForm(forms.Form):
    VERIFICATION_METHODS = (
        ("in_person", "対面で社員名簿と照合"),
        ("approved_video", "承認済みビデオ通話で社内名簿と照合"),
        ("approved_secondary", "会社承認済みの別経路で確認"),
    )

    verification_method = forms.ChoiceField(label="本人確認方法", choices=VERIFICATION_METHODS)
    identity_verified = forms.BooleanField(label="社内手順に沿って本人確認を完了しました")
    password1 = forms.CharField(
        label="一時パスワード",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="一時パスワード（確認）",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("入力したパスワードが一致しません")
        if password2:
            validate_password(password2, self.user)
        return password2
