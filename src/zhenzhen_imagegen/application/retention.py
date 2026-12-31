"""Explicit handoff of cleanup plans. No file scanning or deletion outside registered originals."""

import asyncio
import copy
from contextlib import AsyncExitStack
from uuid import uuid4

from ..artifacts import local
from ..domain.models import Invalid
from ..repository import protected
from ..repository import retention as repo


class Retention:
    def __init__(self, library):
        self.library = library
        self.db = library.db
        self.now = library.now
        self.plans = {}
        self.gate = asyncio.Lock()

    async def preview(self, **criteria):
        from datetime import datetime

        if "keep_latest" in criteria:
            criteria["keep"] = criteria.pop("keep_latest")
        if isinstance(criteria.get("before"), str):
            try:
                stamp = datetime.fromisoformat(criteria["before"])
                if not stamp.tzinfo:
                    raise ValueError
                criteria["before"] = int(stamp.timestamp() * 1000)
            except ValueError:
                raise Invalid("before") from None
        result = repo.select(await self.db.run(repo.eligible), **criteria)
        result.update(plan_id=uuid4().hex, expires_at=self.now() + 300000)
        self.plans[result["plan_id"]] = (copy.deepcopy(result), False)
        return result

    async def authorize(self, plan_id):
        plan, _ = self.plans.pop(plan_id, (None, False))
        if not plan or plan["expires_at"] <= self.now():
            raise Invalid("plan_id", (), "STATE_CONFLICT")
        for action in (
            ["authorize_cleanup", "confirm_layer_loss"]
            if plan["layer_exception"]
            else ["authorize_cleanup"]
        ):
            if (
                await self.library.confirmation(action, plan_id, copy.deepcopy(plan))
                is not True
            ):
                raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
        self.plans[plan_id] = (plan, True)

    async def execute(self, plan_id):
        plan, approved = self.plans.pop(plan_id, (None, False))
        if not approved or plan["expires_at"] <= self.now():
            raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
        return await self._remove(plan["items"], plan_id, plan["expires_at"])

    async def enabled(self):
        return await self.db.run(repo.enabled)

    async def configure(self, enabled):
        if type(enabled) != bool or (
            enabled
            and await self.library.confirmation(
                "set_retention_policy", uuid4().hex, {"days": 90, "enabled": True}
            )
            is not True
        ):
            raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
        async with self.gate:
            await self.db.run(repo.configure, enabled, self.now())

    async def sweep(self):
        self.plans = {
            k: v for k, v in self.plans.items() if v[0]["expires_at"] > self.now()
        }
        await self.db.run(protected.expire, self.now())
        from ..artifacts import snapshots

        folder = self.library.root / "reference-staging"
        if folder.is_dir() and not folder.is_symlink() and not folder.is_junction():
            for tid in {p.name.split(".")[0] for p in folder.glob("*.snapshot")}:
                t = await self.db.fetchone(
                    "SELECT task_id,status,snapshot_json FROM tasks WHERE task_id=?",
                    (tid,),
                )
                if t:
                    await asyncio.to_thread(snapshots.reclaim, self.library.root, [t])
        if not await self.enabled():
            return 0
        plan = repo.select(
            await self.db.run(repo.eligible), before=self.now() - repo.AGE
        )
        return await self._remove(repo.automatic_round(plan["items"]), None, None)

    async def _remove(self, items, plan_id, expires):
        groups = {}
        for item in items:
            groups.setdefault(repo.group(item), []).append(item)
        deleted = 0
        for group in groups.values():
            async with AsyncExitStack() as stack:
                for r in sorted(group, key=lambda x: x["image_index"]):
                    await stack.enter_async_context(
                        self.library.locks.serial((r["task_id"], r["image_index"]))
                    )
                try:
                    for r in group:
                        await asyncio.to_thread(local.verify, self.library.root, r)
                except (OSError, ValueError):
                    continue
                if expires and expires <= self.now():
                    break
                ids = await self.db.run(repo.begin, group, self.now(), plan_id)
                if not ids:
                    continue
                for row, eid in zip(group, ids, strict=True):
                    async with self.gate:
                        state = "skipped"
                        if (not plan_id and await self.enabled()) or (
                            plan_id and self.now() < expires
                        ):
                            try:
                                await asyncio.to_thread(self._unlink, row)
                                state = "deleted"
                                deleted += 1
                            except (OSError, ValueError):
                                state = "uncertain"
                        await self.db.run(repo.finish, row, eid, state, self.now())
        return deleted

    def _unlink(self, row):
        path = local.verify(self.library.root, row)
        path.unlink()
