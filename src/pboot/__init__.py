"""Pboot framework, high performance, easy to learn, fast to code, ready for production.

Everything public lives here: ``from pboot import Pboot``, ``Blueprint``,
``render_template``, ``jsonify`` and so on. The framework body itself is
``pboot.web``, the ASGI layer is ``pboot.kernel``, validation is
``pboot.validator`` and the template engine is ``pboot.view`` — one namespace,
so no import of ours can collide with a package of the same name or be shadowed
by a local variable.
"""

import sys

# pboot.kernel / pboot.validator / pboot.view 是独立的发行版，正常安装时和本包落在
# 同一个 site-packages/pboot 目录里，不需要这行。但开发时（源码树里的 pboot 加上
# 安装好的 pboot.kernel）两个 pboot 目录不在一处，普通包只会用自己那一个，
# 所以按 pkgutil 风格把 sys.path 上其它 pboot 目录并进来。
__path__ = __import__("pkgutil").extend_path(__path__, __name__)

from pboot.kernel import status as status
from pboot.web import app as app
from pboot.web import json as json
from pboot.web import logging as logging
from pboot.web._internal.applications import Pboot as Pboot
from pboot.web._internal.version import __version__ as __version__
from pboot.web.background import BackgroundTasks as BackgroundTasks
from pboot.web.blueprints import Blueprint as Blueprint
from pboot.web.config import Config as Config
from pboot.web.ctx import after_this_request as after_this_request
from pboot.web.ctx import copy_current_request_context as copy_current_request_context
from pboot.web.ctx import has_app_context as has_app_context
from pboot.web.ctx import has_request_context as has_request_context
from pboot.web.datastructures import UploadFile as UploadFile
from pboot.web.exceptions import HTTPException as HTTPException
from pboot.web.exceptions import WebSocketException as WebSocketException
from pboot.web.globals import current_app as current_app
from pboot.web.globals import g as g
from pboot.web.globals import request as request
from pboot.web.globals import session as session
from pboot.web.helpers import abort as abort
from pboot.web.helpers import flash as flash
from pboot.web.helpers import get_debug_flag as get_debug_flag
from pboot.web.helpers import get_flashed_messages as get_flashed_messages
from pboot.web.helpers import get_load_dotenv as get_load_dotenv
from pboot.web.helpers import get_root_path as get_root_path
from pboot.web.helpers import get_template_attribute as get_template_attribute
from pboot.web.helpers import make_response as make_response
from pboot.web.helpers import redirect as redirect
from pboot.web.helpers import send_file as send_file
from pboot.web.helpers import send_from_directory as send_from_directory
from pboot.web.helpers import stream_with_context as stream_with_context
from pboot.web.helpers import url_for as url_for
from pboot.web.json import jsonify as jsonify
from pboot.web.param_functions import Body as Body
from pboot.web.param_functions import Cookie as Cookie
from pboot.web.param_functions import Depends as Depends
from pboot.web.param_functions import File as File
from pboot.web.param_functions import Form as Form
from pboot.web.param_functions import Header as Header
from pboot.web.param_functions import Path as Path
from pboot.web.param_functions import Query as Query
from pboot.web.param_functions import Security as Security
from pboot.web.routing import APIRouter as APIRouter
from pboot.web.sessions import SecureCookieSession as SecureCookieSession
from pboot.web.sessions import (
    SecureCookieSessionInterface as SecureCookieSessionInterface,
)
from pboot.web.sessions import SessionInterface as SessionInterface
from pboot.web.signals import appcontext_popped as appcontext_popped
from pboot.web.signals import appcontext_pushed as appcontext_pushed
from pboot.web.signals import appcontext_tearing_down as appcontext_tearing_down
from pboot.web.signals import before_render_template as before_render_template
from pboot.web.signals import got_request_exception as got_request_exception
from pboot.web.signals import message_flashed as message_flashed
from pboot.web.signals import request_finished as request_finished
from pboot.web.signals import request_started as request_started
from pboot.web.signals import request_tearing_down as request_tearing_down
from pboot.web.signals import template_rendered as template_rendered
from pboot.web.sse import EventSourceResponse as EventSourceResponse
from pboot.web.sse import ServerSentEvent as ServerSentEvent
from pboot.web.views import MethodView as MethodView
from pboot.web.views import View as View
from pboot.web.websockets import WebSocket as WebSocket
from pboot.web.websockets import WebSocketDisconnect as WebSocketDisconnect
from pboot.web.wrappers import Request as Request
from pboot.web.wrappers import Response as Response


# cli 与模板相关名字仍然惰性：模板引擎 import 要 40 ms 左右，CLI 只在命令行用得上。
# 具体的惰性策略在 pboot.web 里，这里只做转发并把结果缓存进自己的命名空间。
def __getattr__(name: str) -> object:
    from pboot import web

    value = getattr(web, name)
    sys.modules[__name__].__dict__[name] = value
    return value
