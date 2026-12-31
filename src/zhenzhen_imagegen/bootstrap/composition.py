"""The backend, not each host, owns upgrade and the shared database worker."""

import asyncio
import os
from collections.abc import Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..application import services
from ..application.preparation import Preparation
from ..domain.models import SEED, T8, Invalid
from ..providers.aiT8starOrg.client import Adapter as T8Star
from ..providers.apiSeedanceNz.client import Adapter as Seedance
from ..providers.download import Downloader, Pinned
from ..providers.network import API, HOSTS, limits, proxy, tls
from ..providers.registry import REGISTRY
from ..providers.router import Router
from ..repository.migration import upgrade_locked
from ..repository.worker import DatabaseWorker
from ..runtime.ownership import InstanceLock
from ..scheduler.engine import Scheduler
from .settings import KEYS, MODELS, settings


@asynccontextmanager
async def database_owner(directory: Path):
    lock = InstanceLock(directory)
    lock.acquire()
    try:
        path = directory / "state.sqlite3"
        job = asyncio.create_task(asyncio.to_thread(upgrade_locked, path))
        try:
            await asyncio.shield(job)
        finally:
            if not job.done():
                await job
        worker = DatabaseWorker(path)
        try:
            await worker.fetchone("pragma user_version")
            yield worker
        finally:
            await worker.close()
    finally:
        lock.release()


ADAPTERS = {SEED: Seedance, T8: T8Star}


@dataclass
class Remote:
    router: Router
    apis: dict
    download: Downloader
    identity: str
    errors: tuple[str, ...]

    def adapter(self, provider=None, model=None):
        item = self.router.resolve(provider, model)
        return ADAPTERS[item.route.provider](item, self.apis[item.route.provider])


@asynccontextmanager
async def remote_services(
    path: Path, *, env=None, user=None, transport=None, download=None
):
    env = dict(os.environ if env is None else env)
    conf = settings(path, REGISTRY.models, env, **({"user": user} if user else {}))
    apis = {}
    async with AsyncExitStack() as stack:
        for p, account in conf.accounts.items():
            via = proxy(httpx.URL("https://" + HOSTS[p]), env)
            client = httpx.AsyncClient(
                trust_env=False,
                follow_redirects=False,
                verify=tls(env),
                proxy=None if transport else via,
                transport=transport(p) if transport else None,
                limits=limits(p),
            )
            await stack.enter_async_context(client)
            apis[p] = API(account, client, via is not None)
        files = await stack.enter_async_context(
            httpx.AsyncClient(
                transport=download or Pinned(env),
                trust_env=False,
                follow_redirects=False,
            )
        )
        yield Remote(
            Router(frozenset(apis), conf.default, conf.defaults),
            apis,
            Downloader(files),
            conf.ipc_identity,
            conf.errors,
        )


@dataclass(frozen=True)
class UseCases:
    generation: services.GenerationService
    estimation: services.EstimationService
    queries: services.TaskQueryService
    waiting: services.TaskWaitService
    recovery: services.RecoveryService
    exports: services.ExportService
    retention: services.RetentionService
    templates: services.TemplateService
    capabilities: services.CapabilityService
    runtime: services.RuntimeStatusService
    library: object | None = None
    cleanup: object | None = None


@asynccontextmanager
async def scheduled_services(
    db: DatabaseWorker,
    directory: Path,
    remote: Remote,
    *,
    contract: str,
    read: Callable,
    fetch: Callable | None = None,
    reserve: Callable,
    health: Callable,
    confirm: Callable,
    quote: Callable,
    exports: services.ExportService | None = None,
    retention: services.RetentionService | None = None,
    artifact_confirm: Callable | None = None,
    templates: services.TemplateService,
    options=None,
):
    """Construct one graph inside the directory and HTTP owner lifetimes."""
    from ..application.library import Library
    from ..application.materialization import Originals
    from ..application.retention import Retention
    from ..repository.retention import reconcile

    async def deny(*args):
        return False

    originals = Originals(db, directory, remote.download)
    for api in remote.apis.values():
        api.decode = originals.decode
    library = Library(originals, artifact_confirm or deny)
    manager = Retention(library)
    if not exports:
        exports = services.ExportService(
            library.export_image, library.export_images, library.export_artifacts
        )
    if not retention:
        retention = services.RetentionService(
            manager.preview, manager.authorize, manager.execute
        )
    if fetch is None:
        fetch = originals
    engine = Scheduler(
        db, directory, remote.adapter, Preparation(read), fetch, health=health
    )
    if options:
        engine.capacity = options.concurrency.max_unfinished
        engine.generation_limit = options.concurrency.max_generation
        engine.slots["download"] = asyncio.Semaphore(options.concurrency.max_downloads)
        originals.preview_limits = (
            options.preview.max_long_edge,
            options.preview.max_bytes,
        )
    queries = services.TaskQueryService(db, engine.now)
    waiting = services.TaskWaitService(queries, engine)

    def account(provider):
        if provider not in remote.apis:
            raise Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH")
        return remote.apis[provider].account.identity

    cases = UseCases(
        services.GenerationService(engine, waiting, account, reserve, contract),
        services.EstimationService(quote),
        queries,
        waiting,
        services.RecoveryService(engine, confirm),
        exports,
        retention,
        templates,
        services.CapabilityService(remote.router),
        services.RuntimeStatusService(engine),
        library,
        manager,
    )
    try:
        await db.run(reconcile, engine.now())
        await engine.start()
        await manager.sweep()
        yield cases
    finally:
        try:
            await engine.stop()
        finally:
            for api in remote.apis.values():
                api.decode = asyncio.to_thread
            originals.close()


def load_config(config_dir, data_dir, env_file=None):
    from .config import Config, options

    root = config_dir.resolve()
    source = (env_file or root / ".env").resolve()
    opts = options(root)
    credentials = settings(source, REGISTRY.models)
    return Config(
        root,
        data_dir.resolve(),
        source,
        opts,
        credentials.ipc_identity + opts.model_dump_json(),
        credentials.errors,
        {provider: provider in credentials.accounts for provider in (SEED, T8)},
        tuple(
            p
            for p, key in KEYS.items()
            if key in credentials.errors or MODELS[p] in credentials.errors
        ),
    )


async def periodic(retention, interval, sleep=asyncio.sleep):
    while True:
        await sleep(interval)
        try:
            await retention.sweep()
        except (OSError, RuntimeError, ValueError):
            continue


@asynccontextmanager
async def owned(config, *, transport=None, download=None):
    import time
    from functools import partial
    from importlib.metadata import version

    from ..application.desktop import Desktop, storage
    from ..artifacts.local import References
    from ..mcp_api.dispatch import Backend
    from ..repository.desktop_queries import templates
    from ..runtime.local_ipc import confirm

    async with AsyncExitStack() as stack:
        root = config.data_dir
        db = await stack.enter_async_context(database_owner(root))
        from ..runtime.events import events

        log = stack.enter_context(
            events(
                root,
                config.options.logging,
                REGISTRY.models,
                version("zhenzhen-imagegen-mcp"),
            )
        )
        remote = await stack.enter_async_context(
            remote_services(config.env_file, transport=transport, download=download)
        )
        if remote.identity + config.options.model_dump_json() != config.identity:
            raise RuntimeError("配置已变化")

        async def approve(records):
            lines = set()
            for record in records:
                scope = record.scope
                risk = (
                    "释放未决占用可能导致超额并发"
                    if scope.action == "release_unresolved_slot"
                    else "可能收费或上传素材"
                )
                lines.add(
                    f"{scope.subject} {scope.action} {scope.route.provider}/{scope.route.model} 数量 {scope.count} 素材 {len(scope.assets)} 上限 {scope.maximum or '未设置'} {risk}"
                )
            return await confirm("确认以下操作？\n" + "\n".join(sorted(lines))) is True

        async def artifact(action, plan, details):
            return await confirm(f"确认 {action} 计划 {plan} 详情 {details}") is True

        async def reserve(items):
            return True  # Space.admit under the transaction is authoritative

        async def template(tool, **args):
            return await db.run(templates, tool, args, int(time.time() * 1000))

        refs = References(root)
        cases = await stack.enter_async_context(
            scheduled_services(
                db,
                root,
                remote,
                contract="v5",
                read=refs.read,
                reserve=reserve,
                health=lambda: storage(root, 0)["status"],
                confirm=approve,
                artifact_confirm=artifact,
                quote=remote.adapter,
                templates=services.TemplateService(
                    *(
                        partial(
                            template,
                            t + "_prompt_template" + ("s" if t == "list" else ""),
                        )
                        for t in ("save", "get", "render", "list")
                    )
                ),
                options=config.options,
            )
        )
        app = Desktop(
            cases, remote, config, version("zhenzhen-imagegen-mcp"), confirm, refs
        )
        app.log = log
        timer = asyncio.create_task(
            periodic(
                cases.cleanup, config.options.maintenance.cleanup_check_interval_seconds
            )
        )
        try:
            yield Backend(app)
        finally:
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)


def arguments():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        nargs="?",
        default="serve",
        choices=(
            "serve",
            "doctor",
            "status",
            "config-check",
            "upgrade-check",
            "storage",
            "stop",
            "approve-cleanup",
            "enable-auto-cleanup",
            "approve-recovery",
        ),
    )
    parser.add_argument("--config-dir", type=Path, default=Path.cwd())
    parser.add_argument("--data-dir", type=Path, default=Path.cwd() / "runtime-data")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--plan-id")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--deep", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def run_backend():
    from ..runtime.owner import serve_owned_backend

    args = arguments()
    config = load_config(args.config_dir, args.data_dir, args.env_file)

    async def serve():
        async with owned(config) as backend:
            await serve_owned_backend(config, config.config_dir, backend)

    asyncio.run(serve())


def main():
    args = arguments()
    try:
        config = load_config(args.config_dir, args.data_dir, args.env_file)
    except (ValueError, OSError):
        raise SystemExit("配置无效，请检查 config.toml 与目录权限。") from None
    if args.action != "serve":
        from ..maintenance.commands import execute
        from ..repository.desktop_queries import diagnostics
        from ..repository.migration import preflight

        return asyncio.run(execute(args, config, preflight, diagnostics))

    async def serve():
        from ..mcp_api.server import create
        from ..runtime.shared_backend import shared_backend

        async with shared_backend(config, config.config_dir) as client:
            await create(client).run_async(transport="stdio", show_banner=False)

    try:
        asyncio.run(serve())
    except (ValueError, RuntimeError, OSError):
        raise SystemExit(
            "后台未就绪，请检查版本、配置差异和目录权限，必要时重启。"
        ) from None
