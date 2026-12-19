"""Redact common credentials and personal data from application log records."""
import logging
import re


_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_SLACK_TOKEN = re.compile(r"\bxox[a-z]-[A-Za-z0-9-]+\b")
_BEARER = re.compile(r"\bBearer\s+[^\s,;]+", re.IGNORECASE)
_LABELED_SECRET = re.compile(
    r"\b(password|passwd|token|secret(?:_key)?|api[_-]?key|authorization|cookie)"
    r"(\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
    re.IGNORECASE,
)
_LABELED_BANK = re.compile(
    r"\b(bank(?:[_ -]?(?:account|number|details))?|account[_ -]?number)"
    r"(\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
    re.IGNORECASE,
)
_LABELED_SECRET_JA = re.compile(
    r"(パスワード|トークン|シークレット|APIキー|認証情報)(\s*[:=：]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_LABELED_BANK_JA = re.compile(
    r"(銀行口座|口座(?:番号|情報)?|振込先)(\s*[:=：]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_RESET_PATH = re.compile(
    r"(/password-reset/)[A-Za-z0-9_-]+/[A-Za-z0-9-]+/?", re.IGNORECASE
)
_QUERY_STRING = re.compile(r"(https?://[^\s?#]+)\?[^\s#]*", re.IGNORECASE)
_REQUEST_QUERY = re.compile(r"\?[^\s#]+")


def _redact(message):
    message = _EMAIL.sub("[email redacted]", message)
    message = _SLACK_TOKEN.sub("[token redacted]", message)
    message = _BEARER.sub("Bearer [redacted]", message)
    message = _LABELED_SECRET.sub(r"\1\2[redacted]", message)
    message = _LABELED_BANK.sub(r"\1\2[redacted]", message)
    message = _LABELED_SECRET_JA.sub(r"\1\2[redacted]", message)
    message = _LABELED_BANK_JA.sub(r"\1\2[redacted]", message)
    message = _RESET_PATH.sub(r"\1[redacted]/[redacted]/", message)
    message = _QUERY_STRING.sub(r"\1?[redacted]", message)
    return _REQUEST_QUERY.sub("?[redacted]", message)


class SafeLogFilter(logging.Filter):
    """Drop exception values and redact sensitive material from the message."""

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:
            message = "Log message could not be formatted"
        record.msg = _redact(str(message))
        record.args = ()
        if record.exc_info:
            exception_type = record.exc_info[0]
            name = getattr(exception_type, "__name__", "Exception")
            record.msg = f"{record.msg} (exception details redacted: {name})"
            record.exc_info = None
            record.exc_text = None
        record.stack_info = None
        return True
