"""Offline resolution and port composition."""

import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from zhenzhen_imagegen.domain.models import SEED, T8, Invalid, Route
from zhenzhen_imagegen.providers.contracts import (
    GenerationProvider,
    PricingProvider,
    QueryableProvider,
    SubmissionReceipt,
    UploadProvider,
)
from zhenzhen_imagegen.providers.registry import REGISTRY, Registry
from zhenzhen_imagegen.providers.router import Router

S = Route(SEED, "zhenzhen-image-nb-2")
T = Route(T8, "gpt-image-2.6-flare")
BOTH = frozenset((SEED, T8))


def test_directory_without_yaml(monkeypatch):
    spec = json.loads(
        (Path(__file__).parents[1] / "fixtures/contracts/baseline.json").read_text(
            "utf8"
        )
    )
    ids = {
        model
        for series in spec[SEED].values()
        for branch in series["branches"].values()
        for model in branch
    }

    def forbid(*args, **kwargs):
        raise AssertionError("unexpected file read")

    monkeypatch.setattr(Path, "read_text", forbid)
    from zhenzhen_imagegen.providers.registry import catalogue

    models = tuple(catalogue())
    assert len(models) == 23
    assert {m.route.model for m in models if m.route.provider == SEED} == ids
    assert {m.route.model for m in models if m.route.provider == T8} == set(
        spec[T8]["models"]
    )
    for model in models:
        assert model.pricing_capabilities == (model.route.provider == SEED)
        assert model.supported_operations and model.execution_modes and model.encoder


def test_routing():
    r = Router(BOTH, None, (S, T))
    assert r.resolve().route == S
    assert r.resolve(T8).route == r.resolve(model=T.model).route == T
    assert r.resolve("t8-star").route == T
    assert r.resolve(bound=T).route == T
    assert Router(frozenset([T8])).default == T8
    assert Router(frozenset()).default is None
    for router, p, m in [
        (r, T8, S.model),
        (r, None, "absent"),
        (Router(BOTH), None, None),
        (Router(frozenset([SEED])), None, T.model),
        (Router(frozenset([T8]), SEED, (S, T)), None, None),
    ]:
        with pytest.raises(Invalid):
            router.resolve(p, m)
    with pytest.raises(Invalid, match="IDEMPOTENCY_CONFLICT"):
        r.resolve(SEED, bound=T)
    assert Router(frozenset()).resolve(bound=T).route == T


def test_ambiguous_and_extension():
    before = REGISTRY.models[S]
    other = replace(before, route=Route(T8, S.model))
    extra = replace(before, route=Route(SEED, "offline-sibling"))
    reg = Registry([*REGISTRY.models.values(), other, extra])
    assert Router(BOTH, T8, registry=reg).resolve(model=S.model) == other
    assert Router(BOTH, registry=reg).resolve(model=S.model) == before
    assert Router(BOTH, registry=reg).resolve(model=extra.route.model) == extra
    with pytest.raises(Invalid, match="provider"):
        Router(frozenset(), registry=reg).resolve(model=S.model)
    with pytest.raises(ValueError):
        Registry([before, before])
    assert len(REGISTRY.models) == 23
    with pytest.raises(FrozenInstanceError):
        before.route.model = "changed"


def test_only_submit():
    class Minimal:
        async def submit(self, request, context):
            return SubmissionReceipt("unknown", T8, error="SUBMISSION_UNKNOWN")

    item = Minimal()
    assert isinstance(item, GenerationProvider)
    assert not isinstance(item, (QueryableProvider, PricingProvider, UploadProvider))
