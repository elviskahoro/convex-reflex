import os, subprocess, sys, uuid
sys.path.insert(0,"/tmp/out-workos")
from web.auth import _client
from workos.user_management import PasswordPlaintext
from playwright.sync_api import sync_playwright
H="reflex-workos-auth--isabelmay.rwx.run"
r=subprocess.run(["curl","-s","-i","-X","POST","-H",f"X-RWX-Access-Token: {os.environ['RWX_ACCESS_TOKEN']}",f"https://{H}/.rwx/auth/session"],capture_output=True,text=True).stdout
val=[l.split(":",1)[1].strip().split(";")[0].split("=",1)[1] for l in r.splitlines() if l.lower().startswith("set-cookie")][0]
um=_client().user_management; pw="Live-test-pw-9f3k2-xyz"
u=um.create_user(email=f"lo-{uuid.uuid4().hex[:6]}@bristol-live-test.dev",password=PasswordPlaintext(password=pw),first_name="Log",last_name="Out",email_verified=True)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        ctx=b.new_context(); ctx.add_cookies([{"name":"__Host-rwx-preview-access","value":val,"url":f"https://{H}/"}])
        pg=ctx.new_page(); pg.goto(f"https://{H}/auth/login"); pg.wait_for_timeout(4000)
        pg.fill('input[name="email"]',u.email); pg.keyboard.press("Enter"); pg.wait_for_timeout(3000)
        pg.fill('input[name="password"]',pw); pg.keyboard.press("Enter"); pg.wait_for_selector("#who",timeout=25000)
        print("signed in:", pg.inner_text("#who"))
        pg.get_by_text("Sign out").click(); pg.wait_for_timeout(6000)
        print("after logout URL:", pg.url[:80]); print("BODY:", pg.inner_text("body").replace("\n"," | ")[:120])
        pg.goto(f"https://{H}/auth/login"); pg.wait_for_timeout(5000)
        print("login again lands on:", pg.url[:70]); print("TEXT:", pg.inner_text("body").replace("\n"," | ")[:100])
finally:
    um.delete_user(u.id)
