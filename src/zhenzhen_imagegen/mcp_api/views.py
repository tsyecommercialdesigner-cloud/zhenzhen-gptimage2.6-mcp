"""Explicit MCP projections. No generic dump of task, provider or event objects."""

from collections.abc import Iterable

from ..domain.models import Invalid, TaskStatus, WarningDetail
from ..domain.policy import PHASES
from .schemas.tools import action


def select(row: dict, keys: str) -> dict:
    return {
        key: row[key]
        for key in keys.split()
        if key in row and type(row[key]) in (str, bool, int, float, type(None))
    }


def result(
    data=None, *, warnings: Iterable[WarningDetail] = (), error: dict | None = None
) -> dict:
    details = [
        {"code": w.code, "field": w.field, "requested": w.requested, "actual": w.actual}
        for w in warnings
    ]
    for detail in details:
        if (
            detail["code"] == "SIZE_MISMATCH"
            and detail["requested"]
            and detail["actual"]
        ):
            detail["delta"] = [
                a - r
                for a, r in zip(detail["actual"], detail["requested"], strict=True)
            ]
    return {
        "ok": error is None,
        "data": data,
        "error": error,
        "warnings": [w["code"] for w in details],
        "warning_details": details,
    }


from ..domain.resources import ALIASES, Limit

RESOURCES = {
    "RESOURCE_LIMIT_EXCEEDED": "减少件数或缩短提示词。",
    "INSUFFICIENT_DISK_SPACE": "释放磁盘空间后重试。",
    "REFERENCE_TOO_LARGE": "减小单个参考文件。",
    "REFERENCE_TOTAL_TOO_LARGE": "减少参考图和编辑层的总字节数。",
    "ARTIFACT_TOO_LARGE": "检查原件字节限制。",
    "PIXEL_LIMIT_EXCEEDED": "检查图像长边和像素上限。",
}
RECOVERY = {
    **{c: "检查资源限制后仅恢复原任务取件，勿重绘。" for c in RESOURCES},
    **{
        c: "核对原件并仅恢复取件，勿重绘。"
        for c in (
            "TRANSPARENCY_MISSING",
            "LAYER_CANVAS_MISMATCH",
            "EMPTY_LAYER",
            "IMAGE_TRUNCATED",
            "SVG_UNSUPPORTED",
        )
    },
    "DOWNLOAD_TIMEOUT": "仅重试原件下载。",
    "RESULT_URL_MISSING": "请核实原任务的返回记录，不重新生成。",
    "RESULT_URL_EXPIRED": "请按原身份核实链接是否可刷新，不重新生成。",
    "DOWNLOAD_PROXY_INTERRUPTED": "经代理下载中断。检查代理能否连接已校验的公网 IP。仅在允许直连时为实际素材域名配置 NO_PROXY，重启后台后用原 task_id 调用 recover_task，仅恢复下载，不重新生成。",
    "ARTIFACT_DOWNLOAD_FAILED": "请检查网络并仅重试原件下载。",
    "ARTIFACT_INCOMPLETE": "请核实已下载内容后补取缺件。",
    "IMAGE_DECODE_FAILED": "请核对文件完整性后按原证据重取。",
    "ARTIFACT_FORMAT_UNSUPPORTED": "请核对原件格式，保留现有证据。",
    "ARTIFACT_COUNT_MISMATCH": "请对照任务清单核实缺件。",
    "ARTIFACT_DIGEST_CONFLICT": "请核对摘要，禁止覆盖现有文件。",
    "ANIMATION_MISSING": "请检查原件动画帧。",
    "VECTOR_MISSING": "请核对 SVG 矢量原件。",
    "LAYER_INCOMPLETE": "请核对图层数量和顺序。",
    "SVG_UNSAFE": "请隔离原件，不直接渲染。",
    "STORAGE_INSUFFICIENT": "释放空间后恢复原任务。",
    "ARTIFACT_PERSIST_FAILED": "请核对本地文件，已发布的原件仅补登记。",
}

REMEDIES = {
    **RESOURCES,
    "ESTIMATE_UNSUPPORTED": "当前服务不支持估价，无法核验预算。",
    "ESTIMATE_UNAVAILABLE": "报价不可用，未提交生成。请稍后仅重查估价，勿自动移除预算。",
    "REMOTE_GENERATION_TIMEOUT": "供应商明确报告生成超时。请核对原任务结算，不自动重新提交。",
    "CHAT_MODEL_UNSUPPORTED": "供应商拒绝该模型的 Chat 通道。请核对模型和通道，未经授权不要切换或重发。",
    "ESTIMATE_FAILED": "估价失败，请核实服务状态。",
    "ESTIMATE_RATE_LIMITED": "估价限流，请稍后仅重试估价。",
    "BUDGET_CURRENCY_MISMATCH": "预算与报价币种不一致，请核对原预算。",
    "BUDGET_GUARANTEE_UNSUPPORTED": "预估预算无法保证最终实扣上限。",
    "COST_CONFIRMATION_REQUIRED": "请确认本次费用范围。",
    "ENHANCEMENT_FAILED": "提示词增强失败，请核对增强费用。",
    "INSUFFICIENT_BALANCE": "供应商明确报告余额不足，请检查账户。",
    "SUBMISSION_UNKNOWN": "请按原任务查询对账，禁止重发或更换幂等键。",
    "CREDENTIAL_IDENTITY_MISMATCH": "请恢复原凭据，禁止改投或重发。",
    "CONFIG_ERROR": "请检查所选服务的本地配置，不要将密钥传给工具。",
    "IDEMPOTENCY_CONFLICT": "请按原幂等键查询任务并核对原输入。",
    "AUTHORIZATION_REQUIRED": "请核实当前授权范围并完成用户确认。",
    "BUDGET_EXCEEDED": "请核对估价和预算币种，未经同意不得提高或删除预算。",
    "ARTIFACT_UNAVAILABLE": "请核实原件或按原任务恢复取件，不要重新生成。",
}


def failure(
    exc: Invalid,
    phase: str = "validation",
    *,
    cause: str | None = None,
    task_id: str | None = None,
    retryable: bool = False,
) -> dict:
    if phase not in PHASES:
        raise ValueError("unknown phase")
    unknown = exc.code == "SUBMISSION_UNKNOWN"
    recovery = phase.startswith("artifact_")
    hint = REMEDIES.get(exc.code, "请检查 " + exc.field + "，按型号详情修正参数。")
    if exc.allowed:
        hint += " 允许值为 " + "、".join(exc.allowed)
    error = {
        "code": exc.code,
        "field": exc.field,
        "message": hint,
        "allowed": list(exc.allowed),
        "received": "[已隐藏]",
        "next_action": hint,
        "phase": "materialization" if recovery else phase,
        "details": {"phase": phase},
        "generation_submitted": None if unknown else recovery,
        "billing_status": "unknown" if unknown or recovery else "not_submitted",
        "resubmit_allowed": False,
        "retryable": retryable
        and not unknown
        and exc.code not in ("CREDENTIAL_IDENTITY_MISMATCH", "AUTHORIZATION_REQUIRED"),
    }
    if isinstance(exc, Limit):
        error["details"].update(exc.details)
    if cause and recovery:
        cause = ALIASES.get(cause, cause)
        error["cause"] = cause if cause in RECOVERY else "ARTIFACT_UNAVAILABLE"
        error["next_action"] = RECOVERY.get(cause, hint)
        if cause not in ("DOWNLOAD_TIMEOUT", "ARTIFACT_DOWNLOAD_FAILED"):
            error["retryable"] = False
    if exc.code == "CREDENTIAL_IDENTITY_MISMATCH":
        error["details"]["action"] = "restore_original_credential"
    if task_id:
        error["suggested_action"] = action("get_task", task_id=task_id)
    elif exc.code == "INVALID_ARGUMENT":
        error["suggested_action"] = action("get_capabilities")
    return result(error=error)


def task_view(
    row: dict, *, include_events: bool = False, event_limit: int = 20
) -> dict:
    if type(event_limit) is not int or not 1 <= event_limit <= 100:
        raise Invalid("event_limit")
    data = select(
        row,
        "task_id batch_id idempotency_key status provider resolved_model channel width height created_at deadline_at attempt_count error_category",
    )
    status = TaskStatus(data["status"])
    tid = data["task_id"]
    data["images"] = [
        select(
            i,
            "task_id image_index local_path sha256 mime_type bytes width height cleaned available cleanup_uncertain z_index is_background",
        )
        for i in row.get("images", ())
    ]
    data["accepted"] = True
    if row.get("artifact_type") == "image_group":
        data["artifact_type"] = "image_group"
    if row.get("artifact_type") == "layer_group":
        data["artifact_type"] = "layer_group"
        data["layer_count"] = (
            row.get("layer_count") if type(row.get("layer_count")) is int else None
        )
    data.update(select(row, "recovery_mode close_requires_confirmation"))
    if row.get("size_mismatch"):
        data["size_mismatch"] = select(
            row["size_mismatch"],
            "requested_width requested_height actual_width actual_height",
        )
    if row.get("delivery"):
        data["delivery"] = select(
            row["delivery"],
            "expected_count reported_count available_count missing_count complete",
        )
        for key in ("available_indices", "missing_indices"):
            indices = row["delivery"].get(key)
            if indices is None or (
                isinstance(indices, list)
                and all(type(i) == int and 0 <= i < 6 for i in indices)
            ):
                data["delivery"][key] = indices
    if row.get("phase") == "materialization":
        data.update(
            phase="materialization",
            generation_submitted=True,
            retryable=False,
            cause=row["cause"]
            if row.get("cause") in RECOVERY or row.get("cause") == "SIZE_MISMATCH"
            else "ARTIFACT_UNAVAILABLE",
        )
    diagnostic = row.get("download_diagnostic")
    if (
        status == TaskStatus.RECOVERY_PENDING
        and isinstance(diagnostic, dict)
        and diagnostic.get("phase")
        in (
            "dns_resolution",
            "proxy_connect",
            "tls_handshake",
            "response_headers",
            "response_body",
        )
        and diagnostic.get("address_family") in (None, "IPv4", "IPv6")
        and type(diagnostic.get("proxy_used")) is bool
        and type(diagnostic.get("download_attempts")) is int
        and 1 <= diagnostic["download_attempts"] <= 3
    ):
        data["download_diagnostic"] = select(
            diagnostic, "phase address_family proxy_used download_attempts"
        )
    if (
        data.get("cause") == "DOWNLOAD_PROXY_INTERRUPTED"
        and status == TaskStatus.RECOVERY_PENDING
    ):
        data["guidance"] = RECOVERY[data["cause"]]
    if status == TaskStatus.FAILED and data.get("error_category") in (
        "ESTIMATE_UNAVAILABLE",
        "REMOTE_GENERATION_TIMEOUT",
        "CHAT_MODEL_UNSUPPORTED",
    ):
        data["guidance"] = REMEDIES[data["error_category"]]
    data["delivered"] = status == TaskStatus.SUCCEEDED
    data["available"] = any(i.get("available") for i in data["images"])
    data["cost"] = select(
        row.get("cost") or {},
        "estimated_amount actual_amount currency estimate_status settlement_status enhancement_enabled enhancement_amount estimated_at settled_at",
    )
    if (row.get("cost") or {}).get("max_cost"):
        data["cost"]["max_cost"] = select(row["cost"]["max_cost"], "amount currency")
    data["resubmit_allowed"] = False
    auth = row.get("authorization")
    actions = []
    if status == TaskStatus.UNKNOWN:
        actions = ["get_task"]
    elif auth and auth.get("required") and status == TaskStatus.QUEUED:
        data["authorization"] = select(
            auth, "required action provider reference_count generation_count expires_at"
        )
        if auth.get("max_cost"):
            data["authorization"]["max_cost"] = select(
                auth["max_cost"], "amount currency"
            )
        actions = ["recover_task"]
    elif status == TaskStatus.RECOVERY_PENDING:
        actions = ["recover_task"]
    elif data["available"]:
        actions = ["get_image"]
    elif status in (
        TaskStatus.QUEUED,
        TaskStatus.UPLOADING,
        TaskStatus.SUBMITTING,
        TaskStatus.RUNNING,
        TaskStatus.MATERIALIZING,
        TaskStatus.RETRY_WAIT,
    ):
        actions = ["get_task"]
    if data["available"] and status in (
        TaskStatus.SUCCEEDED,
        TaskStatus.RECOVERY_PENDING,
    ):
        actions.extend(
            a
            for a in ("get_image", "export_image", "export_images", "export_artifacts")
            if a in row.get("artifact_actions", ()) and a not in actions
        )
    candidate = row.get("size_candidate")
    if candidate and status == TaskStatus.RECOVERY_PENDING:
        actions = ["accept_gif_size"]
        data["size_candidate"] = select(candidate, "sha256 width height")
    if row.get("candidate_digest") and status == TaskStatus.RECOVERY_PENDING:
        actions = ["accept_static_size"]
        data["candidate_digest"] = row["candidate_digest"]
    granted = row.get("allowed_actions")
    if granted is not None:
        actions = [a for a in actions if a in granted]
    data["allowed_actions"] = actions
    if actions:
        kwargs = (
            {
                "image_index": next(
                    i["image_index"] for i in data["images"] if i.get("available")
                )
            }
            if actions[0] == "get_image"
            else {}
        )
        if actions[0] == "accept_gif_size":
            kwargs = data["size_candidate"]
        if actions[0] == "accept_static_size":
            kwargs = {"candidate_digest": data["candidate_digest"]}
        data["next_action"] = action(actions[0], task_id=tid, **kwargs)
    if include_events:
        events = sorted(
            row.get("events") or (),
            key=lambda e: (e["timestamp"], e["event_id"]),
            reverse=True,
        )
        data["events_missing"] = "events" not in row
        data["events_truncated"] = len(events) > event_limit
        data["events"] = [
            select(
                e,
                "timestamp event_id event from_status to_status reason_code attempt_count",
            )
            for e in events[:event_limit]
        ]
    return data


def export_view(row: dict) -> dict:
    """Expose a requested destination, never the source URL or verification plan."""
    return select(
        row,
        "task_id image_index local_path sha256 bytes mime_type evidence status error_category input_index file_verified host_access_verified content_identical reused z_index is_background has_transparency",
    )


def export_batch_view(rows: list[dict]) -> dict:
    items = [export_view(r) for r in rows]
    return {
        "items": items,
        "complete": bool(items)
        and all(i.get("local_path") and not i.get("error_category") for i in items),
    }


def runtime_view(row: dict) -> dict:
    """Only non-secret operational fields are eligible for a public status."""
    return select(
        row,
        "status version mode uptime_seconds client_count capacity remaining active_generations generation_limit unresolved active_uploads active_downloads active_decoders disk_pressure",
    )


def preview_content(block):
    """The transport only sees an already bounded raster thumbnail."""
    from base64 import b64encode

    from mcp.types import ImageContent

    if not block:
        return []
    mime, payload = block
    if (
        mime not in ("image/jpeg", "image/png")
        or 4 * ((len(payload) + 2) // 3) > 1048576
    ):
        raise Invalid("preview")
    return [
        ImageContent(
            type="image", mimeType=mime, data=b64encode(payload).decode("ascii")
        )
    ]
