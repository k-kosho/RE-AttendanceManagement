from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_GET


@require_GET
def app_shell(request, *args, **kwargs):
    index_path = settings.FRONTEND_DIST_DIR / "index.html"
    try:
        document = index_path.read_text(encoding="utf-8")
    except OSError:
        return HttpResponse(
            "Frontend assets are not built. Run `npm run build` in frontend/.",
            status=503,
            content_type="text/plain; charset=utf-8",
        )

    response = HttpResponse(document, content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response
