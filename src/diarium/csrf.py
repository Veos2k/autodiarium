"""CSRF middleware for cookie-authenticated requests."""
import hmac


class CSRFMiddleware:
    """CSRF protection for cookie-authenticated POST/PUT requests.

    Bearer header requests are exempt.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        if method not in ("POST", "PUT", "DELETE"):
            await self.app(scope, receive, send)
            return

        # Check if bearer header is present (exempt)
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                auth = v.decode("utf-8")
                if auth.startswith("Bearer "):
                    await self.app(scope, receive, send)
                    return

        # Check for cookie auth
        cookie_header = None
        for k, v in scope.get("headers", []):
            if k == b"cookie":
                cookie_header = v.decode("utf-8")

        if not cookie_header or "token=" not in cookie_header:
            # Not cookie-authenticated, let through
            await self.app(scope, receive, send)
            return

        # Cookie-authenticated: check CSRF
        csrf_header = None
        for k, v in scope.get("headers", []):
            if k == b"x-csrf":
                csrf_header = v.decode("utf-8")

        # Get csrf cookie
        csrf_cookie = None
        if cookie_header:
            for part in cookie_header.split(";"):
                part = part.strip()
                if part.startswith("csrf="):
                    csrf_cookie = part[5:]

        if not csrf_header or not csrf_cookie or not hmac.compare_digest(csrf_header, csrf_cookie):
            response = {
                "type": "http.response.start",
                "status": 403,
                "headers": [[b"content-type", b"application/json"]],
            }
            await send(response)
            await send({
                "type": "http.response.body",
                "body": b'{"error": "CSRF mismatch"}',
            })
            return

        await self.app(scope, receive, send)
