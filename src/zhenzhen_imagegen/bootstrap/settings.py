"""Resolve credentials locally. No Host tokens, implicit dotenv expansion or endpoint overrides."""

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv.parser import parse_stream

from ..domain.models import SEED, T8, Route

KEYS = {SEED: "ZHENZHEN_IMAGE_API_KEY", T8: "ZHENZHEN_GPTIMAGEGEN_API_KEY"}
MODELS = {SEED: "ZHENZHEN_SEEDANCE_DEFAULT_MODEL", T8: "ZHENZHEN_T8STAR_DEFAULT_MODEL"}
DEFAULT = "ZHENZHEN_DEFAULT_PROVIDER"
FIELDS = {DEFAULT, *KEYS.values(), *MODELS.values()}


def user_value(name):
    if os.name != "nt":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


@dataclass(frozen=True)
class Credential:
    provider: str
    token: str = field(repr=False)

    @property
    def identity(self):
        return hashlib.sha256((self.provider + "\0" + self.token).encode()).hexdigest()


@dataclass(frozen=True)
class Settings:
    accounts: dict[str, Credential] = field(repr=False)
    default: str | None
    defaults: tuple[Route, ...]
    errors: tuple[str, ...]

    @property
    def ipc_identity(self):
        return hashlib.sha256(
            json.dumps(
                [
                    sorted((p, c.identity) for p, c in self.accounts.items()),
                    self.default,
                    [(r.provider, r.model) for r in self.defaults],
                    self.errors,
                ]
            ).encode()
        ).hexdigest()


def settings(path: Path, registered, env=None, user=user_value):
    env = os.environ if env is None else env
    values = {}
    errors = set()
    try:
        with path.open(encoding="utf-8-sig") as stream:
            for pair in parse_stream(stream):
                if pair.error:
                    errors.update(FIELDS)
                if pair.key in FIELDS:
                    if pair.key in values:
                        errors.add(pair.key)
                    values[pair.key] = pair.value
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError):
        errors.update(FIELDS)
    for key in FIELDS - errors:
        if key not in values:
            try:
                value = env[key] if key in env else user(key)
            except OSError:
                errors.add(key)
                continue
            if value is None:
                continue
            values[key] = value
        v = values[key]
        if (
            not isinstance(v, str)
            or not v
            or not v.isascii()
            or not v.isprintable()
            or " " in v
            or "$" in v
        ):
            errors.add(key)
    default = values.get(DEFAULT)
    if DEFAULT in values and default not in KEYS:
        errors.add(DEFAULT)
    accounts = {}
    defaults = []
    for provider, k in KEYS.items():
        mk = MODELS[provider]
        if mk in values and mk not in errors:
            route = Route(provider, values[mk])
            if route in registered:
                defaults.append(route)
            else:
                errors.add(mk)
        if k in values and k not in errors and mk not in errors:
            accounts[provider] = Credential(provider, values[k])
    return Settings(
        accounts,
        "" if DEFAULT in errors else default,
        tuple(defaults),
        tuple(sorted(errors)),
    )
