"""Effect classification and evidence for a single atomic authorization decision."""

from dataclasses import dataclass
from enum import StrEnum

from .models import Invalid, Money, Route


class EffectLevel(StrEnum):
    READ_ONLY = "read_only"
    REPEATABLE = "repeatable"
    DURABLE = "durable"
    SENSITIVE = "sensitive"


@dataclass(frozen=True, slots=True)
class Policy:
    level: EffectLevel
    authorization: str
    identity: str
    retry: str


POLICY: dict[str, Policy] = {}


def _register(
    actions: str, level: EffectLevel, auth: str, key: str, retry: str
) -> None:
    for name in actions.split():
        if name in POLICY:
            raise ValueError(name)
        POLICY[name] = Policy(level, auth, key, retry)


_register(
    "list_providers get_capabilities get_model_info get_task list_tasks wait_image_tasks get_prompt_template list_prompt_templates get_retention_policy get_runtime_status",
    EffectLevel.READ_ONLY,
    "local",
    "lookup",
    "read",
)
_register(
    "get_image preview_cleanup inspect_closed_artifact render_prompt_template validate download",
    EffectLevel.REPEATABLE,
    "scope",
    "snapshot",
    "same_source",
)
_register(
    "estimate_image_cost estimate_batch_cost",
    EffectLevel.REPEATABLE,
    "no_upload",
    "billing_digest",
    "quote_only",
)
_register(
    "upload", EffectLevel.DURABLE, "asset_transfer", "asset_scope", "authorized_refresh"
)
_register("admit", EffectLevel.DURABLE, "intent", "idempotency_key", "reuse")
_register(
    "publish export_image export_images export_artifacts",
    EffectLevel.DURABLE,
    "verified_target",
    "digest_target",
    "verify_before_write",
)
_register(
    "save_prompt_template disable_retention",
    EffectLevel.DURABLE,
    "intent",
    "version",
    "check_version",
)
_register(
    "recover_task",
    EffectLevel.DURABLE,
    "verify_recovery",
    "task_version",
    "never_resubmit",
)
_register(
    "generate_image generate_batch submit enhance",
    EffectLevel.SENSITIVE,
    "billing_scope",
    "intent_digest",
    "proven_not_sent",
)
_register(
    "accept_gif_size accept_static_size export_closed_artifact close_task release_unresolved_slot authorize_cleanup execute_cleanup set_retention_policy",
    EffectLevel.SENSITIVE,
    "confirm_exact",
    "plan_id",
    "never_replay",
)


@dataclass(frozen=True, slots=True)
class Scope:
    subject: str
    action: str
    route: Route
    version: int
    request_digest: str
    assets: tuple[str, ...]
    count: int
    maximum: Money | None
    credential_identity: str


@dataclass(frozen=True, slots=True)
class Approval:
    plan_id: str
    scope: Scope
    expires_at: int
    consumed_at: int | None = None

    def verify(self, current: Scope, now: int, *, sent: bool | None) -> None:
        """Check facts only. The repository must atomically recheck and consume."""
        if (
            not self.scope.credential_identity
            or current.credential_identity != self.scope.credential_identity
        ):
            raise Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH")
        if sent is not False and current.action in (
            "submit",
            "generate_image",
            "generate_batch",
            "enhance",
        ):
            raise Invalid(
                "task_id",
                (),
                "SUBMISSION_UNKNOWN" if sent is None else "STATE_CONFLICT",
            )
        if (
            self.consumed_at is not None
            or self.expires_at <= now
            or self.scope != current
        ):
            raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")


def safe_retry(
    action: str, attempt: int, *, proven_not_sent: bool, unchanged: bool
) -> bool:
    return (
        POLICY[action].retry == "proven_not_sent"
        and 1 <= attempt < 3
        and proven_not_sent
        and unchanged
    )


PHASES = frozenset(
    [
        "configuration",
        "authentication",
        "validation",
        "admission",
        "queue",
        "authorization",
        "reference_preparation",
        "reference_upload",
        "cost_estimation",
        "generation_submission",
        "remote_polling",
        "response_parsing",
        "artifact_download",
        "artifact_validation",
        "artifact_publication",
        "artifact_registration",
        "preview",
        "export",
        "recovery",
        "cleanup",
        "persistence",
        "runtime",
    ]
)
