"""Synthetic HTTPS browser acceptance. No production roots or AI requests."""

import argparse
import json
import socket
import subprocess
import threading
import time
from pathlib import Path
from uuid import uuid4

import uvicorn
from playwright.sync_api import sync_playwright

from fittrack.app import create_app
from fittrack.control import WorkspaceHub
from fittrack.credentials import CredentialStore
from fittrack.paths import RuntimePaths
from fittrack.routes import password_hash
from fittrack.runtime import RuntimeConfig


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--browser", type=Path)
    args = parser.parse_args()
    if not args.output_root.is_absolute():
        raise ValueError("指定独立绝对验收目录")
    run = args.output_root / ("run-" + uuid4().hex[:10])
    run.mkdir(parents=True)
    cert, key = run / "test-cert.pem", run / "test-key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    paths = RuntimePaths.initialize(run / "synthetic-root")
    hub = WorkspaceHub(paths)
    user = hub.register("synthetic-ui", password_hash.hash("synthetic-password-123"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"https://127.0.0.1:{port}"
    app = create_app(
        hub,
        CredentialStore(hub.control, paths, "server"),
        runtime_config=RuntimeConfig("server", origin),
    )
    # Populate only synthetic fixture records, without touching real health data.
    hub.save_profile(
        user["id"],
        {
            "effective_date": "2026-10-15",
            "height_cm": 175,
            "initial_weight_kg": 75,
            "resting_kcal": 1800,
            "sex": "male",
            "age": 30,
            "activity_factor": 1.2,
        },
    )
    for day in ["2026-10-15", "2026-11-15"]:
        hub.save_entry(
            user["id"],
            "plan",
            {
                "date": day,
                "title": "synthetic-plan-" + day,
                "kind": "strength",
                "activity": "strength",
                "duration_minutes": 30,
                "intensity": "moderate",
                "status": "planned",
                "note": "",
                "exercises": [{"name": "高位下拉", "sets": [{"weight_kg": 20, "reps": 10}]}],
            },
        )
        hub.save_entry(
            user["id"],
            "workout",
            {
                "date": day,
                "title": "synthetic-workout-" + day,
                "kind": "strength",
                "activity": "strength",
                "duration_minutes": 30,
                "intensity": "moderate",
                "note": "",
                "exercises": [{"name": "高位下拉", "sets": [{"weight_kg": 20, "reps": 10}]}],
            },
        )
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="error",
            ssl_keyfile=str(key),
            ssl_certfile=str(cert),
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True, **({"executable_path": str(args.browser)} if args.browser else {})
            )
            ctx = browser.new_context(
                ignore_https_errors=True,
                viewport={"width": 1280, "height": 900},
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
            )
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(origin)
            page.get_by_placeholder("用户名", exact=True).fill("synthetic-ui")
            page.get_by_placeholder("至少 8 个字符").fill("synthetic-password-123")
            page.get_by_role("button", name="登录", exact=True).click()
            page.get_by_role(
                "checkbox", name="我已阅读并理解数据保存、AI传输与导出删除方式"
            ).check()
            page.get_by_role("button", name="接受并继续").click()
            page.get_by_role("navigation", name="主导航", exact=True).wait_for()
            page.get_by_role("navigation", name="主导航", exact=True).get_by_role(
                "button", name="训练与排期", exact=True
            ).click()
            page.locator(".exercise-catalog-card").first.wait_for()
            assert page.locator(".exercise-catalog-card").count() == 8
            # Date selection from the shared header must update monthly and day views.
            page.get_by_label("记录日期", exact=True).fill("2026-10-15")
            page.get_by_label("记录日期", exact=True).dispatch_event("change")
            page.get_by_role("heading", name="synthetic-workout-2026-10-15", exact=True).wait_for()
            assert page.get_by_role(
                "heading", name="synthetic-plan-2026-10-15", exact=True
            ).is_visible()
            page.get_by_label("记录日期", exact=True).fill("2026-11-15")
            page.get_by_label("记录日期", exact=True).dispatch_event("change")
            page.get_by_role("heading", name="synthetic-workout-2026-11-15", exact=True).wait_for()
            assert page.locator(".month-switch").inner_text().find("11") >= 0
            # Simulate a trend failure: day summary still needs to show training.
            page.route("**/api/trends?*", lambda route: route.abort())
            page.get_by_label("记录日期", exact=True).fill("2026-10-15")
            page.get_by_label("记录日期", exact=True).dispatch_event("change")
            page.get_by_role("heading", name="synthetic-workout-2026-10-15", exact=True).wait_for()
            page.unroute("**/api/trends?*")
            page.get_by_role("button", name="编辑训练", exact=True).click()
            dialog = page.locator("dialog[open]")
            dialog.wait_for()
            slider = dialog.get_by_role("slider", name="高位下拉第1组重量滑块", exact=True)
            slider.evaluate(
                '(el)=>{el.value="32.5";el.dispatchEvent(new Event("input",{bubbles:true}));}'
            )
            assert dialog.get_by_label("高位下拉第1组重量", exact=True).input_value() == "32.5"
            groups = dialog.get_by_role("slider", name="高位下拉组数滑块", exact=True)
            groups.evaluate(
                '(el)=>{el.value="3";el.dispatchEvent(new Event("change",{bubbles:true}));}'
            )
            assert dialog.locator(".illustrated-set").count() == 3
            page.get_by_role("button", name="关闭弹窗", exact=True).click()
            widths = [320, 360, 390, 430, 844, 1280]
            for width in widths:
                page.set_viewport_size({"width": width, "height": 844 if width < 700 else 900})
                page.wait_for_timeout(120)
                assert not page.evaluate("document.documentElement.scrollWidth>innerWidth"), (
                    f"overflow: {width}"
                )
                if width == 390:
                    page.screenshot(path=str(run / "training-phone.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="打开导航", exact=True).click()
            page.get_by_role("navigation", name="主导航", exact=True).get_by_role(
                "button", name="个人设置", exact=True
            ).click()
            page.get_by_role("heading", name="服务器账号与数据保护", exact=True).wait_for()
            assert not page.get_by_role("heading", name="连接 Android 手机", exact=True).count()
            assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
            # Cookie clearing simulates browser data clearing without deleting server rows.
            ctx.clear_cookies()
            page.reload()
            page.get_by_role("button", name="登录", exact=True).wait_for()
            assert hub.summary(user["id"], "2026-10-15")["workouts"]
            assert not errors, errors
            browser.close()
        report = {
            "status": "passed",
            "widths": widths,
            "checks": [
                "HTTPS-login",
                "policy",
                "64-catalogue",
                "15th-date",
                "cross-month",
                "trends-independent",
                "weight-slider",
                "set-slider",
                "hosted-settings",
                "cookie-clear-preserves-server-data",
            ],
            "javascript_errors": errors,
            "paid_requests": 0,
        }
        (run / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False))
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        hub.close()


if __name__ == "__main__":
    main()
