"""P1 persistence boundary, independent of SQL layout or Host session objects."""

import json
from dataclasses import dataclass
from decimal import Decimal

from ..domain.models import SEED, T8, Invalid, Money, Route
from ..domain.policy import POLICY, Approval, Scope


@dataclass(frozen=True, slots=True)
class AuthorizationRecord:
    plan_id: str
    scope: Scope
    expires_at: int
    approved_at: int | None = None
    consumed_at: int | None = None

    def grant(self) -> Approval:
        if self.approved_at is None or self.approved_at >= self.expires_at:
            raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
        return Approval(self.plan_id, self.scope, self.expires_at, self.consumed_at)

    def encode(self) -> dict:
        """Return persistence values only. Protected identities must stay private."""
        s = self.scope
        return {
            "schema_version": 1,
            "plan_id": self.plan_id,
            "subject": s.subject,
            "action": s.action,
            "provider": s.route.provider,
            "model": s.route.model,
            "task_version": s.version,
            "request_digest": s.request_digest,
            "assets_json": json.dumps(s.assets, separators=(",", ":")),
            "generation_count": s.count,
            "max_amount": format(s.maximum.amount, "f") if s.maximum else None,
            "currency": s.maximum.currency if s.maximum else None,
            "credential_identity": s.credential_identity,
            "expires_at": self.expires_at,
            "approved_at": self.approved_at,
            "consumed_at": self.consumed_at,
        }

    @classmethod
    def decode(cls, row: dict) -> "AuthorizationRecord":
        """Refuse partial, inconsistent or unsupported authorization facts."""
        try:
            if type(row["schema_version"]) is not int or row["schema_version"] != 1:
                raise ValueError
            for key in (
                "subject",
                "plan_id",
                "action",
                "provider",
                "model",
                "request_digest",
                "assets_json",
                "credential_identity",
            ):
                if not isinstance(row[key], str) or not row[key].strip():
                    raise ValueError
            if row["provider"] not in (T8, SEED) or row["action"] not in POLICY:
                raise ValueError
            for key in ("generation_count", "task_version", "expires_at"):
                if type(row[key]) is not int or row[key] < (
                    0 if key == "task_version" else 1
                ):
                    raise ValueError
            assets = json.loads(row["assets_json"])
            if not isinstance(assets, list) or not all(
                isinstance(v, str) and v for v in assets
            ):
                raise ValueError
            amount, currency = row["max_amount"], row["currency"]
            if (amount is None) != (currency is None):
                raise ValueError
            if amount is not None and not (
                isinstance(amount, str) and isinstance(currency, str)
            ):
                raise ValueError
            maximum = Money(Decimal(amount), currency) if amount is not None else None
            approved, consumed, expires = (
                row[k] for k in ("approved_at", "consumed_at", "expires_at")
            )
            if approved is not None and (
                type(approved) is not int or not 0 <= approved < expires
            ):
                raise ValueError
            if consumed is not None and (
                approved is None
                or type(consumed) is not int
                or not approved <= consumed < expires
            ):
                raise ValueError
            scope = Scope(
                row["subject"],
                row["action"],
                Route(row["provider"], row["model"]),
                row["task_version"],
                row["request_digest"],
                tuple(assets),
                row["generation_count"],
                maximum,
                row["credential_identity"],
            )
            return cls(row["plan_id"], scope, expires, approved, consumed)
        except (KeyError, ValueError, TypeError, ArithmeticError):
            raise Invalid("authorization", (), "STATE_CONFLICT") from None
