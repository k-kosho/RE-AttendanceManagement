import uuid

from django.db import models


class BillNotice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period = models.DateField()
    channel_id = models.CharField(max_length=80)
    message_ts = models.CharField(max_length=40)
    text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "請求Slack投稿"
        verbose_name_plural = "請求Slack投稿"

    def __str__(self):
        return f"{self.period} / {self.channel_id} / {self.message_ts}"
