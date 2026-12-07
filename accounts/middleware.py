from django.contrib.auth import SESSION_KEY


class RejectedAuthenticationSessionMiddleware:
    """Remove stale DB sessions when Django rejects their authenticated user."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.session.get(SESSION_KEY) and not request.user.is_authenticated:
            request.session.flush()
        return self.get_response(request)
