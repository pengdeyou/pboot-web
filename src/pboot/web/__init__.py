"""Pboot framework, high performance, easy to learn, fast to code, ready for production.

Pboot keeps the FastAPI and Flask API surfaces and adds a Flask-style
application layer on top: application contexts, sessions, templates,
blueprints, signals, a test client and a command line interface. Its ASGI
layer, validation and template engine are pboot's own components (``kernel``,
``validator`` and ``view``), shipped with the framework on the same release
cadence, so the stack can change below the API without an external schedule.
"""

import sys

from pboot.kernel import status as status
from pboot.web._internal.applications import Pboot as Pboot
from pboot.web._internal.version import __version__ as __version__

from . import app as app
from . import json as json
from . import logging as logging
from ._internal.arrow_fast import arrow_bytes_response as arrow_bytes_response
from ._internal.json_fast import json_bytes_response as json_bytes_response
from .background import BackgroundTasks as BackgroundTasks
from .blueprints import Blueprint as Blueprint
from .config import Config as Config
from .ctx import after_this_request as after_this_request
from .ctx import copy_current_request_context as copy_current_request_context
from .ctx import has_app_context as has_app_context
from .ctx import has_request_context as has_request_context
from .datastructures import UploadFile as UploadFile
from .exceptions import HTTPException as HTTPException
from .exceptions import WebSocketException as WebSocketException
from .globals import current_app as current_app
from .globals import g as g
from .globals import request as request
from .globals import session as session
from .helpers import abort as abort
from .helpers import flash as flash
from .helpers import get_debug_flag as get_debug_flag
from .helpers import get_flashed_messages as get_flashed_messages
from .helpers import get_load_dotenv as get_load_dotenv
from .helpers import get_root_path as get_root_path
from .helpers import get_template_attribute as get_template_attribute
from .helpers import make_response as make_response
from .helpers import redirect as redirect
from .helpers import send_file as send_file
from .helpers import send_from_directory as send_from_directory
from .helpers import stream_with_context as stream_with_context
from .helpers import url_for as url_for
from .json import jsonify as jsonify
from .param_functions import Body as Body
from .param_functions import Cookie as Cookie
from .param_functions import Depends as Depends
from .param_functions import File as File
from .param_functions import Form as Form
from .param_functions import Header as Header
from .param_functions import Path as Path
from .param_functions import Query as Query
from .param_functions import Security as Security
from .routing import APIRouter as APIRouter
from .sessions import SecureCookieSession as SecureCookieSession
from .sessions import SecureCookieSessionInterface as SecureCookieSessionInterface
from .sessions import SessionInterface as SessionInterface
from .signals import appcontext_popped as appcontext_popped
from .signals import appcontext_pushed as appcontext_pushed
from .signals import appcontext_tearing_down as appcontext_tearing_down
from .signals import before_render_template as before_render_template
from .signals import got_request_exception as got_request_exception
from .signals import message_flashed as message_flashed
from .signals import request_finished as request_finished
from .signals import request_started as request_started
from .signals import request_tearing_down as request_tearing_down
from .signals import template_rendered as template_rendered
from .sse import EventSourceResponse as EventSourceResponse
from .sse import ServerSentEvent as ServerSentEvent
from .views import MethodView as MethodView
from .views import View as View
from .websockets import WebSocket as WebSocket
from .websockets import WebSocketDisconnect as WebSocketDisconnect
from .wrappers import Request as Request
from .wrappers import Response as Response

# 模板相关名字惰性导出：view 只在真正用模板时才导入（约 40 ms 的启动开销）
_LAZY_MODULE_EXPORTS = frozenset({"cli"})
_LAZY_TEMPLATING_EXPORTS = frozenset(
    {
        "Jinja2Templates",
        "render_template",
        "render_template_string",
        "stream_template",
        "stream_template_string",
    }
)


def __getattr__(name: str) -> object:
    if name in _LAZY_MODULE_EXPORTS:
        import importlib

        value = importlib.import_module(f".{name}", __name__)
        sys.modules[__name__].__dict__[name] = value
        return value
    if name in _LAZY_TEMPLATING_EXPORTS:
        from . import templating

        value = getattr(templating, name)
        sys.modules[__name__].__dict__[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
