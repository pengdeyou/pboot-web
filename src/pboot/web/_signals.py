"""A minimal signal dispatcher.

Pboot only needs the three things blinker is used for here: connect a
receiver, disconnect it, and send with a sender. Receivers are held weakly by
default, so a callback that nobody else references does not keep itself alive.
"""

from __future__ import annotations

import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

Receiver = Callable[..., Any]


class _WeakReceiver:
    """Hold a function or a bound method without keeping it alive."""

    __slots__ = ("_ref",)

    def __init__(self, receiver: Receiver) -> None:
        if hasattr(receiver, "__self__") and hasattr(receiver, "__func__"):
            self._ref: weakref.ReferenceType[Any] = weakref.WeakMethod(receiver)  # type: ignore[arg-type]
        else:
            self._ref = weakref.ref(receiver)

    def __call__(self) -> Receiver | None:
        return self._ref()


class _StrongReceiver:
    __slots__ = ("_receiver",)

    def __init__(self, receiver: Receiver) -> None:
        self._receiver = receiver

    def __call__(self) -> Receiver | None:
        return self._receiver


class Signal:
    """A named event that receivers can subscribe to."""

    def __init__(self, name: str, doc: str | None = None) -> None:
        self.name = name
        self.__doc__ = doc
        # (wrapper, sender) — sender None means "any sender".
        self._receivers: list[tuple[_WeakReceiver | _StrongReceiver, Any]] = []

    def __repr__(self) -> str:
        return f"<Signal {self.name!r}>"

    @property
    def receivers(self) -> list[tuple[_WeakReceiver | _StrongReceiver, Any]]:
        """The connected receivers.

        Truthiness is the cheap "is anybody listening" check the request path
        uses to skip dispatch altogether; no copy is made.
        """
        return self._receivers

    def connect(
        self, receiver: Receiver, sender: Any = None, weak: bool = True
    ) -> Receiver:
        """Subscribe ``receiver`` to this signal, optionally for one sender."""
        for wrapper, existing_sender in self._receivers:
            if existing_sender is sender and wrapper() is receiver:
                return receiver
        wrapper = _WeakReceiver(receiver) if weak else _StrongReceiver(receiver)
        self._receivers.append((wrapper, sender))
        return receiver

    def disconnect(self, receiver: Receiver, sender: Any = None) -> None:
        """Undo :meth:`connect`; a no-op when the receiver is not connected."""
        self._receivers = [
            (wrapper, existing_sender)
            for wrapper, existing_sender in self._receivers
            if not (existing_sender is sender and wrapper() is receiver)
        ]

    def receivers_for(self, sender: Any) -> Iterator[Receiver]:
        """Yield the receivers that should run for ``sender``."""
        dead: list[tuple[_WeakReceiver | _StrongReceiver, Any]] = []
        for wrapper, existing_sender in list(self._receivers):
            receiver = wrapper()
            if receiver is None:
                dead.append((wrapper, existing_sender))
                continue
            if existing_sender is None or existing_sender is sender:
                yield receiver
        if dead:
            self._receivers = [item for item in self._receivers if item not in dead]

    def has_receivers_for(self, sender: Any) -> bool:
        return next(self.receivers_for(sender), None) is not None

    def send(self, sender: Any, /, **kwargs: Any) -> list[tuple[Receiver, Any]]:
        """Call every receiver; returns ``[(receiver, return value)]``."""
        return [
            (receiver, receiver(sender, **kwargs))
            for receiver in list(self.receivers_for(sender))
        ]

    @contextmanager
    def connected_to(self, receiver: Receiver, sender: Any = None) -> Iterator[None]:
        self.connect(receiver, sender=sender)
        try:
            yield
        finally:
            self.disconnect(receiver, sender=sender)

    @contextmanager
    def muted(self) -> Iterator[None]:
        saved = self._receivers
        self._receivers = []
        try:
            yield
        finally:
            self._receivers = saved


class Namespace:
    """Create and keep track of the signals of one library."""

    def __init__(self) -> None:
        self._signals: dict[str, Signal] = {}

    def signal(self, name: str, doc: str | None = None) -> Signal:
        signal = self._signals.get(name)
        if signal is None:
            signal = self._signals[name] = Signal(name, doc)
        return signal
