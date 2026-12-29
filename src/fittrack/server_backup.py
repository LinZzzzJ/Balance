"""Consistent hosted snapshots to operator-configured encrypted Restic storage."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from fittrack.paths import RuntimePaths, reject_links


def restic(repository, password_file, *args):
    if (
        not repository
        or not Path(repository).is_absolute()
        or not password_file
        or not Path(password_file).is_absolute()
    ):
        raise ValueError("备份仓库和密码文件必须为已配置的绝对路径")
    if not Path(password_file).is_file():
        raise ValueError("备份密码文件不可用")
    cache = os.environ.get("FITTRACK_RESTIC_CACHE")
    if not cache or not Path(cache).is_absolute():
        raise ValueError("请显式配置受控备份缓存目录FITTRACK_RESTIC_CACHE")
    env = {
        **os.environ,
        "RESTIC_REPOSITORY": str(repository),
        "RESTIC_PASSWORD_FILE": str(password_file),
        "RESTIC_CACHE_DIR": cache,
    }
    result = subprocess.run(["restic", *args], env=env, capture_output=True, timeout=1800)
    if result.returncode:
        raise ValueError(
            "加密备份工具执行失败，请检查独立存储、权限和容量；日志未包含密码或健康内容"
        )
    return result.stdout


def snapshot(hub, stage):
    """Freeze owned writes while SQLite backup API and immutable files are copied."""
    with hub.lock, hub.control.lock:
        if hub.frozen or hub.blocked or hub.pending():
            raise ValueError("有任务或迁移进行中，本次备份稍后重试")
        hub.frozen = True
        try:
            reject_links(hub.paths.root)
            stage.mkdir(parents=True)
            paths = [
                hub.paths.root / "fittrack-root.json",
                hub.paths.root / "control",
                hub.paths.root / "secrets",
                hub.paths.root / "records",
                hub.paths.root / "backups",
            ]
            # Include user-migrated workspaces outside records, but not caches,
            # request temp files, cookies or process management credentials.
            for row in hub.control.rows("SELECT path FROM workspaces"):
                paths.append(hub.paths.workspace(row["path"]))
            for row in hub.control.rows("SELECT value FROM metadata WHERE key LIKE 'archives:%'"):
                paths.extend(hub.paths.workspace(rel) for rel in json.loads(row["value"]))
            files = set()
            for path in paths:
                if path.exists():
                    files.update(
                        p for p in path.rglob("*") if p.is_file()
                    ) if path.is_dir() else files.add(path)
            deletion = hub.paths.root / "runtime" / "deleted-accounts.json"
            if deletion.exists():
                files.add(deletion)
            for source in sorted(files):
                if source.name.endswith(("-wal", "-shm")):
                    continue
                target = stage / source.relative_to(hub.paths.root)
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.suffix == ".sqlite3":
                    with (
                        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
                        closing(sqlite3.connect(target)) as dst,
                    ):
                        src.backup(dst)
                        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                            raise ValueError("数据库快照校验失败")
                else:
                    shutil.copyfile(source, target)
        finally:
            hub.frozen = False


def backup(hub, repository, password_file):
    repository = Path(repository) if repository else None
    password_file = Path(password_file) if password_file else None
    if repository and (
        repository.resolve() == hub.paths.root
        or repository.resolve().is_relative_to(hub.paths.root)
    ):
        raise ValueError("运维备份仓库必须位于独立挂载目标，不能放入应用数据根目录")
    stage = hub.paths.root / "tmp" / ("snapshot-" + uuid4().hex)
    try:
        deletion = hub.paths.root / "runtime" / "deleted-accounts.json"
        if not deletion.exists():
            from fittrack.paths import write_json

            write_json(deletion, [])
        snapshot(hub, stage)
        restic(repository, password_file, "backup", "--tag", "fittrack-hosted", str(stage))
        # Replicate the authoritative deletion journal independently of old snapshots.
        journal = hub.paths.root / "runtime" / "deleted-accounts.json"
        if journal.exists():
            restic(repository, password_file, "backup", "--tag", "fittrack-deletions", str(journal))
        restic(
            repository,
            password_file,
            "forget",
            "--tag",
            "fittrack-hosted",
            "--group-by",
            "host,tags",
            "--keep-daily",
            "7",
            "--keep-weekly",
            "4",
            "--prune",
        )
        snapshots = json.loads(
            restic(repository, password_file, "snapshots", "--json", "--tag", "fittrack-hosted")
        )
        from datetime import datetime

        expired = [
            r["id"]
            for r in snapshots
            if datetime.fromisoformat(r["time"].replace("Z", "+00:00")).timestamp()
            < time.time() - 35 * 86400
        ]
        if expired:
            restic(repository, password_file, "forget", *expired, "--prune")
        with hub.control.lock:
            hub.control.set_metadata(
                "backup_status",
                {
                    "status": "ok",
                    "last_success": time.time(),
                    "target": "operator-configured-separate-repository",
                    "restore_test": hub.control.metadata("restore_test", None),
                },
            )
        print(
            "Encrypted snapshot completed. Verify that the configured repository is on an independent device."
        )
    except Exception:
        with hub.control.lock:
            old = hub.control.metadata("backup_status", {})
            hub.control.set_metadata(
                "backup_status",
                old
                | {
                    "status": "failed",
                    "last_attempt": time.time(),
                    "message": "独立备份失败，请检查存储、权限或任务状态",
                },
            )
        raise
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def restore(repository, password_file, snapshot_id, target, current_journal):
    if not target.is_absolute() or target.exists() and any(target.iterdir()):
        raise ValueError("恢复只允许新的绝对空目录，不覆盖当前服务")
    if not current_journal.is_absolute() or not current_journal.is_file():
        raise ValueError("必须提供运营者保管的最新删除登记；不能使用旧快照里的删除登记代替")
    # Restic verifies decrypted chunks. Never execute files from the archive.
    target.mkdir(parents=True, exist_ok=True)
    scratch = target / "restore-tool-cache"
    scratch.mkdir()
    os.environ["FITTRACK_RESTIC_CACHE"] = str(scratch)
    os.environ["TMPDIR"] = str(scratch)
    restic(repository, password_file, "restore", snapshot_id, "--target", str(target))
    markers = list(target.rglob("fittrack-root.json"))
    if len(markers) != 1:
        raise ValueError("恢复内容没有唯一FitTrack根目录")
    from fittrack.control import WorkspaceHub
    from fittrack.hosted import HostedAccounts
    from fittrack.runtime import RuntimeConfig

    paths = RuntimePaths.initialize(markers[0].parent)
    hub = WorkspaceHub(paths)
    try:
        service = HostedAccounts(hub, RuntimeConfig("server", "https://localhost"))
        service.apply_deletions(current_journal)
        from fittrack.storage_ops import verify_store

        for row in hub.control.rows("SELECT id FROM users"):
            verify_store(hub.for_user(row["id"]), row["id"])
        hub.control.set_metadata("restore_test", time.time())
        print(
            "Isolated restore verified; apply the latest deletion journal again before switching production traffic."
        )
    finally:
        hub.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--current-deletion-journal", type=Path, required=True)
    a = parser.parse_args()
    restore(a.repository, a.password_file, a.snapshot, a.target, a.current_deletion_journal)


if __name__ == "__main__":
    main()
