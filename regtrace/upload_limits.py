"""Bound received upload bytes before multipart parsing can spool them to disk."""

from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse


class UploadSizeLimitMiddleware:
    def __init__(self, app, maximum: int = 11 * 1024 * 1024):
        self.app = app
        self.maximum = maximum  # 10 MiB file plus bounded multipart overhead.

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST" or scope.get("path") != "/api/documents":
            await self.app(scope, receive, send)
            return
        count = 0
        exceeded = False
        replied = False

        async def bounded_receive():
            nonlocal count, exceeded
            message = await receive()
            if message["type"] == "http.request":
                count += len(message.get("body", b""))
                if count > self.maximum:
                    exceeded = True
                    # The multipart parser closes its temporary files on this
                    # exception before converting it to an HTTP error.
                    raise MultiPartException("The upload body exceeds its size limit.")
            return message

        async def bounded_send(message):
            nonlocal replied
            if exceeded:
                if not replied:
                    replied = True
                    response = JSONResponse({"detail": "Upload a PDF or DOCX file no larger than 10 MiB."}, status_code=413)
                    await response(scope, receive, send)
                return
            await send(message)

        await self.app(scope, bounded_receive, bounded_send)
