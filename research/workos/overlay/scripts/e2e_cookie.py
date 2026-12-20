import os, uuid, sys
sys.path.insert(0, os.getcwd())
from web.auth import _client
from workos.user_management import PasswordPlaintext
from workos.session import seal_session_from_auth_response
from playwright.sync_api import sync_playwright
c=_client(); um=c.user_management
pw="Live-test-pw-9f3k2-xyz"
u=um.create_user(email=f"e2e-{uuid.uuid4().hex[:6]}@bristol-live-test.dev",password=PasswordPlaintext(password=pw),first_name="E2E",last_name="User",email_verified=True)
try:
    a=um.authenticate_with_password(email=u.email,password=pw)
    s=seal_session_from_auth_response(access_token=a.access_token,refresh_token=a.refresh_token,user=a.user.to_dict(),cookie_password=os.environ["WORKOS_COOKIE_PASSWORD"])
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        ctx=b.new_context(); ctx.add_cookies([{"name":"wos-session","value":s,"url":"http://localhost:8000"}])
        pg=ctx.new_page(); pg.goto("http://localhost:8000/account"); pg.wait_for_selector("#who",timeout=20000)
        print("PAGE:", pg.inner_text("main").replace("\n"," | "))
        pg.screenshot(path="e2e-workos-account.png")
        ctx2=b.new_context(); pg2=ctx2.new_page(); pg2.goto("http://localhost:8000/account"); pg2.wait_for_timeout(4000)
        print("ANON:", pg2.inner_text("main").replace("\n"," | "))
finally:
    um.delete_user(u.id)
