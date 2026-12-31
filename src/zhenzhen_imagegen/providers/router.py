"""Resolve stable identities before any side effect."""

from dataclasses import dataclass

from ..domain.models import SEED, T8, Invalid, Model, Route
from .registry import REGISTRY, Registry


@dataclass(frozen=True, slots=True)
class Router:
    configured: frozenset[str]
    default_provider: str | None = None
    defaults: tuple[Route, ...] = ()
    registry: Registry = REGISTRY

    @property
    def default(self) -> str | None:
        if self.default_provider is not None:
            return self.default_provider
        return next((p for p in (SEED, T8) if p in self.configured), None)

    def resolve(
        self,
        provider: str | None = None,
        model: str | None = None,
        *,
        bound: Route | None = None,
        discover: bool = False,
    ) -> Model:
        """Resolve by stored route, explicit selection, unique id or configured default."""
        if provider == "t8-star":
            provider = T8
        if bound:
            for key, arg, original in (
                ("provider", provider, bound.provider),
                ("model", model, bound.model),
            ):
                if arg is not None and arg != original:
                    raise Invalid(key, (), "IDEMPOTENCY_CONFLICT")
            provider, model = bound.provider, bound.model
        records = self.registry.models
        if provider is None and model is not None:
            owners = tuple(r.provider for r in records if r.model == model)
            if not owners:
                raise Invalid("model", tuple(r.model for r in records))
            if len(owners) == 1:
                provider = owners[0]
            elif self.default not in owners:
                raise Invalid("provider", owners)
        if provider is None:
            provider = self.default
        if provider not in (SEED, T8):
            raise Invalid(
                "provider",
                (SEED, T8),
                "CONFIG_ERROR" if provider is None else "INVALID_ARGUMENT",
            )
        if model is None:
            model = next(
                (r.model for r in self.defaults if r.provider == provider), None
            )
        item = records.get(Route(provider, model)) if model else None
        if not item:
            raise Invalid(
                "model", tuple(r.model for r in records if r.provider == provider)
            )
        if not discover and not bound and provider not in self.configured:
            raise Invalid("provider", (provider,), "CONFIG_ERROR")
        return item
