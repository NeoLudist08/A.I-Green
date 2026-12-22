"""Places where a security or business add-on can plug in. With nothing installed, every hook does nothing."""
from dataclasses import dataclass, field

from .models import GreenError


@dataclass
class Context:
    project: str | None = None
    item_id: str | None = None
    extra: dict = field(default_factory=dict)


class Plugin:
    def before_request(self, ctx: Context, message: str) -> None:
        """Raise Blocked to stop a message."""

    def on_connector_call(self, ctx: Context, connector: str, action: str) -> None:
        """Raise Blocked to refuse a connector."""

    def on_model_call(self, ctx: Context, model: str, payload: str) -> str:
        """Return the text to send, with anything private taken out."""
        return payload

    def on_anomaly(self, ctx: Context, signal: str) -> None: ...

    def on_build_complete(self, component: str) -> None: ...


class Blocked(GreenError):
    pass


class Plugins(list):
    def call(self, hook: str, *args) -> None:
        for p in self:
            getattr(p, hook)(*args)

    def clean_payload(self, ctx: Context, model: str, payload: str) -> str:
        for p in self:
            payload = p.on_model_call(ctx, model, payload)
        return payload
