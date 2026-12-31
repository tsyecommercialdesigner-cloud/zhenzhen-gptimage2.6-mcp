from .local_ipc import connect, read_frame, write_frame


async def request_stop(endpoint, identity):
    reader, writer = await connect(endpoint, identity)
    try:
        await write_frame(writer, {"op": "stop"}, timeout=5)
        return (await read_frame(reader, timeout=5)).get("status") == "stopping"
    finally:
        writer.close()
        await writer.wait_closed()


async def approve(endpoint, identity, action, plan):
    import re
    import sys

    if not sys.stdin.isatty() or not plan or not re.fullmatch("[a-f0-9]{32}", plan):
        raise SystemExit("必须在本机交互终端指定有效计划")

    async def exchange(op, **args):
        reader, writer = await connect(endpoint, identity)
        try:
            await write_frame(
                writer, {"op": op, "plan_id": plan, "action": action, **args}, timeout=5
            )
            return await read_frame(reader, timeout=5)
        finally:
            writer.close()
            await writer.wait_closed()

    try:
        info = await exchange("review")
        print(
            ascii(info["message"])
            if any(ord(c) < 32 and c != "\n" for c in info["message"])
            else info["message"]
        )
        if input(f"输入 APPROVE {plan} 确认本次操作：") != "APPROVE " + plan:
            await exchange("decline", challenge=info["challenge"])
            raise SystemExit("未批准")
        return await exchange("approve", challenge=info["challenge"])
    except (RuntimeError, OSError, KeyError):
        raise SystemExit("计划无效、已过期或后台已重启。") from None
