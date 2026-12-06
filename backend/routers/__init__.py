"""Tiny route registry: handlers are plain functions (unit-testable without a web server).
backend.main mounts them on FastAPI (or plain Starlette if FastAPI is unavailable)."""
ROUTES = []


def route(method: str, path: str):
    def deco(f):
        ROUTES.append((method, path, f))
        return f
    return deco


class HTTPError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class FileResult:
    def __init__(self, content: bytes, media_type: str, filename: str):
        self.content, self.media_type, self.filename = content, media_type, filename


def image_url(dataset_id: str, rel: str) -> str:
    return f"/artifacts/datasets/{dataset_id}/{rel}"
