"""Small Slack Web API client; secrets are read from Django settings."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


class SlackError(Exception):
    pass


def api(method, payload):
    if not settings.SLACK_BOT_TOKEN:
        raise SlackError("SLACK_BOT_TOKEN が設定されていません")
    request = Request(
        f"https://slack.com/api/{method}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.SLACK_BOT_TOKEN}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SlackError(f"Slack APIへの接続に失敗しました: {type(exc).__name__}") from exc
    if not result.get("ok"):
        raise SlackError(f"Slack APIエラー: {result.get('error', 'unknown_error')}")
    return result


def send_dm(user_id, text):
    opened = api("conversations.open", {"users": user_id})
    channel = opened.get("channel", {}).get("id")
    if not channel:
        raise SlackError("SlackのDMチャンネルを開けませんでした")
    return api("chat.postMessage", {"channel": channel, "text": text})


def post_channel(text):
    if not settings.BILL_CHANNEL_ID:
        raise SlackError("BILL_CHANNEL_ID が設定されていません")
    return api("chat.postMessage", {"channel": settings.BILL_CHANNEL_ID, "text": text})


def unreacted_users(notice, users):
    result = api("reactions.get", {"channel": notice.channel_id, "timestamp": notice.message_ts})
    reacted_ids = set()
    for reaction in result.get("message", {}).get("reactions", []):
        reacted_ids.update(reaction.get("users", []))
    return [user for user in users if user.slack_user_id and user.slack_user_id not in reacted_ids]
