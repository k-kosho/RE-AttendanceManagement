from django import forms

from accounts.forms import BillingProfileForm


class PeriodForm(forms.Form):
    year = forms.IntegerField(min_value=2000, max_value=2200, label="年")
    month = forms.IntegerField(min_value=1, max_value=12, label="月")

