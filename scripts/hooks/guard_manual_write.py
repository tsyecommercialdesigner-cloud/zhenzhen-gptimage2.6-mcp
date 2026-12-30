"""Remind agents about the tracked manual and version-specific local copies."""

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
PATCH_PATH = re.compile(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", re.M)
MESSAGES = {
    "PreToolUse": (
        "写入 MANUAL.md 可先查阅本项目 openspec/specs/manual-writing/spec.md "
        "和 openspec/specs/manual-writing/guide.md。只保留六项任务的适用步骤，"
        "核对正式标签、入口和限制。"
    ),
    "PostToolUse": (
        "MANUAL.md 写后复核时，若未完整阅读或上下文失效，立即补读 openspec/specs/manual-writing/spec.md "
        "和 openspec/specs/manual-writing/guide.md。按角色复核每份实际改动的手册全文。按意图删除的文件只核对引用，不重建。"
        "只保留下载、安装、配置、升级、维护、使用。命令默认用 PowerShell。MCP 配置按 TOML、JSON、YAML 各写一份适用片段，复核本级升级与安全恢复。"
        "主动纠正授权范围内的明确偏差，符合规范不重写。按 AGENTS.md 对每个实际路径运行只读校验，"
        "修正后显式复验。缺少命令、失败未解决或无进展时暂停交付并报告。此提醒未执行校验。"
    ),
}


def manual_kind(path):
    if path == ROOT / "MANUAL.md":
        return "root"
    if (path.parent.parent == ROOT / ".local/manuals" and path.parent.name != ".."
            and path == path.parent / "MANUAL.md"):
        return "local"
    return None


def targets(tool, args):
    if tool in {"Write", "Edit", "MultiEdit"}:
        path = args.get("file_path")
        return [path] if isinstance(path, str) else []
    if tool == "apply_patch":
        patch = args.get("command") or args.get("patch")
        if isinstance(patch, str):
            return PATCH_PATH.findall(patch.replace("\r\n", "\n"))
    return []


def reminder(phase, cwd, paths):
    kinds = set()
    for path in paths:
        target = cwd / path
        kinds.add(manual_kind(target))
        try:
            kinds.add(manual_kind(target.resolve()))
        except (OSError, RuntimeError, ValueError):
            # A broken or cyclic link cannot establish a safe destination.
            continue
    if not kinds.intersection({"root", "local"}):
        return

    message = MESSAGES[phase]
    if "root" in kinds:
        message += "根手册随正常版本变更合入，严重错误及时纠正。"
    if "local" in kinds:
        message += (
            "本地实施副本 .local/manuals/<正式标签>/MANUAL.md 须核对标签、实际位置和链接，"
            "禁止越界、覆盖其他版本、提交、上传或打包。校验通过前不得用于实施。"
        )
    return message


def agy_hook(event):
    phase = event.get("hookEventName")
    if phase not in MESSAGES or event.get("error"):
        return {}
    match event.get("toolCall"):
        case {"name": "write_file" | "edit_file", "args": {"Path": str(path)}}:
            cwd = event.get("cwd")
            if not path or not (Path(path).is_absolute() or (isinstance(cwd, str) and Path(cwd).is_absolute())):
                return {}
        case _:
            return {}
    message = reminder(phase, Path(cwd or ROOT), [path])
    if not message:
        return {}
    if phase == "PreToolUse":
        return {"decision": "allow", "reason": message}
    # Older clients may not provide the result. Never replace unknown tool output.
    if isinstance(event.get("result"), str):
        return {"overwriteResult": event["result"] + "\n" + message}
    return {}


def main():
    event = json.load(sys.stdin)
    if "hookEventName" in event:
        print(json.dumps(agy_hook(event)))
        return
    phase = event.get("hook_event_name")
    args = event.get("tool_input")
    if phase not in MESSAGES or not isinstance(args, dict):
        return
    message = reminder(phase, Path(event.get("cwd") or ROOT), targets(event.get("tool_name"), args))
    if message:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": phase, "additionalContext": message,
        }}))


if __name__ == "__main__":
    main()
