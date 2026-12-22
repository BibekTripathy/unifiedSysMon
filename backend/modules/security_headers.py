"""Response headers that limit what a browser will do with this app's pages."""

import settings

# Sent with every response.
COMMON_HEADERS = {
    "X-Content-Type-Options": "nosniff",  # never guess a different content type
    "X-Frame-Options": "DENY",            # no framing, so nobody can trick a click on "Kill"
    "Referrer-Policy": "no-referrer",
}

# What the frontend may load: only its own files, plus Google Fonts. It calls other
# servers when you switch to them, so connections to any http(s) address are allowed.
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data:",
    "connect-src 'self' http: https:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

# The API documentation pages load their scripts from a CDN and use an inline script.
# Exact paths: anything else, such as /docsx, is one of the app's own pages. So are these
# when the documentation is turned off.
DOCS_PATHS = ("/docs", "/docs/oauth2-redirect", "/redoc")


def add_security_headers(path, headers):
    headers.update(COMMON_HEADERS)
    if path.startswith("/api/"):
        headers["Cache-Control"] = "no-store"  # system data and tokens stay out of caches
    elif not (settings.DOCS_ENABLED and path in DOCS_PATHS):
        headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
