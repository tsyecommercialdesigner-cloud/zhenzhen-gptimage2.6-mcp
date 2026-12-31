"""Read-only by default. Never start an owner or touch network services."""

import asyncio
import json
import os
import platform
import time
from importlib.metadata import version

from ..application.desktop import storage
from ..runtime.control import request_stop
from ..runtime.discovery import read_endpoint
from ..runtime.shared_launch import Probe, backend_identity, probe_backend


def volumes(root):
    groups = {
        k: {"files": 0, "bytes": 0, "protected_bytes": 0, "cleanable_bytes": 0}
        for k in (
            "originals",
            "staging",
            "references",
            "responses",
            "quarantine",
            "database",
            "backups",
            "logs",
            "unclassified",
        )
    }
    errors = 0

    def walk(folder, group=None):
        nonlocal errors
        try:
            for p in folder.iterdir():
                if p.is_symlink() or p.is_junction():
                    errors += 1
                    continue
                category = group or {
                    "images": "originals",
                    "reference-staging": "references",
                }.get(
                    p.name,
                    p.name
                    if p.name in groups
                    else "database"
                    if p.name.startswith("state.sqlite3")
                    else "unclassified",
                )
                if p.is_dir():
                    walk(p, category)
                elif p.is_file():
                    info = groups[category]
                    size = p.stat().st_size
                    info["files"] += 1
                    info["bytes"] += size
                    info["protected_bytes"] += size
        except OSError:
            errors += 1

    if root.exists():
        walk(root)
    return {
        "estimated": True,
        "at": int(time.time()),
        "categories": groups,
        "skipped": errors,
        "scope": "保守统计，未经清理计划核对的文件均计为受保护。",
    }


async def execute(args, config, preflight, diagnostics):
    action = args.action
    root = config.data_dir
    path = root / "state.sqlite3"
    out: dict = {
        "service": "zhenzhen-imagegen-mcp",
        "version": version("zhenzhen-imagegen-mcp"),
        "platform": platform.system(),
        "python": platform.python_version(),
    }
    if (args.report or args.output) and not (
        action == "doctor" and args.report and args.output
    ):
        raise SystemExit("仅 doctor --report --output 可写报告")
    if action in ("config-check", "doctor"):
        out.update(
            options=config.options.model_dump(),
            configuration_valid=not config.errors,
            providers=config.providers,
        )
    probe = Probe.ABSENT
    unsafe = False
    if action not in ("config-check", "upgrade-check", "storage"):
        try:
            if (root / ".shared-backend" / "endpoint.json").is_file():
                probe = await asyncio.to_thread(
                    probe_backend, config, config.config_dir
                )
        except (RuntimeError, OSError, ValueError):
            unsafe = True
        out["runtime"] = "unsafe" if unsafe else probe.value
    if action == "status" and probe == Probe.READY:
        from ..runtime.local_ipc import RemoteBackend

        try:
            endpoint = read_endpoint(root)
            if endpoint is None:
                raise RuntimeError
            client = RemoteBackend(
                endpoint, backend_identity(config, config.config_dir, endpoint.token)
            )
            reply = await asyncio.wait_for(client.call("get_runtime_status", {}), 5)
            if not reply.get("ok"):
                raise RuntimeError
            out["snapshot"] = reply["data"]
        except (OSError, RuntimeError, ValueError, EOFError):
            out["runtime"] = "unreachable"
    if action in ("stop", "approve-cleanup", "enable-auto-cleanup", "approve-recovery"):
        if probe != Probe.READY:
            raise SystemExit("后台未连接或配置不一致")
        endpoint = read_endpoint(root)
        if not endpoint:
            raise SystemExit("后台已退出")
        identity = backend_identity(config, config.config_dir, endpoint.token)
        if action == "stop":
            out["stopping"] = await request_stop(endpoint, identity)
        else:
            from ..runtime.control import approve

            out = await approve(endpoint, identity, action, args.plan_id)
    if action == "upgrade-check":
        try:
            info = preflight(path)
            out.update(
                schema=info["version"],
                missing_count=len(info["missing"]),
                compatible=True,
            )
        except Exception:  # noqa: BLE001 - never disclose a SQLite exception
            out.update(
                compatible=False,
                advice="请先停止旧服务并核对数据库与备份，禁止强制升级。",
            )
    if action in ("storage", "doctor"):
        out["storage"] = storage(root, 0)
        if action == "storage":
            out.update(volumes(root))
    if action == "doctor":
        checks = {}

        def check(name, state, advice):
            checks[name] = {"status": state, "advice": advice}

        check("installation", "PASS", "已读取安装版本。")
        check(
            "configuration", "FAIL" if config.errors else "PASS", "配置变更须重启后台。"
        )
        check(
            "credentials",
            "PASS" if any(config.providers.values()) else "WARNING",
            "仅核对本地配置，远端未验证。",
        )
        check(
            "runtime",
            "PASS"
            if probe == Probe.READY
            else "FAIL"
            if unsafe or probe == Probe.INCOMPATIBLE
            else "SKIPPED",
            "后台离线时不自动启动，版本或配置冲突请先停机核对。",
        )
        try:
            out.update(diagnostics(path, args.deep))
            check(
                "database",
                "PASS"
                if out["schema"] == 5
                else "WARNING"
                if out["schema"] < 5
                else "FAIL",
                "仅检查，不执行迁移。",
            )
        except Exception:  # noqa: BLE001 - opaque storage faults
            check("database", "FAIL", "存储异常，禁止写入、清理或直接覆盖数据库。")
        check(
            "storage",
            "SKIPPED"
            if not root.exists()
            else "PASS"
            if out["storage"]["status"] == "normal"
            else "WARNING",
            "余量未扣在途预留，实际准入以后台为准。",
        )
        check(
            "tasks",
            "SKIPPED"
            if "queue" not in out
            else "WARNING"
            if out["queue"]["unresolved"]
            else "PASS",
            "结果不明请查询原任务，禁止重发。",
        )
        check(
            "artifacts",
            "SKIPPED"
            if "checked" not in out
            else "FAIL"
            if out["failures"]
            else "PASS",
            "仅 --deep 复核原件摘要。",
        )
        check(
            "security",
            "FAIL"
            if unsafe or root.exists() and not os.access(root, os.R_OK | os.W_OK)
            else "PASS"
            if root.exists()
            else "SKIPPED",
            "核对本机目录权限与后台访问保护。",
        )
        out["checks"] = checks
    # Preserve backend_control's public status field for existing scripts.
    if action in ("status", "stop"):
        out["status"] = "stopping" if out.get("stopping") else out["runtime"]
    text = json.dumps(out, ensure_ascii=args.json, indent=None if args.json else 2)
    if args.report:
        target = args.output
        if (
            not target.is_absolute()
            or str(target).startswith(("//", "\\\\"))
            or target.suffix.lower() != ".json"
            or target.resolve().is_relative_to(root)
            or any(p.is_symlink() or p.is_junction() for p in target.parents)
        ):
            raise SystemExit("请指定数据目录外的本机 JSON 文件。")
        try:
            with target.open("x", encoding="utf8") as stream:
                stream.write(text)
        except OSError:
            raise SystemExit("报告路径无效或已存在，不覆盖。") from None
    print(text)
    if (
        out.get("compatible") is False
        or out.get("configuration_valid") is False
        or any(v["status"] == "FAIL" for v in out.get("checks", {}).values())
    ):
        raise SystemExit(1)
