"""Rebuild outstanding reservations under the admission transaction."""

import json
import shutil

from ..domain.resources import MIB, Limit, select


class Space:
    def __init__(self, root, free=None):
        self.root = root
        self.free = free or (lambda: shutil.disk_usage(root).free)

    def available(self):
        return max(0, self.free() - 2048 * MIB)

    def check(self, size):
        available = self.available()
        if size > available:
            raise Limit("INSUFFICIENT_DISK_SPACE", size, available)

    def outstanding(self, row, registered, *, scan=True):
        if not row["expected_count"]:
            return 0
        policy = select(row)
        count = row["expected_count"]
        # Same-volume promotion needs one copy, including its staging bytes.
        needed = min(policy.total, policy.single * count)
        request = json.loads(row["snapshot_json"]).get("request", {})
        if scan and row["status"] in (
            "queued",
            "uploading",
            "retry_wait",
            "submitting",
        ):
            for a in [
                *request.get("references", []),
                *([request["overlay"][1]] if request.get("overlay") else []),
            ]:
                if a.get("byte_size") is not None:
                    from .snapshots import path_for

                    p = path_for(self.root, row["task_id"], a["identity"])
                    if not p.exists() or p.stat().st_size != a["byte_size"]:
                        needed += a["byte_size"]
        for index in set(registered):
            if 0 <= index < count:
                needed -= policy.single
        staging = self.root / "staging"
        if (
            scan
            and staging.is_dir()
            and not staging.is_symlink()
            and not staging.is_junction()
        ):
            for i in set(range(count)) - registered.keys():
                paths = staging.glob(f"{row['task_id']}.{i}.*.partial")
                try:
                    needed -= max(
                        (
                            min(policy.single, p.stat().st_size)
                            for p in paths
                            if p.is_file() and not p.is_symlink()
                        ),
                        default=0,
                    )
                except OSError:
                    pass
        return max(0, needed)

    def admit(self, records):
        required = used = 0
        for row, registered, new in records:
            n = self.outstanding(row, registered)
            if new:
                required += n
            else:
                used += n
        if required:
            available = self.available() - used
            if required > available:
                raise Limit("INSUFFICIENT_DISK_SPACE", required, available)
