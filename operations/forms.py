from django import forms


class BillingPeriodForm(forms.Form):
    year = forms.IntegerField(min_value=2000, max_value=2200, label="年")
    month = forms.IntegerField(min_value=1, max_value=12, label="月")


class ReissueForm(BillingPeriodForm):
    user_id = forms.UUIDField(widget=forms.HiddenInput)

