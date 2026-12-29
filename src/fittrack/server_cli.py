"""Explicit server bootstrap and maintenance; secrets read from terminal/files."""

import argparse
import getpass
import os
from pathlib import Path

from fittrack.paths import RuntimePaths
from fittrack.control import WorkspaceHub
from fittrack.credentials import CredentialStore
from fittrack.runtime import RuntimeConfig
from fittrack.hosted import HostedAccounts
from fittrack.routes import password_hash


def main():
    parser = argparse.ArgumentParser(description="FitTrack hosted administration")
    parser.add_argument("action", choices=["init-admin", "apply-deletions", "backup"])
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password-file", type=Path)
    parser.add_argument("--deletion-journal", type=Path)
    parser.add_argument("--repository", type=Path)
    parser.add_argument("--backup-password-file", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    paths = RuntimePaths.initialize(args.data_root)
    paths.configure_process()
    os.environ["FITTRACK_RESTIC_CACHE"] = str(paths.root / "caches" / "restic")
    from fittrack.config import lock_home

    lock = lock_home(paths.root / "runtime")
    hub = None
    try:
        hub = WorkspaceHub(paths)
        hub.recover_jobs()
        config = RuntimeConfig("server", os.environ.get("FITTRACK_PUBLIC_URL", "https://localhost"))
        service = HostedAccounts(hub, config)
        if args.action == "init-admin":
            if hub.control.rows("SELECT id FROM users WHERE is_admin=1"):
                raise ValueError("管理员已存在，不会覆盖已有账号或密码")
            password = (
                args.password_file.read_text().rstrip("\r\n")
                if args.password_file
                else getpass.getpass("New administrator password: ")
            )
            from fittrack.models import Credentials

            values = Credentials(username=args.username, password=password)
            hub.register(values.username.strip().casefold(), password_hash.hash(values.password))
            CredentialStore(hub.control, paths, "server")
            print("Administrator initialized. Sign in over HTTPS and accept the privacy notice.")
        elif args.action == "apply-deletions":
            if not args.deletion_journal or not args.deletion_journal.is_absolute():
                raise ValueError("请提供当前删除登记的绝对路径，不能仅使用旧备份中的登记")
            service.apply_deletions(args.deletion_journal)
            print("Current deletion journal applied.")
        elif args.action == "backup":
            from fittrack.server_backup import backup

            backup(hub, args.repository, args.backup_password_file)
        elif args.action == "restore":
            raise ValueError("恢复必须使用 server_backup 模块的隔离目标命令，不能覆盖打开的根目录")
    finally:
        if hub:
            hub.close()
        lock.close()


if __name__ == "__main__":
    main()
