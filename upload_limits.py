"""Bound browser-origin mutations and configuration request sizes before JSON parsing."""

from starlette.responses import JSONResponse


class UploadLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/datasets"):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        method = scope["method"]
        host = headers.get(b"host", b"").split(b":", 1)[0].lower()
        test_transport = (
            scope.get("client")
            and scope["client"][0] == "testclient"
            and host == b"testserver"
        )
        if host not in {b"localhost", b"127.0.0.1"} and not test_transport:
            return await JSONResponse(
                {"detail": "Local workspace host required"}, status_code=403
            )(scope, receive, send)
        problem = None
        if method in {"PUT", "POST", "DELETE"}:
            origin = headers.get(b"origin", b"").decode("latin1")
            if origin and origin not in {
                "http://127.0.0.1:5173",
                "http://localhost:5173",
                "http://127.0.0.1:8000",
                "http://localhost:8000",
            }:
                problem = (403, "Local workspace origin required")
            if scope["path"].rstrip("/") != "/api/datasets":
                length = headers.get(b"content-length", b"0")
                if (
                    b"transfer-encoding" in headers
                    or not length.isdigit()
                    or int(length) > 16384
                ):
                    problem = (413, "Configuration exceeds 16 KiB")
        if problem:
            return await JSONResponse({"detail": problem[1]}, status_code=problem[0])(
                scope, receive, send
            )
        await self.app(scope, receive, send)
