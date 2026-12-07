from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password

from .models import User


class EmailAuthenticationForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "メールアドレスまたはパスワードを確認してください",
        "inactive": "メールアドレスまたはパスワードを確認してください",
    }
    username = forms.EmailField(label="メールアドレス", widget=forms.EmailInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(label="パスワード", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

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
        cleaned = super().clean()
        if cleaned.get("is_invoice_registered"):
            number = cleaned.get("invoice_registration_number", "").replace(" ", "")
            if len(number) != 14 or not number.startswith("T") or not number[1:].isdigit():
                self.add_error("invoice_registration_number", "Tに続く13桁の登録番号を入力してください")
        return cleaned


class UpdatePasswordForm(PasswordChangeForm):
    pass


class ResetPasswordForm(SetPasswordForm):
    pass
