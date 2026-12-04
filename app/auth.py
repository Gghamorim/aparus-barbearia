
import hashlib
import hmac
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/panel")
COOKIE = "papitp_session"
SESSION_SECONDS = 8 * 60 * 60
ADMIN = "ADMINISTRADOR"
BARBER = "BARBEIRO"


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024**2)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{derive(password, salt).hex()}"


def verify_password(password, encoded):
    salt, expected = encoded.split(":")
    return hmac.compare_digest(derive(password, bytes.fromhex(salt)).hex(), expected)


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(request: Request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        raise HTTPException(401, "Entre para continuar.")
    with request.app.state.db.connect() as conn:
        user = conn.execute(
            """SELECT a.id, a.name, a.role, s.csrf FROM sessions s JOIN accounts a ON a.id=s.account_id
               WHERE s.token=? AND s.expires>? AND a.active=1""",
            (token_digest(token), int(time.time())),
        ).fetchone()
    if user is None:
        raise HTTPException(401, "Sessão expirada. Entre novamente.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        submitted = request.headers.get("x-csrf-token", "").encode()
        if not hmac.compare_digest(submitted, user["csrf"].encode()):
            raise HTTPException(403, "Solicitação inválida.")
    return dict(user)


def administrator(user=Depends(current_user)):
    if user["role"] != ADMIN:
        raise HTTPException(403, "Acesso reservado à administração.")
    return user


class Credentials(BaseModel):
    login: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=128)


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    db = request.app.state.db
    name = data.login.strip().casefold()
    address = request.client.host if request.client else "unknown"
    scopes = ((f"ip:{address}", 12), (f"login:{name}", 8))
    now = int(time.time())
    with db.connect(write=True) as conn:
        conn.execute("DELETE FROM login_limits WHERE expires<=?", (now,))
        for scope, limit in scopes:
            row = conn.execute("SELECT attempts FROM login_limits WHERE scope=?", (scope,)).fetchone()
            if row and row["attempts"] >= limit:
                raise HTTPException(429, "Muitas tentativas. Tente novamente em alguns minutos.")
        for scope, _ in scopes:
            conn.execute(
                """INSERT INTO login_limits VALUES (?,1,?)
                   ON CONFLICT(scope) DO UPDATE SET attempts=attempts+1""",
                (scope, now + 300),
            )
        account = conn.execute(
            "SELECT * FROM accounts WHERE login=? AND active=1 AND password<>''", (name,)
        ).fetchone()

    dummy = "00" * 16 + ":" + "00" * 64
    valid = verify_password(data.password, account["password"] if account else dummy)
    if not account or not valid:
        raise HTTPException(401, "Login ou senha inválidos.")

    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    with db.connect(write=True) as conn:
        fresh = conn.execute("SELECT password, active FROM accounts WHERE id=?", (account["id"],)).fetchone()
        if not fresh or not fresh["active"] or fresh["password"] != account["password"]:
            raise HTTPException(401, "Login ou senha inválidos.")
        conn.execute("DELETE FROM sessions WHERE expires<=? OR token=?", (
            now, token_digest(request.cookies.get(COOKIE, "")),
        ))
        conn.execute("DELETE FROM login_limits WHERE scope=?", (f"login:{name}",))
        conn.execute("INSERT INTO sessions VALUES (?,?,?,?)", (token_digest(token), account["id"], csrf, now + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.app.state.settings.panel_secure_cookie, samesite="strict")
    return {"name": account["name"], "role": account["role"], "csrf": csrf}


@router.get("/me")
def me(user=Depends(current_user)):
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, user=Depends(current_user)):
    with request.app.state.db.connect(write=True) as conn:
        conn.execute("DELETE FROM sessions WHERE token=?", (token_digest(request.cookies[COOKIE]),))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, secure=request.app.state.settings.panel_secure_cookie, samesite="strict")
    return response
