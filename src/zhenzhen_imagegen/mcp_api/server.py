"""FastMCP publishes the same contracts used by the backend parser."""

import json
from importlib.metadata import version

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_context
from fastmcp.tools import Tool
from fastmcp.tools.tool import ToolResult
from mcp.types import CallToolResult, TextContent

from ..domain.models import Invalid
from ..runtime.local_ipc import IPCOutcomeUnknown, interaction
from .schemas.examples import EXAMPLES
from .schemas.tools import TOOLS, schema
from .views import failure, preview_content

HELP = {
    "list_providers": "第一步，查本地凭据配置和默认服务，不联网。",
    "get_capabilities": "第二步，按 provider 选型，未配置时仍可查契约。",
    "get_model_info": "第三步，按 provider 和 model 获取约束、参数和可复制示例。",
    "estimate_image_cost": "单项估价，不提交生成。上传本地素材需用户授权。",
    "estimate_batch_cost": "批量估价。检查缺失报价，不能保证最终实扣。",
    "generate_image": "提交单项 request。仅 get_model_info 返回 double_example 的型号可按该示例请求 n=2。生成可能收费，上传与生成须授权。超时按原键查任务，未知禁止重发。",
    "generate_batch": "提交 1–20 个 requests。一次确认整批范围，新增费用另确认。按 batch_id 续查。",
    "wait_image_tasks": "task_ids 和 batch_id 二选一，等待 1–120 秒。超时不取消、不重发。",
    "get_task": "task_id 或 idempotency_key 二选一。遵循 next_action，unknown 禁止重发。",
    "list_tasks": "按批次、状态或时间筛选，下一页原样传 cursor。",
    "get_image": "按 task_id 查看整组原件信息和至多一张缩略图。省略索引选首个可用项，GIF 只显示首帧。",
    "export_image": "原样复制指定索引到本机绝对文件路径，不覆盖。沙箱路径须先映射。",
    "export_images": "将单个任务所有可用原件复制到本机目录，不覆盖。",
    "export_artifacts": "跨任务按索引和文件名导出到本机目录，逐项核对结果。",
    "recover_task": "使用原有证据恢复或补授权，不重新生成。",
    "accept_gif_size": "核对摘要与实际尺寸后经用户确认接受 GIF 原件。",
    "accept_static_size": "旧兼容入口。静态尺寸偏差只警告，请先查询原任务。",
    "close_task": "确认后结案，不取消上游。默认保留未决占用，释放可能导致超额并发且需单独确认。",
    "inspect_closed_artifact": "只读检查已结案候选，不改变任务。",
    "export_closed_artifact": "核对摘要并经用户确认后原样导出，保留结案状态。",
    "save_prompt_template": "保存双花括号提示模板，更新时提供 expected_version。",
    "get_prompt_template": "按代号读取提示模板和版本。",
    "list_prompt_templates": "按关键字分页浏览提示模板。",
    "render_prompt_template": "按声明的变量渲染模板，不生成图片。",
    "get_runtime_status": "只读本地队列、磁盘和保留状态，不代表实际准入。",
    "preview_cleanup": "before 或 keep_latest 二选一。仅预览，不删除。",
    "authorize_cleanup": "请用户批准具体清理计划，不能代用户授权。",
    "execute_cleanup": "执行已批准且未过期的一次性计划。",
    "get_retention_policy": "查询本地自动清理授权。",
    "set_retention_policy": "默认关闭。启用须确认，仅清理超过 90 天的合格产物。",
}
GUIDE = "先查型号能力。按商品事实、用途、构图、文字和交付格式优化，不补造事实。aiT8starOrg 的 Chat 尺寸不可定制。"


async def ask(message):
    try:
        ctx = get_context()
        params = ctx.session.client_params
        if params is None:
            return None
        caps = params.capabilities
        if not caps.elicitation:
            return None
        reply = await ctx.elicit(message, None)
        return reply.action == "accept"
    except Exception:  # noqa: BLE001 - unusable Host interaction must fail closed
        return False


class Response(ToolResult):
    def to_mcp_result(self):
        value = self.structured_content or {}
        return CallToolResult(
            content=self.content,
            structuredContent=value,
            isError=not value.get("ok", False),
        )


def create(client, *, resources=True):
    name = "zhenzhen-imagegen-mcp"
    server = FastMCP(name, version=version(name))

    class Public(Tool):
        async def run(self, arguments):
            token = interaction.set(ask)
            try:
                out = await client.call(self.name, arguments)
            except IPCOutcomeUnknown:
                out = failure(Invalid("task_id", (), "SUBMISSION_UNKNOWN"))
            except Exception:  # noqa: BLE001 - never forward runtime error details
                out = failure(Invalid("runtime", (), "SERVICE_UNAVAILABLE"))
            finally:
                interaction.reset(token)
            payload = out.pop("_preview", None)
            block = (out["data"]["preview_mime_type"], payload) if payload else None
            text = json.dumps(out, ensure_ascii=False, default=str)
            return Response(
                content=[TextContent(type="text", text=text), *preview_content(block)],
                structured_content=json.loads(text),
            )

    for tool in TOOLS:
        server.add_tool(
            Public(
                name=tool,
                description=HELP[tool]
                + " 示例 "
                + json.dumps(EXAMPLES[tool], ensure_ascii=False),
                parameters=schema(tool),
            )
        )
    if not resources:
        return server

    def register(uri, key):
        async def read():
            if key in ("providers", "models", "capabilities"):
                return json.dumps(
                    (
                        await client.call(
                            "list_providers"
                            if key == "providers"
                            else "get_capabilities",
                            {},
                        )
                    )["data"],
                    ensure_ascii=False,
                )
            if key == "tool-examples":
                return json.dumps(EXAMPLES, ensure_ascii=False)
            return {
                "prompt-guide": GUIDE,
                "recovery-guide": HELP["get_task"] + HELP["recover_task"],
                "cost-guide": HELP["estimate_batch_cost"] + HELP["generate_image"],
            }[key]

        server.resource(uri, name=uri.replace("://", "-"))(read)

    for key in (
        "providers",
        "models",
        "capabilities",
        "prompt-guide",
        "recovery-guide",
        "tool-examples",
        "cost-guide",
    ):
        register("imagegen://" + key, key)
    for key in ("capabilities", "prompt-guide", "recovery-guide", "tool-guide"):
        register("gptimage://" + key, "tool-examples" if key == "tool-guide" else key)

    @server.resource("imagegen://models/{provider}/{model}")
    async def model_contract(provider: str, model: str) -> str:
        return json.dumps(
            await client.call("get_model_info", {"provider": provider, "model": model}),
            ensure_ascii=False,
        )

    @server.prompt()
    def optimize_ecommerce_prompt(
        requirement: str, product_facts: str, image_purpose: str
    ) -> str:
        return f"{GUIDE} 用途 {image_purpose} 需求 {requirement} 已确认事实 {product_facts}"

    return server
