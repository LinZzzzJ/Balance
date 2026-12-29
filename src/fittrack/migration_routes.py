"""Two-phase health ZIP migration: validate into staging, then explicit switch."""

import json
import time
import zipfile

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import Field

from fittrack.models import Model
from fittrack.paths import write_json
from fittrack.routes import current_user
from fittrack.storage_ops import MAX_ARCHIVE, tree_bytes
from fittrack.store import identifier


class Confirmation(Model):
    token: str = Field(pattern=r"^[a-f0-9]{24}$")


def router():
    api = APIRouter(prefix="/api/backups")

    @api.post("/import-preview")
    async def preview(request: Request, file: UploadFile = File(), user=Depends(current_user)):
        state = request.app.state
        if not hasattr(state, "storage_ops"):
            raise HTTPException(404)
        uid = user["id"]
        hosted = getattr(state, "hosted", None)
        if hosted:
            hosted.require_acceptance(uid)
        token = identifier()
        archive = state.store.paths.root / "tmp" / f"import-{token}.zip"
        try:
            size = 0
            with archive.open("xb") as output:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_ARCHIVE:
                        raise HTTPException(413, "备份超过512MiB限制")
                    output.write(chunk)
            from starlette.concurrency import run_in_threadpool

            def inspect():
                with state.store.maintenance(uid):
                    if hosted:
                        hosted.clean_previews(uid)
                    target, summary = state.storage_ops.prepare_restore(uid, archive)
                    if hosted:
                        try:
                            hosted.ensure_storage(uid, tree_bytes(target))
                        except Exception:
                            import shutil

                            shutil.rmtree(target)
                            raise
                    receipt = {
                        "user_id": uid,
                        "target": target.relative_to(state.store.paths.root).as_posix(),
                        "expires_at": time.time() + 3600,
                        "summary": summary,
                    }
                    write_json(state.store.paths.root / "runtime" / f"import-{token}.json", receipt)
                    return {"token": token, "expires_in": 3600, **summary}

            try:
                return await run_in_threadpool(inspect)
            except zipfile.BadZipFile:
                raise HTTPException(400, "健康ZIP文件已损坏或不是有效ZIP") from None
        finally:
            archive.unlink(missing_ok=True)
            await file.close()

    @api.post("/import-confirm", status_code=202)
    def confirm(body: Confirmation, request: Request, user=Depends(current_user)):
        state = request.app.state
        path = state.store.paths.root / "runtime" / f"import-{body.token}.json"
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(404, "预览不存在或已使用") from None
        uid = user["id"]
        if receipt["user_id"] != uid:
            raise HTTPException(404, "预览不存在或不属于当前账号")
        if receipt["expires_at"] <= time.time():
            raise HTTPException(410, "预览已过期，请重新导入")
        target = state.store.paths.workspace(receipt["target"])

        def work(progress):
            try:
                with state.store.maintenance(uid):
                    # Old staging targets must never overwrite a new user's mapping.
                    hosted = getattr(state, "hosted", None)
                    if hosted:
                        hosted.ensure_storage(uid, tree_bytes(target))
                    result = state.storage_ops._switch(uid, target)
                    path.unlink(missing_ok=True)
                    return result | {"summary": receipt["summary"]}

            except Exception:
                if path.exists():
                    receipt.pop("consuming", None)
                    write_json(path, receipt)
                raise

        with state.store.lock:
            if receipt.get("consuming"):
                raise HTTPException(409, "此预览正在导入")
            receipt["consuming"] = True
            write_json(path, receipt)
            try:
                return state.storage_ops.submit(uid, "import", work)
            except Exception:
                receipt.pop("consuming", None)
                write_json(path, receipt)
                raise

    return api
