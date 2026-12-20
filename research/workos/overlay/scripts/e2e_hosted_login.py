import os, uuid, sys
sys.path.insert(0, os.getcwd())
from web.auth import _client
from workos.user_management import PasswordPlaintext
from playwright.sync_api import sync_playwright
um=_client().user_management; pw="Live-test-pw-9f3k2-xyz"
u=um.create_user(email=f"hosted-{uuid.uuid4().hex[:6]}@bristol-live-test.dev",password=PasswordPlaintext(password=pw),first_name="Hosted",last_name="Login",email_verified=True)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        pg=b.new_page(); pg.goto("http://localhost:8000/auth/login"); pg.wait_for_timeout(4000)
        print("URL1:", pg.url[:90]); print("TEXT:", pg.inner_text("body").replace("\n"," | ")[:200])
        pg.fill('input[name="email"]', u.email); pg.keyboard.press("Enter"); pg.wait_for_timeout(3000)
        pg.fill('input[name="password"]', pw); pg.keyboard.press("Enter"); pg.wait_for_timeout(6000)
        print("URL2:", pg.url[:90])
        try:
            pg.wait_for_selector("#who", timeout=15000); print("PAGE:", pg.inner_text("main").replace("\n"," | "))
        except Exception as e: print("NO #who", pg.inner_text("body").replace("\n"," | ")[:300])
        pg.screenshot(path="e2e-workos-hosted-login.png")
finally:
    um.delete_user(u.id)
