"""Accept only requests that were addressed to this machine by a loopback name."""
import re

from fastapi.responses import JSONResponse

# Starlette's TrustedHostMiddleware splits the header at the first ":", which cannot
# handle "[::1]:port", so the check is written here.
_LOOPBACK_HOST = re.compile(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?", re.IGNORECASE)


class LoopbackHostMiddleware:
    """
    Stops DNS rebinding: a website can point its own domain name at 127.0.0.1, but the
    browser still sends that name in the Host header.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
            if not _LOOPBACK_HOST.fullmatch(host):
                response = JSONResponse(status_code=400, content={"detail": "Invalid host header"})
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
