from fastapi import Request
from fastapi.encoders import jsonable_encoder


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "")


def envelope(
    request: Request,
    data=None,
    *,
    code: str = "OK",
    message: str = "success",
) -> dict:
    return {
        "code": code,
        "message": message,
        "data": jsonable_encoder(data),
        "request_id": get_request_id(request),
    }
