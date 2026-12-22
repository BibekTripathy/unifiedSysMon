"""Refuses request bodies that are too large, before they are held in memory."""
from fastapi import HTTPException
from fastapi.responses import JSONResponse

TOO_LARGE = "Request body too large"


class BodyLimitMiddleware:
    """
    FastAPI reads a whole body before it checks the login, so without a limit anyone
    could fill the server's memory. A plain ASGI middleware, because it has to see the
    body as it arrives.
    """

    def __init__(self, app, max_bytes):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # A declared length that is too big is refused without reading anything.
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            response = JSONResponse(status_code=413, content={"detail": TOO_LARGE})
            await response(scope, receive, send)
            return

        # Chunked requests declare no length, so count the bytes as they are read.
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # FastAPI passes an HTTPException through; any other error raised
                    # while it reads the body would become a 400.
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)
