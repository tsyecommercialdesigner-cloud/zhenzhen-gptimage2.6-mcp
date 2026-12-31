"""Minimal JSON arguments for schema drift checks, not commands to execute."""

TASK = {"task_id": "local-example"}
FILE = {"destination": "D:/Images/cup.png"}
PLAN = {"plan_id": "a" * 32}
HASH = "0" * 64
MODEL = {"model": "zhenzhen-image-g-v2.6-flare"}
QUOTE = {**MODEL, "prompt": "Blue cup"}
GENERATE = {**QUOTE, "idempotency_key": "cup-01"}
EXAMPLES = {
    "list_providers": {},
    "get_capabilities": {},
    "get_model_info": MODEL,
    "generate_image": {"request": GENERATE},
    "generate_batch": {"requests": [GENERATE]},
    "estimate_image_cost": {"request": QUOTE},
    "estimate_batch_cost": {"requests": [QUOTE]},
    "get_task": {**TASK, "include_events": True, "event_limit": 20},
    "list_tasks": {},
    "wait_image_tasks": {"task_ids": [TASK["task_id"]]},
    "get_image": TASK,
    "export_image": {**TASK, **FILE},
    "export_images": {**TASK, "destination_dir": "D:/Images"},
    "export_artifacts": {
        "items": [{**TASK, "image_index": 0, "filename": "cup.png"}],
        "destination_dir": "D:/Images",
    },
    "recover_task": TASK,
    "accept_gif_size": {**TASK, "sha256": HASH, "width": 512, "height": 512},
    "accept_static_size": {**TASK, "candidate_digest": HASH},
    "close_task": {
        **TASK,
        "expected_status": "unknown",
        "reason": "User confirmed closure",
    },
    "inspect_closed_artifact": TASK,
    "export_closed_artifact": {**TASK, "sha256": HASH, **FILE},
    "save_prompt_template": {"code": "cup", "content": "Blue cup", "variables": []},
    "get_prompt_template": {"code": "cup"},
    "list_prompt_templates": {},
    "render_prompt_template": {"code": "cup", "variables": {}},
    "preview_cleanup": {"keep_latest": 50},
    "authorize_cleanup": PLAN,
    "execute_cleanup": PLAN,
    "get_runtime_status": {},
    "get_retention_policy": {},
    "set_retention_policy": {"enabled": False},
}
