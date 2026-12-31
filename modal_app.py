"""Convex Reflex Bridge on Modal: the proven server variant from
monorepo `main-projects/reflex/modal-reflex/modal_app_server.py`
(front door + @app.server + @modal.sessioned + Granian, helpers copied here:
server_entry.py, modal_state.py, frontend_files.py).

    modal deploy modal_app.py
    # visit the front door URL that deploy prints (not the Server URL)

Runtime env (CONVEX_URL, WORKOS_API_KEY, WORKOS_CLIENT_ID, ...) comes from the
Modal secret `convex-reflex`; the Convex backend itself is the same prod
Convex Cloud deployment the Railway deploy targets.
"""

from __future__ import annotations

import subprocess

import modal

APP_NAME = "convex-reflex"

# A session ends this many seconds after its last request. An open websocket counts as a request
# in flight, so a visitor looking at the page keeps their session. A short value lets idle
# containers shut down sooner (a container stays up while any session on it is active).
SESSION_IDLE_SECONDS = 120

# Cost guardrails: the front door is public and each session can start a container, so cap both.
# Raise these deliberately if real traffic needs it.
MAX_SERVER_CONTAINERS = 3
MAX_DOOR_CONTAINERS = 3

SESSION_COOKIE = "rx_door_session"

app = modal.App(APP_NAME)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("curl", "unzip")
    .pip_install("uv")
    .add_local_dir(
        ".",
        remote_path="/app",
        copy=True,
        ignore=[
            "**/.venv",
            "**/.web",
            "**/node_modules",
            "**/__pycache__",
            "**/*.pyc",
            ".git",
            "tests",
            "scripts/*docker*",
            ".context",
        ],
    )
    .run_commands(
        "cd /app && uv export --frozen --no-dev --no-hashes --no-emit-project -o /tmp/req.txt"
        " && uv pip install --system -r /tmp/req.txt",
        "cd /app && reflex init && reflex export --frontend-only",
        "mkdir -p /srv && unzip -q /app/frontend.zip -d /srv && rm /app/frontend.zip",
        "mkdir -p /app/.web/backend",
    )
    .env(
        {
            "REFLEX_ENV": "prod",
            "PYTHONUNBUFFERED": "1",
            # Visitor state is kept in this Modal Dict (see modal_state.py). Unset to use memory.
            "REFLEX_STATE_DICT": "reflex-convex-state",
            "REFLEX_STATE_DEBUG": "1",
        }
    )
)


@app.server(
    image=image,
    port=8000,
    cpu=(1.0, 4.0),
    startup_timeout=180,
    scaledown_window=60,
    exit_grace_period=30,
    max_containers=MAX_SERVER_CONTAINERS,
    secrets=[modal.Secret.from_name("convex-reflex")],
)
@modal.sessioned()
class ReflexServer:
    @modal.enter()
    def startup(self) -> None:
        # One worker on purpose: Reflex keeps per-visitor state in process memory
        # and only supports several workers with Redis.
        subprocess.Popen(
            [
                "granian",
                "--interface", "asgi",
                "--factory", "server_entry:create_app",
                "--host", "0.0.0.0",
                "--port", "8000",
                "--workers", "1",
                "--ws",
            ],
            cwd="/app",
        )


door_image = modal.Image.debian_slim(python_version="3.12").pip_install("starlette", "httpx")


@app.function(image=door_image, max_containers=MAX_DOOR_CONTAINERS)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def front_door():
    """Public entry point: reuse the visitor's live session, or start one, then redirect.

    The session token is kept in a cookie on the front door's own host, so a refresh or a return
    visit does not start another session. The token is checked against the Server first, because
    sessions expire on their own.
    """
    import httpx
    from starlette.applications import Starlette
    from starlette.responses import RedirectResponse
    from starlette.routing import Route

    async def session_is_alive(server_url: str, token: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                reply = await client.get(
                    f"{server_url.rstrip('/')}/ping",
                    headers={"Modal-Authorization": f"Bearer {token}"},
                )
            return reply.status_code == 200
        except httpx.HTTPError:
            return False

    async def enter(request):
        server = modal.Server.from_name(APP_NAME, "ReflexServer")
        url = (await server.get_url.aio()).rstrip("/")
        token = request.cookies.get(SESSION_COOKIE)
        if token and not await session_is_alive(url, token):
            token = None
        if not token:
            creds = await server.sessions.start.aio(idle_timeout=SESSION_IDLE_SECONDS)
            token = creds.token
        response = RedirectResponse(
            f"{url}{request.url.path}?modal_session_token={token}", status_code=307
        )
        response.set_cookie(
            SESSION_COOKIE, token, max_age=SESSION_IDLE_SECONDS,
            httponly=True, secure=True, samesite="lax",
        )
        return response

    return Starlette(routes=[Route("/{path:path}", enter), Route("/", enter)])
