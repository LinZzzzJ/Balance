"""Offline multi-user hosted acceptance. Every root and identity is synthetic."""

import socket
import time

import pytest
from fastapi.testclient import TestClient

from conftest import FakeAI, profile, meal, picture
from fittrack.app import create_app
from fittrack.control import WorkspaceHub
from fittrack.credentials import CredentialStore
from fittrack.hosted import POLICY_VERSION
from fittrack.paths import RuntimePaths
from fittrack.routes import password_hash
from fittrack.runtime import RuntimeConfig
from fittrack.server_backup import snapshot


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    paths = RuntimePaths.initialize(tmp_path / "hosted-root")
    hub = WorkspaceHub(paths)
    admin = hub.register("admin-test", password_hash.hash("synthetic-password"))
    config = RuntimeConfig("server", "https://fitness.example")
    vault = CredentialStore(hub.control, paths, "server")
    # No DNS/paid traffic in acceptance. Production connector is tested separately.
    monkeypatch.setattr("fittrack.outbound.public_addresses", lambda *args: ["8.8.8.8"])
    app = create_app(hub, vault, runtime_config=config, ai=FakeAI())
    with TestClient(app, base_url="https://fitness.example") as client:
        assert (
            client.post(
                "/api/auth/login", json={"username": "admin-test", "password": "synthetic-password"}
            ).status_code
            == 200
        )
        assert (
            client.post("/api/account/accept", json={"version": POLICY_VERSION}).status_code == 200
        )
        yield client, app, hub, admin
    hub.close()


def invite_user(client, name="member-test"):
    invitation = client.post("/api/admin/invitations").json()["invitation"]
    response = client.post(
        "/api/auth/invitation",
        json={
            "username": name,
            "password": "synthetic-password",
            "invitation": invitation,
            "policy_version": POLICY_VERSION,
        },
    )
    assert response.status_code == 201, response.text
    return response.json(), invitation


def test_invitation_privacy_and_one_time_recovery(hosted):
    client, app, hub, admin = hosted
    user, invitation = invite_user(client)
    assert not user["is_admin"]
    assert (
        client.post(
            "/api/auth/invitation",
            json={
                "username": "third-test",
                "password": "synthetic-password",
                "invitation": invitation,
                "policy_version": POLICY_VERSION,
            },
        ).status_code
        == 403
    )
    assert client.post("/api/admin/invitations").status_code == 403
    recovery = client.post("/api/account/recovery", json={"password": "synthetic-password"}).json()[
        "recovery_code"
    ]
    assert recovery not in str(hub.control.rows("SELECT * FROM hosted_recovery"))
    assert (
        client.post(
            "/api/auth/recover",
            json={
                "username": "member-test",
                "password": "replacement-password",
                "recovery_code": recovery,
            },
        ).status_code
        == 204
    )
    assert client.get("/api/me").status_code == 401
    assert (
        client.post(
            "/api/auth/recover",
            json={
                "username": "member-test",
                "password": "replacement-password",
                "recovery_code": recovery,
            },
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login", json={"username": "member-test", "password": "replacement-password"}
        ).status_code
        == 200
    )


def test_clear_browser_cookies_does_not_delete_health_and_password_revokes(hosted):
    client, app, hub, admin = hosted
    client.put("/api/profile", json=profile())
    client.post(
        "/api/workouts", json={"date": "2026-10-15", "title": "synthetic", "duration_minutes": 45}
    )
    client.cookies.clear()
    assert client.get("/api/days/2026-10-15").status_code == 401
    client.post(
        "/api/auth/login", json={"username": "admin-test", "password": "synthetic-password"}
    )
    assert len(client.get("/api/days/2026-10-15").json()["workouts"]) == 1
    assert (
        client.post(
            "/api/account/password",
            json={"password": "synthetic-password", "new_password": "new-password-123"},
        ).status_code
        == 204
    )
    assert client.get("/api/me").status_code == 401


def test_ai_consent_idempotency_and_per_account_limit(hosted):
    client, app, hub, admin = hosted
    client.put("/api/settings", json={"api_key": "synthetic-key", "remember": True})
    request = {
        "kind": "meal",
        "date": "2026-10-15",
        "meal_description": "synthetic rice",
        "request_key": "synthetic-ai-request",
    }
    assert client.post("/api/jobs", json=request).status_code == 428
    client.post("/api/account/ai-consent", json={"version": POLICY_VERSION})
    task = client.post("/api/jobs", json=request)
    assert task.status_code == 202, task.text
    for _ in range(100):
        j = client.get("/api/jobs/" + task.json()["id"]).json()
        if j["status"] not in {"queued", "running"}:
            break
        time.sleep(0.01)
    assert j["status"] == "done", j
    assert client.post("/api/jobs", json=request).json()["id"] == task.json()["id"]
    assert (
        hub.control.rows("SELECT count FROM hosted_ai_usage WHERE user_id=?", (admin["id"],))[0][
            "count"
        ]
        == 1
    )
    app.state.runtime.config.ai_daily_limit = 1
    assert (
        client.post(
            "/api/jobs", json=request | {"request_key": "synthetic-next-request"}
        ).status_code
        == 429
    )


def test_user_delete_erases_retired_files_and_reapplies_external_journal(hosted, tmp_path):
    client, app, hub, admin = hosted
    user, _ = invite_user(client)
    uid = user["id"]
    client.put("/api/profile", json=profile())
    client.post("/api/uploads", files={"file": ("synthetic.png", picture(), "image/png")}).json()
    home = hub.for_user(uid).home
    pre = tmp_path / "snapshot-before-delete"
    snapshot(hub, pre)
    response = client.post(
        "/api/account/delete", json={"password": "synthetic-password", "confirmation": "DELETE"}
    )
    assert response.status_code == 204, response.text
    assert not home.exists()
    assert client.get("/api/me").status_code == 401
    assert not hub.control.rows("SELECT 1 FROM users WHERE id=?", (uid,))
    journal = hub.paths.root / "runtime" / "deleted-accounts.json"
    # Reconstruct an old control+health snapshot, then apply the authoritative
    # latest deletion journal before starting a restored HTTP service.
    restored = WorkspaceHub(RuntimePaths.initialize(pre))
    from fittrack.hosted import HostedAccounts

    service = HostedAccounts(restored, app.state.runtime.config)
    service.apply_deletions(journal)
    assert not restored.control.rows("SELECT 1 FROM users WHERE id=?", (uid,))
    restored.close()


def test_backup_snapshot_and_last_admin_protection(hosted, tmp_path):
    client, app, hub, admin = hosted
    assert (
        client.post(
            "/api/account/delete", json={"password": "synthetic-password", "confirmation": "DELETE"}
        ).status_code
        == 409
    )
    stage = tmp_path / "snapshot"
    snapshot(hub, stage)
    assert (stage / "control/accounts.sqlite3").exists()
    assert not (stage / "runtime/service.json").exists()
    assert (stage / "secrets/master.key").exists()
    assert not (stage / "logs").exists()


def test_local_zip_preview_confirm_and_owner_remap(hosted, tmp_path):
    client, app, hub, admin = hosted
    client.put("/api/profile", json=profile())
    client.post("/api/meals", json=meal())
    app.state.storage_ops.backup(admin["id"])
    backup = app.state.storage_ops.backup_path(
        admin["id"], app.state.storage_ops.backups(admin["id"])[0]["id"]
    )
    source = backup.read_bytes()
    user, _ = invite_user(client)
    original = hub.for_user(user["id"]).home
    preview = client.post(
        "/api/backups/import-preview", files={"file": ("synthetic.zip", source, "application/zip")}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["counts"]["entries"] == 1
    assert hub.for_user(user["id"]).home == original
    task = client.post("/api/backups/import-confirm", json={"token": preview.json()["token"]})
    assert task.status_code == 202, task.text
    for _ in range(100):
        result = client.get("/api/storage/operations/" + task.json()["id"]).json()
        if result["status"] not in {"queued", "running"}:
            break
        time.sleep(0.01)
    assert result["status"] == "done", result
    assert original.exists()
    assert hub.for_user(user["id"]).home != original
    assert hub.for_user(user["id"]).rows("SELECT user_id FROM entries")[0]["user_id"] == user["id"]
    assert (
        client.post(
            "/api/backups/import-confirm", json={"token": preview.json()["token"]}
        ).status_code
        == 404
    )


def test_stale_edits_return_conflict_without_overwriting(hosted):
    client, app, hub, admin = hosted
    first = client.post(
        "/api/workouts", json={"date": "2026-10-15", "title": "original", "duration_minutes": 45}
    ).json()
    version = client.get("/api/record-versions").json()["/workouts/" + first["id"]]
    assert (
        client.put(
            "/api/workouts/" + first["id"],
            json={"date": "2026-10-15", "title": "changed on other device", "duration_minutes": 45},
        ).status_code
        == 200
    )
    stale = client.put(
        "/api/workouts/" + first["id"],
        headers={"x-fittrack-record-version": version},
        json={"date": "2026-10-15", "title": "stale", "duration_minutes": 45},
    )
    assert stale.status_code == 409
    assert (
        client.get("/api/days/2026-10-15").json()["workouts"][0]["title"]
        == "changed on other device"
    )


def test_outbound_rejects_private_mixed_dns_and_rebinding(monkeypatch):
    from fittrack.outbound import public_addresses, PublicHTTPSConnection

    for ip in ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "fc00::1", "192.168.1.2"]:
        monkeypatch.setattr(
            socket, "getaddrinfo", lambda *a, ip=ip, **k: [(2, 1, 6, "", (ip, 443))]
        )
        with pytest.raises(ValueError):
            public_addresses("provider.example")
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **k: [(2, 1, 6, "", ("8.8.8.8", 443)), (2, 1, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ValueError):
        public_addresses("provider.example")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("8.8.8.8", 443))])
    used = []
    monkeypatch.setattr(
        socket, "create_connection", lambda address, *a, **k: used.append(address) or object()
    )
    PublicHTTPSConnection("provider.example")._new_conn()
    assert used == [("8.8.8.8", 443)]


def test_preview_ownership_expiry_and_failed_validation_preserve_source(hosted):
    from fittrack.paths import write_json

    client, app, hub, admin = hosted
    before = hub.for_user(admin["id"]).home
    corrupt = client.post(
        "/api/backups/import-preview", files={"file": ("bad.zip", b"not a zip", "application/zip")}
    )
    assert corrupt.status_code in {400, 422}, corrupt.text
    assert hub.for_user(admin["id"]).home == before
    token = "f" * 24
    write_json(
        hub.paths.root / "runtime" / f"import-{token}.json",
        {
            "user_id": "0" * 24,
            "expires_at": time.time() + 3600,
            "target": "records/synthetic-staging",
        },
    )
    assert client.post("/api/backups/import-confirm", json={"token": token}).status_code == 404


def test_versions_are_snapshotted_with_day_and_html_is_revalidated(hosted):
    client, app, hub, admin = hosted
    response = client.post(
        "/api/workouts", json={"date": "2026-10-15", "title": "synthetic", "duration_minutes": 30}
    )
    ident = response.json()["id"]
    day = client.get("/api/days/2026-10-15", headers={"x-fittrack-versions": "1"}).json()
    token = day["_record_versions"]["/workouts/" + ident]
    assert (
        client.put(
            "/api/workouts/" + ident,
            json={"date": "2026-10-15", "title": "changed", "duration_minutes": 30},
            headers={"x-fittrack-record-version": token},
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/workouts/" + ident,
            json={"date": "2026-10-15", "title": "stale", "duration_minutes": 30},
            headers={"x-fittrack-record-version": token},
        ).status_code
        == 409
    )
    assert "no-store" in client.get("/api/days/2026-10-15").headers["cache-control"]
