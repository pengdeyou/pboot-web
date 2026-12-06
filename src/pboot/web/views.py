"""Class-based views."""

from __future__ import annotations

import inspect
import typing as t

from .globals import request

F = t.TypeVar("F", bound=t.Callable[..., t.Any])

http_method_funcs = frozenset(
    ["get", "query", "post", "head", "options", "delete", "put", "trace", "patch"]
)


async def _maybe_await(value: t.Any) -> t.Any:
    if inspect.isawaitable(value):
        return await value
    return value


class View:
    """Subclass this class and override :meth:`dispatch_request` to create a
    generic class-based view. Call :meth:`as_view` to create a view function
    that creates an instance of the class with the given arguments and calls
    its ``dispatch_request`` method with any URL variables.

    .. code-block:: python

        class Hello(View):
            def dispatch_request(self, name):
                return f"Hello, {name}!"

        app.add_url_rule("/hello/<name>", view_func=Hello.as_view("hello"))
    """

    #: The methods this view is registered for.
    methods: t.ClassVar[t.Collection[str] | None] = None

    #: Control whether the ``OPTIONS`` method is handled automatically.
    provide_automatic_options: t.ClassVar[bool | None] = None

    #: A list of decorators to apply, in order, to the generated view function.
    decorators: t.ClassVar[list[t.Callable[..., t.Any]]] = []

    #: Create a new instance of this view class for every request by default.
    init_every_request: t.ClassVar[bool] = True

    def dispatch_request(self, **kwargs: t.Any) -> t.Any:
        """The actual view function behavior.

        Subclasses must override this and return a valid response. Any
        variables from the URL rule are passed as keyword arguments.
        """
        raise NotImplementedError

    @classmethod
    def as_view(
        cls, name: str, *class_args: t.Any, **class_kwargs: t.Any
    ) -> t.Callable[..., t.Any]:
        """Convert the class into a view function that can be registered for
        a route.
        """
        if cls.init_every_request:

            async def view(**kwargs: t.Any) -> t.Any:
                self = view.view_class(*class_args, **class_kwargs)  # type: ignore[attr-defined]
                return await _maybe_await(self.dispatch_request(**kwargs))

        else:
            view_self = cls(*class_args, **class_kwargs)

            async def view(**kwargs: t.Any) -> t.Any:
                return await _maybe_await(view_self.dispatch_request(**kwargs))

        if cls.decorators:
            view.__name__ = name
            view.__module__ = cls.__module__
            for decorator in cls.decorators:
                view = decorator(view)

        # Attach the view class to the view function, so that it can be
        # replaced for testing purposes and debugging.
        view.view_class = cls  # type: ignore[attr-defined]
        view.__name__ = name
        view.__doc__ = cls.__doc__
        view.__module__ = cls.__module__
        view.methods = cls.methods  # type: ignore[attr-defined]
        view.provide_automatic_options = cls.provide_automatic_options  # type: ignore[attr-defined]
        return view


class MethodView(View):
    """Dispatches request methods to the corresponding instance methods.

    For example, if you implement a ``get`` method, it will be used to
    handle ``GET`` requests.

    .. code-block:: python

        class CounterAPI(MethodView):
            async def get(self):
                return {"counter": session.get("counter", 0)}

            async def post(self):
                session["counter"] = session.get("counter", 0) + 1
                return {"counter": session["counter"]}

        app.add_url_rule("/counter", view_func=CounterAPI.as_view("counter"))
    """

    def __init_subclass__(cls, **kwargs: t.Any) -> None:
        super().__init_subclass__(**kwargs)

        if "methods" not in cls.__dict__:
            methods = set()

            for base in cls.__bases__:
                if getattr(base, "methods", None):
                    methods.update(base.methods)  # type: ignore[attr-defined]

            for key in http_method_funcs:
                if hasattr(cls, key):
                    methods.add(key.upper())

            if methods:
                cls.methods = methods

    async def dispatch_request(self, **kwargs: t.Any) -> t.Any:
        meth = getattr(self, request.method.lower(), None)

        # If the request method is HEAD and we don't have a handler for it
        # retry with GET.
        if meth is None and request.method == "HEAD":
            meth = getattr(self, "get", None)

        assert meth is not None, f"Unimplemented method {request.method!r}"
        return await _maybe_await(meth(**kwargs))


__all__ = ["MethodView", "View"]
