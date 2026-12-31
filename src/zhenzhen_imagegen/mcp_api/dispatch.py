"""Backend side of the public, typed tool boundary."""

import logging
import time

from ..application.discovery import capabilities, model_info, providers
from ..domain.models import Invalid
from .requests import command, parse
from .schemas.tools import action
from .views import failure, result, select, task_view


def task(row, **options):
    if row.get("pending_actions"):
        row = {
            **row,
            "authorization": {
                "required": True,
                "action": row["pending_actions"][0],
                "provider": row["provider"],
            },
        }
    data = task_view(row, **options)
    data["warnings"] = row.get("warnings", [])
    details = []
    for item in row.get("warning_details", []):
        if not isinstance(item, dict) or item.get("code") not in data["warnings"]:
            continue
        detail = {
            k: item[k]
            for k in ("code", "severity", "image_index", "message")
            if k in item
        }
        for key in ("requested_size", "actual_size", "delta"):
            size = item.get(key)
            if isinstance(size, dict) and all(
                type(size.get(k)) is int for k in ("width", "height")
            ):
                detail[key] = {k: size[k] for k in ("width", "height")}
        details.append(detail)
    if details:
        data["warning_details"] = details
    for key in (
        "pending_actions",
        "generation_slot_held",
        "error_phase",
        "complete",
        "available_indices",
        "missing_indices",
    ):
        if key in row:
            data[key] = row[key]
    return data


class Backend:
    def __init__(self, app):
        self.app = app
        self.busy = app.busy

    async def call(self, name, arguments):
        started = time.monotonic()
        ok = False
        identity = {}
        try:
            args = parse(name, arguments)
            data = await self.dispatch(name, args)
            # Only project identifiers from a resolved task, never raw inputs.
            if name in {"get_task", "generate_image", "recover_task"} and isinstance(
                data, dict
            ):
                identity = {k: data[k] for k in ("task_id", "batch_id") if k in data}
            ok = True
            if name == "get_image":
                image, block = data
                if not isinstance(image, dict):
                    raise Invalid("task_id")
                image["cost"] = select(
                    image.get("cost") or {},
                    "estimated_amount actual_amount currency estimate_status settlement_status enhancement_enabled enhancement_amount estimated_at settled_at",
                )
                if "PREVIEW_UNAVAILABLE" in image["warnings"]:
                    image.setdefault("warning_details", []).append(
                        {
                            "code": "PREVIEW_UNAVAILABLE",
                            "severity": "warning",
                            "image_index": image["image_index"],
                            "message": "预览不可用，请导出原件。",
                        }
                    )
                out = result(image)
                out["warnings"] = image["warnings"]
                out["warning_details"] = image.get("warning_details", [])
                if block:
                    out["_preview"] = block[1]
                return out
            out = result(data)
            if isinstance(data, dict):
                out["warnings"] = data.get("warnings", [])
                out["warning_details"] = data.get("warning_details", [])
            return out
        except Invalid as e:
            return failure(e)
        except (OSError, ValueError, RuntimeError):
            return failure(Invalid("runtime", (), "STATE_CONFLICT"))

        finally:
            logging.getLogger(__name__).info(
                "tool",
                extra={
                    "event": "tool",
                    **identity,
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                    "ok": ok,
                },
            )

    async def dispatch(self, name, args):
        app = self.app
        c = app.cases
        if name == "get_runtime_status":
            return await app.status()
        if name == "list_providers":
            return providers(app.router)
        if name == "get_capabilities":
            return capabilities(app.router, **args)
        if name == "get_model_info":
            return model_info(app.router, **args)
        if name.endswith("_template") or name == "list_prompt_templates":
            return await app.template(name, args)
        if name.startswith(("generate_", "estimate_")):
            cmd = await app.plan(command, name, args)
            batch = "requests" in args
            if name.startswith("estimate_"):
                prices = await app.estimate(cmd)
                return prices if batch else prices["items"][0]
            bid, rows, done, items = await app.submit(cmd, batch)
            if batch:
                data = {
                    "batch_id": bid,
                    "items": [
                        {**i, "task": task(r)} for i, r in zip(items, rows, strict=True)
                    ],
                }
                if not done:
                    data["next_action"] = action("wait_image_tasks", batch_id=bid)
            else:
                data = task(rows[0])
            if done is not None:
                data.update(wait_completed=done, wait_timeout=not done)
            return data
        if name == "wait_image_tasks":
            done, rows = await c.waiting.wait(**args)
            data = {
                "wait_completed": done,
                "wait_timeout": not done,
                "tasks": [task(r) for r in rows],
            }
            if not done:
                data["next_action"] = action(name, **args)
            return data
        if name in ("get_task", "list_tasks"):
            rows, cursor = await app.search(args)
            if name == "list_tasks":
                return {"items": [task(r) for r in rows], "next_cursor": cursor}
            if not rows:
                raise Invalid("task_id", (), "NOT_FOUND")
            return task(
                rows[0],
                include_events=args.get("include_events", False),
                event_limit=args.get("event_limit", 20),
            )
        if name == "get_image":
            if not app.config.options.preview.enabled:
                args["include_preview"] = False
            return await c.library.get_image(**args)
        if name in (
            "export_image",
            "export_artifacts",
            "export_images",
            "inspect_closed_artifact",
            "export_closed_artifact",
        ):
            return await getattr(c.library, name)(**args)
        if name in (
            "recover_task",
            "close_task",
            "accept_gif_size",
            "accept_static_size",
        ):
            tid = args["task_id"]
            if name == "close_task":
                await c.recovery.close(
                    tid,
                    args["expected_status"],
                    args.get("release_unresolved_slot", False),
                )
            elif name in ("accept_gif_size", "accept_static_size"):
                await getattr(c.library, name)(**args)
            elif name == "recover_task":
                await c.recovery.recover_task(tid)
            else:
                raise Invalid("task_id", (), "STATE_CONFLICT")
            return task(await c.queries.get_task(tid))
        if name == "preview_cleanup":
            return await c.cleanup.preview(**args)
        if name == "authorize_cleanup":
            await c.cleanup.authorize(**args)
            return {**args, "authorized": True}
        if name == "execute_cleanup":
            return {"deleted": await c.cleanup.execute(**args)}
        if name == "set_retention_policy":
            await c.cleanup.configure(**args)
        if name in ("set_retention_policy", "get_retention_policy"):
            return {"enabled": await c.cleanup.enabled(), "retention_days": 90}
        raise Invalid("tool")
