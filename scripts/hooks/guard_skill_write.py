"""Read-only SKILL.md checks for a standalone project's hooks and CI."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
SPEC = "openspec/specs/skill-writing"
PATCH_PATH = re.compile(r"^\*\*\* (Add File|Update File|Delete File|Move to): (.+)$", re.M)
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RESOURCE = re.compile(r"(?:references|scripts|templates|assets)/[^/]+")
LINK = re.compile(r"\[[^\]\n]*\]\((?:<([^>\n]+)>|([^\s)]+))")
INLINE = re.compile(r"\x60((?:\.\.?/)*(?:references|scripts|templates|assets)/[^\x60\n]+)\x60")


def frontmatter(lines):
    try:
        import yaml
    except ImportError:
        raise ValueError("缺少 PyYAML，请在开发环境安装 scripts/hooks/requirements-skill.txt") from None

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            result = {}
            for key, value in node.value:
                name = self.construct_object(key, deep=True)
                if not isinstance(name, str) or name in result:
                    raise ValueError(f"YAML 第 {key.start_mark.line + 2} 行键重复或不是字符串")
                result[name] = self.construct_object(value, deep=deep)
            return result

    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("首行及 YAML 结束行须为 ---")
    end = lines.index("---", 1)
    try:
        header = yaml.load("\n".join(lines[1:end]), Loader=UniqueLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        location = f"第 {mark.line + 2} 行" if mark else ""
        raise ValueError(f"YAML {location}格式错误") from None
    if not isinstance(header, dict):
        raise ValueError("YAML 须为字段映射")
    return header, lines[end + 1:]


def check_fields(header, directory):
    name = header.get("name")
    if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name) or name != directory:
        raise ValueError("name 须为 1–64 字符的小写 kebab-case 并与技能目录同名")
    description = header.get("description")
    if (not isinstance(description, str) or not description.strip() or len(description) > 1024
            or re.search(r"</?[A-Za-z][^>]*>", description)):
        raise ValueError("description 须为 1–1024 字符的非空纯文本，不含 XML 标签")
    if "compatibility" in header:
        value = header["compatibility"]
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError("compatibility 须为 1–500 字符的非空文本")
    metadata = header.get("metadata", {})
    if not isinstance(metadata, dict) or not all(isinstance(v, str) for v in metadata.values()):
        raise ValueError("metadata 须为字符串映射")


def check_resources(folder, body):
    # Only literal package references are checked. Never fetch URLs or execute examples.
    links = (a or b for a, b in LINK.findall(body))
    paths = {unquote(link.split("#")[0]) for link in links
             if not re.match(r"(?:#|[a-z][a-z0-9+.-]*://|mailto:)", link, re.I)}
    paths.update(INLINE.findall(body))
    for raw in sorted(paths):
        path = raw.removeprefix("./")
        if "\\" in path or ":" in path or ".." in path.split("/") or Path(path).is_absolute():
            raise ValueError("资源须使用包内相对路径和正斜杠")
        if path == "SKILL.md":
            continue
        if not RESOURCE.fullmatch(path):
            raise ValueError(f"资源须直接引用一级目录内的文件：{path}")
        target = folder / path
        if not target.resolve().is_relative_to(folder):
            raise ValueError("资源链接越出技能目录")
        if (not target.is_file() or target.parent.name not in os.listdir(folder)
                or target.name not in os.listdir(target.parent)):
            raise ValueError(f"资源缺失或大小写错误：{path}")


def validate(path):
    if path.name != "SKILL.md" or path.name not in os.listdir(path.parent):
        raise ValueError("入口须准确命名为 SKILL.md")
    if path.is_symlink() or not path.is_file():
        raise ValueError("需要真实存在的技能入口文件")
    header, body = frontmatter(path.read_text(encoding="utf-8").splitlines())
    check_fields(header, path.parent.name)
    content = "\n".join(body)
    if not content.strip():
        raise ValueError("正文不能为空")
    check_resources(path.parent, content)
    review = "，超过 500 行，请拆分或记录评审依据" if len(body) > 500 else ""
    return f"结构通过，正文 {len(body)} 行{review}"


def check(paths):
    messages = []
    failed = False
    for path in sorted(set(paths)):
        label = path.relative_to(ROOT)
        try:
            if not path.resolve().is_relative_to(ROOT):
                raise ValueError("越出工作区")
            result = validate(path)
        except (OSError, ValueError, RuntimeError, OverflowError) as exc:
            failed = True
            result = f"校验失败，{exc}"
        messages.append(f"{label}：{result}")
    return messages, failed


def targets(tool, args):
    if tool in {"Write", "Edit", "MultiEdit"} and isinstance(args.get("file_path"), str):
        yield args["file_path"], False
    elif tool == "apply_patch":
        patch = args.get("command") or args.get("patch")
        if isinstance(patch, str):
            entries = PATCH_PATH.findall(patch.replace("\r\n", "\n"))
            for i, (action, path) in enumerate(entries):
                moved = action == "Update File" and i + 1 < len(entries) and entries[i + 1][0] == "Move to"
                yield path, moved or action == "Delete File"


def feedback(phase, cwd, entries):
    files, removed = set(), set()
    for raw, deletion in entries:
        path = Path(os.path.abspath(cwd / raw))
        if path.name.casefold() == "skill.md" and path.is_relative_to(ROOT):
            (removed if deletion else files).add(path)
    if not (files or removed):
        return "", False
    if phase == "PreToolUse":
        return (f"写入 SKILL.md 可先查阅本项目 {SPEC}/spec.md 和 {SPEC}/guide.md。"
                "核对触发条件、资源、执行与权限边界。写后校验并复核行为。"), False
    messages, failed = check(files)
    if removed:
        messages.append("涉及移除或改名，请复核原路径引用、交付清单和注册。")
    if failed:
        messages.append("写入未撤销。校验失败时暂停交付。")
    messages.append(
        f"写后复核时，若未完整阅读或上下文失效，立即补读 {SPEC}/spec.md 和 {SPEC}/guide.md。"
        "结构检查不覆盖行为，另核对触发、资源、权限和失败路径。"
        "主动纠正授权范围内的明确偏差，修正后按 AGENTS.md 对受影响入口显式复验。"
        "符合规范不重写，受阻或无进展时停止并报告。"
    )
    return "\n".join(messages), failed


def agy_hook(event):
    phase = event.get("hookEventName")
    if phase not in ("PreToolUse", "PostToolUse") or event.get("error"):
        return {}
    match event.get("toolCall"):
        case {"name": "write_file" | "edit_file", "args": {"Path": str(path)}}:
            cwd = event.get("cwd")
            if not path or not (Path(path).is_absolute() or (isinstance(cwd, str) and Path(cwd).is_absolute())):
                return {}
        case _:
            return {}
    message, _ = feedback(phase, Path(cwd or ROOT), [(path, False)])
    if not message:
        return {}
    if phase == "PreToolUse":
        return {"decision": "allow", "reason": message}
    # Agy ignores nonzero exits. Append diagnostics without discarding the tool result.
    if isinstance(event.get("result"), str):
        return {"overwriteResult": event["result"] + "\n" + message}
    return {}


def hook(event):
    if "hookEventName" in event:
        print(json.dumps(agy_hook(event)))
        return 0
    phase = event.get("hook_event_name")
    args = event.get("tool_input")
    if phase not in ("PreToolUse", "PostToolUse") or not isinstance(args, dict):
        return 0
    cwd = ROOT / (event.get("cwd") or ".")
    message, failed = feedback(phase, cwd, targets(event.get("tool_name"), args))
    if failed:
        print(message, file=sys.stderr)
        return 2
    if message:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": phase, "additionalContext": message}}))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hook", action="store_true")
    parser.add_argument("paths", type=Path, nargs="*")
    options = parser.parse_args()
    if options.hook:
        return hook(json.load(sys.stdin))
    if not options.paths:
        parser.error("指定 SKILL.md 或技能目录")
    files = []
    for item in options.paths:
        path = Path(os.path.abspath(item))
        if not path.is_relative_to(ROOT) or not path.resolve().is_relative_to(ROOT):
            parser.error("不能校验工作区外的文件")
        if path.is_dir():
            found = [p for p in path.rglob("*") if p.name.casefold() == "skill.md"]
            if not found:
                parser.error(f"{item} 未找到 SKILL.md")
            files.extend(found)
        else:
            files.append(path)
    messages, failed = check(files)
    print("\n".join(messages), file=sys.stderr if failed else sys.stdout)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
