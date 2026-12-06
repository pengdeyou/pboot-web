from http import HTTPStatus

from pboot.kernel.exceptions import HTTPException
from pboot.kernel.requests import Request
from pboot.kernel.responses import HTMLResponse, Response
from pboot.kernel.status import WS_1008_POLICY_VIOLATION

from pboot.web._internal.json_fast import fast_json_response
from pboot.web._internal.utils import is_body_allowed_for_status_code
from pboot.web.encoders import jsonable_encoder
from pboot.web.exceptions import RequestValidationError, WebSocketRequestValidationError
from pboot.web.websockets import WebSocket

#: Flask / Werkzeug 的默认错误描述
FLASK_ERROR_DESCRIPTIONS: dict[int, str] = {
    400: "The browser (or proxy) sent a request that this server could not understand.",
    401: "The server could not verify that you are authorized to access the "
    "URL requested. You either supplied the wrong credentials (e.g. a bad "
    "password), or your browser doesn't understand how to supply the "
    "credentials required.",
    403: "You don't have the permission to access the requested resource. "
    "It is either read-protected or not readable by the server.",
    404: "The requested URL was not found on the server. If you entered the "
    "URL manually please check your spelling and try again.",
    405: "The method is not allowed for the requested URL.",
    413: "The data value transmitted exceeds the capacity limit.",
    422: "The request was well-formed but was unable to be followed due to "
    "semantic errors.",
    500: "The server encountered an internal error and was unable to complete "
    "your request. Either the server is overloaded or there is an error in "
    "the application.",
}


def flask_error_page(status_code: int, detail: str = "") -> str:
    """Build the default error page, the way Flask does it.

    Flask answers with an HTML page, FastAPI with JSON. Routes registered
    with the Flask style get the HTML page.
    """
    if not detail:
        description = FLASK_ERROR_DESCRIPTIONS.get(
            status_code, "The server encountered an error."
        )
    else:
        description = str(detail)

    try:
        name = HTTPStatus(status_code).phrase
    except ValueError:
        name = "Error"

    return (
        "<!doctype html>\n"
        "<html lang=en>\n"
        f"<title>{status_code} {name}</title>\n"
        f"<h1>{name}</h1>\n"
        f"<p>{description}</p>\n"
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> Response:
    headers = getattr(exc, "headers", None)
    if not is_body_allowed_for_status_code(exc.status_code):
        return Response(status_code=exc.status_code, headers=headers)

    route = request.scope.get("route")

    if request.scope.get("pboot_flask_style") or getattr(
        route, "pboot_flask_style", False
    ):
        # Flask 风格的路由返回 HTML 错误页，和 Flask 一致。
        detail = str(exc.detail or "")

        try:
            default_detail = HTTPStatus(exc.status_code).phrase
        except ValueError:
            default_detail = ""

        if detail == default_detail:
            # 没有自定义描述，用 Flask 的默认文案
            detail = ""

        return HTMLResponse(
            flask_error_page(exc.status_code, detail),
            status_code=exc.status_code,
            headers=headers,
        )

    # 404/405 这类默认错误响应是热路径上的常客（扫描器、拼错的静态资源），
    # 没必要为固定的一条 detail 走 json.dumps + init_headers。
    return fast_json_response(
        {"detail": exc.detail}, status_code=exc.status_code, headers=headers
    )


async def request_validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> Response:
    return fast_json_response(
        {"detail": jsonable_encoder(exc.errors())},
        status_code=422,
    )


async def websocket_request_validation_exception_handler(
    websocket: WebSocket, exc: WebSocketRequestValidationError
) -> None:
    await websocket.close(
        code=WS_1008_POLICY_VIOLATION, reason=jsonable_encoder(exc.errors())
    )
