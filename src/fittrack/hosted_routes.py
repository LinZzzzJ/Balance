"""Hosted-only account, policy, invitation and migration endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field

from fittrack.hosted import POLICY, POLICY_VERSION
from fittrack.models import Credentials, Model
from fittrack.routes import COOKIE, current_user, password_hash
from fittrack.mobile_auth import request_token


class InvitationRegistration(Credentials):
    invitation: str = Field(min_length=20, max_length=100)
    policy_version: str


class Proof(Model):
    password: str = Field(min_length=8, max_length=128)


class PasswordChange(Proof):
    new_password: str = Field(min_length=8, max_length=128)


class Recovery(Credentials):
    recovery_code: str = Field(min_length=20, max_length=100)


class PolicyChoice(Model):
    version: str


class DeleteChoice(Proof):
    confirmation: str


def hosted(request: Request):
    value = getattr(request.app.state, "hosted", None)
    if not value:
        raise HTTPException(404, "当前运行模式不提供服务器账号管理")
    return value


def prove(service, uid, password):
    row = service.control.one("SELECT password_hash FROM users WHERE id=?", (uid,))
    if not password_hash.verify(password, row["password_hash"]):
        raise HTTPException(401, "密码不正确")


def router():
    api = APIRouter(prefix="/api")

    @api.get("/public/config")
    def config(request: Request):
        service = getattr(request.app.state, "hosted", None)
        return {
            "mode": "server" if service else "local",
            "invitation_required": bool(service),
            "policy": POLICY if service else None,
            "public_registration": bool(service and service.config.allow_registration),
        }

    @api.post("/auth/invitation", status_code=201)
    def invitation(body: InvitationRegistration, request: Request, response: Response):
        service = hosted(request)
        request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")
        name = body.username.strip().casefold()
        if len(name) < 2:
            raise ValueError("用户名至少两个字符")
        user = service.register(
            name, password_hash.hash(body.password), body.invitation, body.policy_version
        )
        response.set_cookie(
            COOKIE,
            service.hub.session(user["id"]),
            max_age=14 * 86400,
            httponly=True,
            secure=True,
            samesite="strict",
            path="/",
        )
        return user

    @api.post("/auth/recover", status_code=204)
    def recover(body: Recovery, request: Request):
        service = hosted(request)
        request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")
        uid = service.recover(
            body.username.strip().casefold(), body.recovery_code, password_hash.hash(body.password)
        )
        request.app.state.settings.logout_all(uid)

    @api.get("/account")
    def account(request: Request, user=Depends(current_user)):
        service = hosted(request)
        return {
            "user": user,
            "acceptance": service.acceptance(user["id"]),
            "policy": POLICY,
            "quota": service.quota(user["id"]),
            "backup": service.control.metadata(
                "backup_status", {"status": "not_configured", "message": "尚未配置独立备份目标"}
            ),
        }

    @api.post("/account/accept")
    def accept(body: PolicyChoice, request: Request, user=Depends(current_user)):
        service = hosted(request)
        service.accept(user["id"], body.version)
        return {"version": POLICY_VERSION}

    @api.post("/account/ai-consent")
    def consent(body: PolicyChoice, request: Request, user=Depends(current_user)):
        service = hosted(request)
        service.ai_consent(user["id"], request_token(request), body.version)
        return {"expires_in": 3600}

    @api.post("/account/password", status_code=204)
    def password(
        body: PasswordChange, request: Request, response: Response, user=Depends(current_user)
    ):
        service = hosted(request)
        request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")
        prove(service, user["id"], body.password)
        service.reset_password(user["id"], password_hash.hash(body.new_password))
        request.app.state.settings.logout_all(user["id"])
        response.delete_cookie(COOKIE, path="/")

    @api.post("/account/recovery")
    def recovery(body: Proof, request: Request, user=Depends(current_user)):
        service = hosted(request)
        request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")
        prove(service, user["id"], body.password)
        return {"recovery_code": service.rotate_recovery(user["id"])}

    @api.post("/account/logout-all", status_code=204)
    def logout_all(body: Proof, request: Request, response: Response, user=Depends(current_user)):
        service = hosted(request)
        request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")
        prove(service, user["id"], body.password)
        with service.control.lock:
            service.control.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        request.app.state.settings.logout_all(user["id"])
        response.delete_cookie(COOKIE, path="/")

    @api.post("/account/delete", status_code=204)
    def delete(
        body: DeleteChoice, request: Request, response: Response, user=Depends(current_user)
    ):
        service = hosted(request)
        request.app.state.auth_limiter.check(request.client.host if request.client else "unknown")
        prove(service, user["id"], body.password)
        if body.confirmation != "DELETE":
            raise ValueError("请填写DELETE确认删除")
        with service.hub.lock:
            if request.app.state.storage_ops._active:
                raise HTTPException(409, "请等待存储操作完成")
            request.app.state.settings.logout_all(user["id"])
            service.delete_account(user["id"])
        response.delete_cookie(COOKIE, path="/")
        request.app.state.bus.publish(user["id"], None)

    @api.post("/admin/invitations")
    def create_invitation(request: Request, user=Depends(current_user)):
        service = hosted(request)
        service.require_acceptance(user["id"])
        return service.invite(user["id"])

    @api.get("/health")
    def health(request: Request):
        # No root paths, usernames, quotas or runtime credentials in probes.
        return {"status": "ok", "service": "fittrack"}

    return api
