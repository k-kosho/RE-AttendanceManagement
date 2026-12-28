import uuid

from django import forms
from django.utils import timezone

from projects.models import Project

from .models import AttendanceDraft

DATETIME_LOCAL_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"]


class AttendanceForm(forms.Form):
    project = forms.ModelChoiceField(label="PJ", queryset=Project.objects.none())
    content = forms.CharField(label="作業内容", widget=forms.Textarea(attrs={"rows": 3}))
    start_at = forms.DateTimeField(
        label="開始時刻",
        input_formats=DATETIME_LOCAL_FORMATS,
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )
    end_at = forms.DateTimeField(
        label="終了時刻",
        input_formats=DATETIME_LOCAL_FORMATS,
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, user, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["project"].queryset = Project.objects.filter(active=True, users=user)
        allowed = Project.objects.filter(active=True)
        project_field = self.fields["project"]
        assert isinstance(project_field, forms.ModelChoiceField)
        project_field.queryset = allowed.filter(available_to_all=True) | allowed.filter(users=user)
        if instance:
            self.initial.setdefault("project", instance.project_id)
            self.initial.setdefault("content", instance.work_content)
            if instance.start_at:
                self.initial.setdefault("start_at", timezone.localtime(instance.start_at))
            if instance.end_at:
                self.initial.setdefault("end_at", timezone.localtime(instance.end_at))

    def clean(self):
        cleaned = super().clean() or {}
        start, end = cleaned.get("start_at"), cleaned.get("end_at")
        if start and end:
            seconds = (end - start).total_seconds()
            if seconds <= 0 or seconds >= 24 * 60 * 60:
                raise forms.ValidationError("勤務時間は0時間超24時間未満にしてください")
        return cleaned


class DraftForm(forms.ModelForm):
    start_at = forms.DateTimeField(
        required=False,
        input_formats=DATETIME_LOCAL_FORMATS,
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )
    end_at = forms.DateTimeField(
        required=False,
        input_formats=DATETIME_LOCAL_FORMATS,
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )

    class Meta:
        model = AttendanceDraft
        fields = ["project", "work_content", "start_at", "end_at"]
        labels = {"work_content": "作業内容"}
        widgets = {"work_content": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["project"].queryset = Project.objects.filter(active=True, users=user)
        allowed = Project.objects.filter(active=True)
        project_field = self.fields["project"]
        assert isinstance(project_field, forms.ModelChoiceField)
        project_field.queryset = (allowed.filter(available_to_all=True) | allowed.filter(users=user)).distinct()
