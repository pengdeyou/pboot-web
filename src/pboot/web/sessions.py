"""Secure cookie sessions."""

from __future__ import annotations

import collections.abc as c
import hashlib
import typing as t
from collections.abc import MutableMapping
from datetime import UTC, datetime

from pboot.kernel._signer import BadSignature as BadSignature
from pboot.kernel._signer import URLSafeTimedSerializer as URLSafeTimedSerializer
from pboot.kernel.responses import Response
from pboot.web._internal.structures import CallbackDict

from .json.tag import TaggedJSONSerializer

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Pboot
    from .wrappers import Request


class SessionMixin(MutableMapping[str, t.Any]):
    """Expands a basic dictionary with session attributes."""

    @property
    def permanent(self) -> bool:
        """This reflects the ``'_permanent'`` key in the dict."""
        return bool(self.get("_permanent", False))

    @permanent.setter
    def permanent(self, value: bool) -> None:
        self["_permanent"] = bool(value)

    #: Some implementations can detect whether a session is newly created,
    #: but that is not guaranteed.
    new = False

    #: Some implementations can detect changes to the session and set this
    #: when that happens.
    modified = True

    accessed = False
    """Indicates if the session was accessed, even if it was not modified.

    A ``Vary: Cookie`` header will be added if this is ``True``.
    """


class SecureCookieSession(CallbackDict, SessionMixin):
    """Base class for sessions based on signed cookies.

    This session backend will set the :attr:`modified` and :attr:`accessed`
    attributes.
    """

    modified = False

    def __init__(self, initial: c.Mapping[str, t.Any] | None = None) -> None:
        def on_update(self: SecureCookieSession) -> None:
            self.modified = True

        super().__init__(initial, on_update)


class NullSession(SecureCookieSession):
    """Class used to generate nicer error messages if sessions are not
    available.

    Will still allow read-only access to the empty session but fail on
    setting.
    """

    def _fail(self, *args: t.Any, **kwargs: t.Any) -> t.NoReturn:
        raise RuntimeError(
            "The session is unavailable because no secret key was set."
            " Set the secret_key on the application to something unique"
            " and secret."
        )

    __setitem__ = __delitem__ = clear = pop = popitem = update = setdefault = _fail
    del _fail


class SessionInterface:
    """The interface to replace the default session interface, which uses a
    signed cookie.

    The only methods you have to implement are :meth:`open_session` and
    :meth:`save_session`, the others have useful defaults.
    """

    #: Used to make a null session.
    null_session_class = NullSession

    #: The application config key to use for the session cookie name.
    cookie_name = "SESSION_COOKIE_NAME"

    def __init__(self) -> None:
        pass

    def make_null_session(self, app: Pboot) -> NullSession:
        """Create a null session object."""
        return self.null_session_class()

    def is_null_session(self, obj: object) -> bool:
        """Check if the object is a null session."""
        return isinstance(obj, self.null_session_class)

    def get_cookie_name(self, app: Pboot) -> str:
        """The name of the session cookie."""
        return app.config[self.cookie_name]  # type: ignore[no-any-return]

    def get_cookie_domain(self, app: Pboot) -> str | None:
        """The domain of the session cookie."""
        return app.config["SESSION_COOKIE_DOMAIN"]  # type: ignore[no-any-return]

    def get_cookie_path(self, app: Pboot) -> str:
        """The path of the session cookie."""
        return app.config["SESSION_COOKIE_PATH"]  # type: ignore[no-any-return]

    def get_cookie_httponly(self, app: Pboot) -> bool:
        """Whether the session cookie is ``HttpOnly``."""
        return app.config["SESSION_COOKIE_HTTPONLY"]  # type: ignore[no-any-return]

    def get_cookie_secure(self, app: Pboot) -> bool:
        """Whether the session cookie is ``Secure``."""
        return app.config["SESSION_COOKIE_SECURE"]  # type: ignore[no-any-return]

    def get_cookie_samesite(self, app: Pboot) -> str | None:
        """The ``SameSite`` attribute of the session cookie."""
        return app.config["SESSION_COOKIE_SAMESITE"]  # type: ignore[no-any-return]

    def get_cookie_partitioned(self, app: Pboot) -> bool:
        """Whether the session cookie is ``Partitioned``."""
        return app.config["SESSION_COOKIE_PARTITIONED"]  # type: ignore[no-any-return]

    def get_expiration_time(self, app: Pboot, session: SessionMixin) -> datetime | None:
        """The expiration time of the session cookie.

        Returns ``None`` for a session cookie.
        """
        if session.permanent:
            return datetime.now(UTC) + app.permanent_session_lifetime

        return None

    def should_set_cookie(self, app: Pboot, session: SessionMixin) -> bool:
        """Whether the session cookie should be written to the response."""
        return session.modified or (
            session.accessed and app.config["SESSION_REFRESH_EACH_REQUEST"]
        )

    def open_session(self, app: Pboot, request: Request) -> SessionMixin | None:
        """Open the session from the request. Return ``None`` to use a null
        session.
        """
        raise NotImplementedError

    def save_session(self, app: Pboot, session: SessionMixin) -> str | None:
        """Save the session and return a ``Set-Cookie`` header value.

        This is called at the end of each request, after generating a
        response, before removing the request context.
        """
        raise NotImplementedError


session_json_serializer = TaggedJSONSerializer()


def _lazy_sha1(string: bytes = b"") -> t.Any:
    """Don't access ``hashlib.sha1`` until runtime."""
    return hashlib.sha1(string)


class SecureCookieSessionInterface(SessionInterface):
    """The default session interface that stores sessions in signed cookies
    through :mod:`pboot.kernel._signer`.
    """

    #: the salt that should be applied on top of the secret key for the
    #: signing of cookie based sessions.
    salt = "cookie-session"

    #: the hash function to use for the signature.
    digest_method = staticmethod(_lazy_sha1)

    #: the name of the supported key derivation method.
    key_derivation = "hmac"

    #: A python serializer for the payload.
    serializer = session_json_serializer

    session_class = SecureCookieSession

    def get_signing_serializer(self, app: Pboot) -> URLSafeTimedSerializer | None:
        if not app.secret_key:
            return None

        keys: list[str | bytes] = []

        if fallbacks := app.config.get("SECRET_KEY_FALLBACKS"):
            keys.extend(fallbacks)

        from pboot.kernel._signer import URLSafeTimedSerializer

        keys.append(app.secret_key)  # the current key must come last
        return URLSafeTimedSerializer(
            keys,  # type: ignore[arg-type]
            salt=self.salt,
            serializer=self.serializer,
            signer_kwargs={
                "key_derivation": self.key_derivation,
                "digest_method": self.digest_method,
            },
        )

    def open_session(self, app: Pboot, request: Request) -> SecureCookieSession | None:
        s = self.get_signing_serializer(app)
        if s is None:
            return None
        val = request.cookies.get(self.get_cookie_name(app))
        if not val:
            return self.session_class()
        max_age = int(app.permanent_session_lifetime.total_seconds())

        try:
            data = s.loads(val, max_age=max_age)
            return self.session_class(data)
        except BadSignature:
            return self.session_class()

    def save_session(self, app: Pboot, session: SessionMixin) -> str | None:
        """Save the session, returning a ``Set-Cookie`` header value."""
        name = self.get_cookie_name(app)
        domain = self.get_cookie_domain(app)
        path = self.get_cookie_path(app)
        secure = self.get_cookie_secure(app)
        partitioned = self.get_cookie_partitioned(app)
        samesite = t.cast(
            't.Literal["lax", "strict", "none"] | None', self.get_cookie_samesite(app)
        )
        httponly = self.get_cookie_httponly(app)

        # If the session is modified to be empty, remove the cookie.
        if not session:
            if not session.modified:
                return None

            response = Response()
            response.delete_cookie(
                name,
                domain=domain,
                path=path,
                secure=secure,
                partitioned=partitioned,
                samesite=samesite,
                httponly=httponly,
            )
            return response.headers.get("set-cookie")

        if not self.should_set_cookie(app, session):
            return None

        expires = self.get_expiration_time(app, session)
        serializer = self.get_signing_serializer(app)
        if serializer is None:
            return None
        val = serializer.dumps(dict(session))

        response = Response()
        response.set_cookie(
            name,
            val,
            expires=expires,
            httponly=httponly,
            domain=domain,
            path=path,
            secure=secure,
            partitioned=partitioned,
            samesite=samesite,
        )
        return response.headers.get("set-cookie")


__all__ = [
    "NullSession",
    "SecureCookieSession",
    "SecureCookieSessionInterface",
    "SessionInterface",
    "SessionMixin",
    "session_json_serializer",
]
