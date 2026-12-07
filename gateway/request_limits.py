"""Bound encoded request bodies before JSON parsing, including chunked uploads."""
from fastapi import HTTPException
from starlette.responses import JSONResponse

MAX_BODY_BYTES = 9 * 1024 * 1024


class RequestSizeLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        try:
            declared = int(headers.get(b"content-length", 0))
        except ValueError:
            declared = -1
        if declared < 0 or declared > MAX_BODY_BYTES:
            return await JSONResponse({"detail": "Invalid or oversized request body."}, 413)(scope, receive, send)
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > MAX_BODY_BYTES:
                raise HTTPException(413, "Request body exceeds the size limit.")
            return message
        await self.app(scope, limited_receive, send)
