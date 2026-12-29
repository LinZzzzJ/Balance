"""Invite-only hosted account policy. Auth tables never enter health ZIPs."""

import hashlib
import json
import secrets
import shutil
import time
from pathlib import Path

from fastapi import HTTPException

from fittrack.paths import reject_links, write_json

POLICY_VERSION = "2026-10-25.1"
POLICY = {
    "version": POLICY_VERSION,
    "title": "FitTrack 小范围邀请服务：隐私与使用说明",
    "paragraphs": [
        "健康资料、饮食照片、训练和历史任务保存在本服务服务器。清除浏览器数据不会删除服务器记录；退出后其他人仍可能访问未锁定的设备，请设置系统锁屏。",
        "建议使用昵称。不要上传身份证、银行卡、完整病历、精确住址、他人私人资料或与健康日记无关的文件。照片上传前请检查人脸、证件、位置等无关内容。健康记录本身仍属于需要保护的个人资料。",
        "只有你主动请求 AI 时，本服务才把该功能所需照片、文字或健康摘要和你的 API Key 发给所配置的 AI 提供方。分析结果需人工确认；AI和消耗估算不能用于诊断或保证效果。服务商按其自身条款处理资料。",
        "个人 Key 可按账号加密保存或只用于当前会话，不进入个人健康 ZIP。服务器运维人员控制主机和密钥，技术上可能接触数据；本服务不提供端到端加密承诺。",
        "你可以导出个人健康 ZIP、删除账号及在线资料。已加密的运维备份副本按最长35天轮换到期；恢复备份后会重新应用删除登记。个人导出的文件由你自行保管。",
        "这是小范围邀请试运行。运营者负责访问控制、备份、更新和故障处置，上传提醒不免除运营者的数据保护责任。本服务不替代专业医疗建议。",
    ],
    "ai_scopes": {
        "meal": "本次餐食照片（若有）、餐食描述和补充说明。",
        "goals": "身体资料草稿、目标体重和最近7天相关记录摘要。",
        "cardio_estimate": "本次有氧运动描述、有效体重和静息消耗资料。",
        "feedback": "当天及此前6天记录摘要，以及今天和次日排期。",
        "weekly_review": "所选完整7天已确认饮食、训练、测量和确定性周统计。",
    },
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS hosted_invites(hash TEXT PRIMARY KEY,created_by TEXT NOT NULL,expires_at REAL NOT NULL,used_by TEXT);
CREATE TABLE IF NOT EXISTS hosted_acceptance(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,version TEXT NOT NULL,accepted_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS hosted_recovery(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hosted_ai_usage(user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,day TEXT NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(user_id,day));
CREATE TABLE IF NOT EXISTS hosted_ai_consent(user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,token_hash TEXT NOT NULL,version TEXT NOT NULL,expires_at REAL NOT NULL,PRIMARY KEY(user_id,token_hash));
"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class HostedAccounts:
    def __init__(self, hub, config):
        self.hub, self.control, self.config = hub, hub.control, config
        self.control.db.executescript(SCHEMA)
        self.deletion_file = hub.paths.root / "runtime" / "deleted-accounts.json"
        self.apply_deletions()
        # Reset abandoned confirmations only after checking whether their target
        # is already active. Never let preview cleanup delete an active archive.
        for file in (hub.paths.root / "runtime").glob("import-*.json"):
            info = json.loads(file.read_text(encoding="utf-8"))
            mapped = {r["path"] for r in self.control.rows("SELECT path FROM workspaces")}
            if info["target"] in mapped:
                file.unlink()
            elif info.get("consuming"):
                info.pop("consuming", None)
                write_json(file, info)

    def acceptance(self, uid):
        rows = self.control.rows(
            "SELECT version,accepted_at FROM hosted_acceptance WHERE user_id=?", (uid,)
        )
        return rows[0] if rows else None

    def require_acceptance(self, uid):
        if (self.acceptance(uid) or {}).get("version") != POLICY_VERSION:
            raise HTTPException(428, "请先阅读并接受当前隐私与使用说明")

    def accept(self, uid, version):
        if version != POLICY_VERSION:
            raise ValueError("说明版本已变化，请重新阅读")
        self.control.user(uid)
        with self.control.lock:
            self.control.db.execute(
                "INSERT INTO hosted_acceptance VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET version=excluded.version,accepted_at=excluded.accepted_at",
                (uid, version, time.time()),
            )

    def invite(self, uid):
        if not self.control.user(uid)["is_admin"]:
            raise HTTPException(403, "需要管理员权限")
        token = secrets.token_urlsafe(24)
        with self.control.lock:
            self.control.db.execute(
                "DELETE FROM hosted_invites WHERE expires_at<=? OR used_by IS NOT NULL",
                (time.time(),),
            )
            if len(self.control.rows("SELECT hash FROM hosted_invites")) >= 100:
                raise HTTPException(429, "未兑换邀请过多，请等待过期后再创建")
            self.control.db.execute(
                "INSERT INTO hosted_invites VALUES(?,?,?,NULL)",
                (digest(token), uid, time.time() + 48 * 3600),
            )
        return {"invitation": token, "expires_in": 48 * 3600}

    def register(self, username, password_hash, invitation, policy_version):
        if policy_version != POLICY_VERSION:
            raise ValueError("请接受当前版本隐私说明")
        with self.hub.lock, self.control.lock:
            rows = self.control.rows(
                "SELECT hash FROM hosted_invites WHERE hash=? AND expires_at>? AND used_by IS NULL",
                (digest(invitation), time.time()),
            )
            if not rows:
                raise HTTPException(403, "邀请无效、过期或已使用")
            # Registration, policy acceptance and invite consumption commit
            # together; a crash cannot leave an accepted invite reusable.
            uid = secrets.token_hex(12)
            self.control.db.execute("BEGIN IMMEDIATE")
            try:
                self.control.db.execute(
                    "INSERT INTO users VALUES(?,?,?,?,?)",
                    (uid, username, password_hash, 0, time.time()),
                )
                self.control.db.execute(
                    "UPDATE hosted_invites SET used_by=? WHERE hash=?", (uid, digest(invitation))
                )
                self.control.db.execute(
                    "INSERT INTO hosted_acceptance VALUES(?,?,?)",
                    (uid, policy_version, time.time()),
                )
                self.control.db.execute("COMMIT")
            except Exception:
                self.control.db.execute("ROLLBACK")
                raise
            self.hub.for_user(uid)
            return self.control.user(uid)

    def rotate_recovery(self, uid):
        code = secrets.token_urlsafe(32)
        with self.control.lock:
            self.control.db.execute(
                "INSERT INTO hosted_recovery VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET hash=excluded.hash",
                (uid, digest(code)),
            )
        return code

    def reset_password(self, uid, password_hash):
        with self.control.lock:
            self.control.db.execute(
                "UPDATE users SET password_hash=? WHERE id=?", (password_hash, uid)
            )
            self.control.db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            self.control.db.execute("DELETE FROM hosted_ai_consent WHERE user_id=?", (uid,))

    def recover(self, username, code, password_hash):
        with self.hub.lock, self.control.lock:
            rows = self.control.rows(
                "SELECT u.id,r.hash FROM users u JOIN hosted_recovery r ON u.id=r.user_id WHERE u.username=?",
                (username,),
            )
            if not rows or not secrets.compare_digest(rows[0]["hash"], digest(code)):
                raise HTTPException(401, "账号或恢复码无效")
            uid = rows[0]["id"]
            self.reset_password(uid, password_hash)
            self.control.db.execute("DELETE FROM hosted_recovery WHERE user_id=?", (uid,))
            return uid

    def quota(self, uid):
        from fittrack.storage_ops import tree_bytes

        used = tree_bytes(self.hub.for_user(uid).home)
        # Retired snapshots and personal archives are also charged to the account.
        for rel in self.control.metadata("archives:" + uid, []):
            used += tree_bytes(self.hub.paths.workspace(rel))
        used += tree_bytes(self.hub.paths.root / "backups" / uid)
        return {
            "used_bytes": used,
            "limit_bytes": self.config.account_storage_bytes,
            "ai_daily_limit": self.config.ai_daily_limit,
        }

    def ensure_storage(self, uid, added=0):
        if self.quota(uid)["used_bytes"] + added > self.config.account_storage_bytes:
            raise HTTPException(413, "个人空间不足，请导出并清理资料或联系运营者调整额度")

    def ai_consent(self, uid, token, version):
        self.require_acceptance(uid)
        if version != POLICY_VERSION:
            raise ValueError("AI说明版本无效")
        with self.control.lock:
            self.control.db.execute(
                "DELETE FROM hosted_ai_consent WHERE expires_at<=?", (time.time(),)
            )
            self.control.db.execute(
                "INSERT INTO hosted_ai_consent VALUES(?,?,?,?) ON CONFLICT(user_id,token_hash) DO UPDATE SET version=excluded.version,expires_at=excluded.expires_at",
                (uid, digest(token), version, time.time() + 3600),
            )

    def check_ai(self, uid, token):
        self.require_acceptance(uid)
        if not self.control.rows(
            "SELECT 1 FROM hosted_ai_consent WHERE user_id=? AND token_hash=? AND version=? AND expires_at>?",
            (uid, digest(token), POLICY_VERSION, time.time()),
        ):
            raise HTTPException(428, "请确认本次 AI 功能的数据发送范围")
        if self.hub.pending(uid):
            raise HTTPException(429, "请等待当前 AI 任务结束")
        if self.hub.pending() >= 2:
            raise HTTPException(429, "服务当前已有两项 AI 任务，请稍后再试")
        from fittrack.calculations import today

        rows = self.control.rows(
            "SELECT count FROM hosted_ai_usage WHERE user_id=? AND day=?", (uid, today())
        )
        if rows and rows[0]["count"] >= self.config.ai_daily_limit:
            raise HTTPException(429, "今日 AI 请求额度已用完")

    def count_ai(self, uid):
        from fittrack.calculations import today

        with self.control.lock:
            self.control.db.execute(
                "INSERT INTO hosted_ai_usage VALUES(?,?,1) ON CONFLICT(user_id,day) DO UPDATE SET count=count+1",
                (uid, today()),
            )

    def delete_account(self, uid):
        with self.hub.lock:
            self.hub.assert_writable(uid)
            if self.hub.pending(uid):
                raise HTTPException(409, "请等待当前 AI 任务结束后再删除账号")
            user = self.control.user(uid)
            if (
                user["is_admin"]
                and len(self.control.rows("SELECT id FROM users WHERE is_admin=1")) <= 1
            ):
                raise HTTPException(
                    409, "最后一个管理员不能在线删除，请先创建另一管理员或按部署文档关闭服务"
                )
            mapped = self.control.rows("SELECT path FROM workspaces WHERE user_id=?", (uid,))
            paths = [r["path"] for r in mapped] + self.control.metadata("archives:" + uid, [])
            journal = (
                json.loads(self.deletion_file.read_text(encoding="utf-8"))
                if self.deletion_file.exists()
                else []
            )
            if not any(r["user_id"] == uid for r in journal):
                journal.append({"user_id": uid, "paths": paths, "deleted_at": time.time()})
                write_json(self.deletion_file, journal)
            self._erase(uid, paths)

    def _erase(self, uid, paths):
        # Revoke before deleting files. A failed disk removal remains in the
        # tombstone journal and is retried before the next server startup.
        with self.hub.lock, self.control.lock:
            self.hub.blocked.add(uid)
            store = self.hub._stores.pop(uid, None)
            if store:
                store.close()
            self.control.db.execute("BEGIN IMMEDIATE")
            try:
                for table in [
                    "sessions",
                    "mobile_pairings",
                    "mobile_devices",
                    "ai",
                    "workspaces",
                    "hosted_acceptance",
                    "hosted_recovery",
                    "hosted_ai_usage",
                    "hosted_ai_consent",
                ]:
                    self.control.db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
                self.control.db.execute(
                    "DELETE FROM hosted_invites WHERE created_by=? OR used_by=?", (uid, uid)
                )
                self.control.db.execute(
                    "DELETE FROM metadata WHERE key IN (?,?)", ("archives:" + uid, "legacy:" + uid)
                )
                self.control.db.execute("DELETE FROM users WHERE id=?", (uid,))
                self.control.db.execute("COMMIT")
            except Exception:
                self.control.db.execute("ROLLBACK")
                raise
            for rel in paths:
                path = self.hub.paths.workspace(rel)
                if path.exists():
                    if any(
                        self.hub.paths.workspace(r["path"]) == path
                        for r in self.control.rows("SELECT path FROM workspaces")
                    ):
                        raise ValueError("删除目录与其他账号工作区重叠")
                    reject_links(path)
                    shutil.rmtree(path)
            backup = self.hub.paths.root / "backups" / uid
            if backup.exists():
                reject_links(backup)
                shutil.rmtree(backup)
            for receipt in (self.hub.paths.root / "runtime").glob("import-*.json"):
                info = json.loads(receipt.read_text(encoding="utf-8"))
                if info.get("user_id") == uid:
                    target = self.hub.paths.workspace(info["target"])
                    if target.exists():
                        reject_links(target)
                        shutil.rmtree(target)
                    receipt.unlink()
            operations = self.hub.paths.root / "runtime" / "operations"
            if operations.exists():
                for file in operations.glob("*.json"):
                    if json.loads(file.read_text(encoding="utf-8")).get("user_id") == uid:
                        file.unlink()

            self.hub.blocked.discard(uid)

    def clean_previews(self, uid=None):
        with self.hub.lock:
            for file in (self.hub.paths.root / "runtime").glob("import-*.json"):
                info = json.loads(file.read_text(encoding="utf-8"))
                if info.get("consuming"):
                    continue
                if info["expires_at"] < time.time() or uid == info["user_id"]:
                    target = self.hub.paths.workspace(info["target"])
                    mapped = {r["path"] for r in self.control.rows("SELECT path FROM workspaces")}
                    retired = set()
                    for row in self.control.rows(
                        "SELECT value FROM metadata WHERE key LIKE 'archives:%'"
                    ):
                        retired.update(json.loads(row["value"]))
                    if target.exists() and info["target"] not in mapped | retired:
                        reject_links(target)
                        shutil.rmtree(target)
                    file.unlink(missing_ok=True)

    def apply_deletions(self, external: Path | None = None):
        combined = {}
        for file in [self.deletion_file, external]:
            if file and file.exists():
                for row in json.loads(file.read_text(encoding="utf-8")):
                    uid = row["user_id"]
                    if len(uid) != 24 or any(c not in "0123456789abcdef" for c in uid):
                        raise ValueError("删除登记无效")
                    combined[uid] = row
        if combined:
            write_json(self.deletion_file, list(combined.values()))
            for uid, row in combined.items():
                self._erase(uid, row["paths"])
