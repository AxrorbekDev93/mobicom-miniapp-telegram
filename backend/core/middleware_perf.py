
import time
import logging
from django.db import connection
from django.conf import settings
from core.currency import currency_scope

logger = logging.getLogger("miniapp_perf")

class MiniAppPerfMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, 'AI_ASSISTANT_ENABLED', True) and (
            request.path.startswith('/api/assistant/') or
            (request.path == '/api/products/' and request.GET.get('assistant') == '1')
        ):
            from django.http import JsonResponse
            response = JsonResponse({'detail': 'AI_TEMPORARILY_DISABLED', 'message': 'AI yordamchi vaqtincha o‘chirilgan.'}, status=503)
            response['Cache-Control'] = 'no-store'
            return response
        start = time.perf_counter()
        q_start = len(connection.queries)

        with currency_scope():
            response = self.get_response(request)

        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        q_count = len(connection.queries) - q_start if settings.DEBUG else "disabled"

        path = request.path or ""
        if duration_ms >= 300 and (
            path.startswith("/api/")
            or "mini" in path.lower()
            or "product" in path.lower()
            or "catalog" in path.lower()
        ):
            logger.warning(
                "PERF path=%s method=%s status=%s time_ms=%s queries=%s",
                path,
                request.method,
                getattr(response, "status_code", "-"),
                duration_ms,
                q_count,
            )


        return response
