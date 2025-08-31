from typing import Optional

from authlib.integrations.starlette_client import OAuth
from fastapi import FastAPI, HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse

from cache import GameContextDb

app = FastAPI(title="Synonyms Game", root_path='/syn')  # game-mode
oauth = OAuth()
db: Optional[GameContextDb] = None


@app.get("/login/google")
async def login_google(request: Request):
    next_url = request.query_params.get("next") or "/"
    request.session["oauth_next"] = next_url

    redirect_uri = str(request.url_for("auth_google"))
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if proto == "https":
        redirect_uri = redirect_uri.replace("http://", "https://")

    return await oauth.google.authorize_redirect(request, redirect_uri)


@app.get("/auth/google")
async def auth_google(request: Request):
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get("userinfo") or {}
    if not userinfo:
        raise HTTPException(status_code=400, detail="Login Google falhou.")

    request.session["user"] = {
        "sub": userinfo.get("sub"),
        "name": userinfo.get("name"),
        "email": userinfo.get("email"),
        "picture": userinfo.get("picture"),
    }

    try:
        if db and userinfo.get("sub"):
            uid = f"google:{userinfo['sub']}"
            await db.redis.hset(f"user:{uid}", mapping={
                "name": userinfo.get("name") or "",
                "picture": userinfo.get("picture") or "",
            })
    except Exception:
        pass

    next_url = request.session.pop("oauth_next", "/syn")
    return HTMLResponse(f"""
      <!doctype html><html><body><script>
        try {{
          if (window.opener && !window.opener.closed) {{
            window.opener.location.replace("{next_url}");
            window.close();
          }} else {{
            window.location.replace("{next_url}");
          }}
        }} catch (e) {{
          window.location.replace("{next_url}");
        }}
      </script></body></html>
    """)


@app.post("/logout")
async def logout(request: Request):
    request.session.pop("user", None)
    return {"status": "ok"}
