import os
import time
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field

from . import auth, bond, chat, learning, memory, neon_auth, onboarding, personas, smallqwen
from .db import IntegrityError, get_db, init_db

load_dotenv()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    smallqwen.warm()
    yield


app = FastAPI(title="filth-bot", lifespan=lifespan)
app.include_router(chat.router)
app.include_router(personas.router)
app.include_router(memory.router)
app.include_router(onboarding.router)
app.include_router(learning.router)


class SignupReq(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    confirm_18_plus: bool  # user attests they are 18 or older


class LoginReq(BaseModel):
    email: EmailStr
    password: str


class AdultModeReq(BaseModel):
    enabled: bool


def _neon_user(neon_id: str, email: str) -> str:
    """The local row for someone Neon Auth has just authenticated, created on first sight."""
    ts = auth.now().isoformat()
    with get_db() as db:
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, age_confirmed_at, created_at)"
            " VALUES (?, ?, '', ?, ?)", (neon_id, email, ts, ts),
        )
        return db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()["id"]


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(
        auth.COOKIE, token, httponly=True, samesite="lax", secure=os.environ.get("VERCEL") == "1",
        max_age=auth.SESSION_DAYS * 86400, path="/",
    )


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/signup", status_code=201)
def signup(req: SignupReq, resp: Response):
    if not req.confirm_18_plus:
        raise HTTPException(400, "you must confirm you are 18 or older")
    if neon_auth.enabled():
        email = req.email.lower()
        user_id = _neon_user(neon_auth.sign_up(email, req.password), email)
        _set_cookie(resp, auth.create_session(user_id))
        return {"id": user_id}
    user_id = str(uuid.uuid4())
    ts = auth.now().isoformat()
    try:
        with get_db() as db:
            db.execute(
                "INSERT INTO users (id, email, password_hash, age_confirmed_at, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (user_id, req.email.lower(), auth.hash_password(req.password), ts, ts),
            )
    except IntegrityError:
        raise HTTPException(409, "email already registered")
    _set_cookie(resp, auth.create_session(user_id))
    return {"id": user_id}


@app.post("/api/login")
def login(req: LoginReq, resp: Response):
    if neon_auth.enabled():
        email = req.email.lower()
        neon_id = neon_auth.sign_in(email, req.password)
        if not neon_id:
            raise HTTPException(401, "bad credentials")
        user_id = _neon_user(neon_id, email)
        _set_cookie(resp, auth.create_session(user_id))
        return {"id": user_id}
    with get_db() as db:
        row = db.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (req.email.lower(),)
        ).fetchone()
    if not row or not auth.verify_password(req.password, row["password_hash"]):
        raise HTTPException(401, "bad credentials")
    _set_cookie(resp, auth.create_session(row["id"]))
    return {"id": row["id"]}


@app.post("/api/logout", status_code=204)
def logout(resp: Response, session: str | None = Cookie(default=None)):
    if session:
        with get_db() as db:
            db.execute("DELETE FROM sessions WHERE token = ?", (session,))
    resp.delete_cookie(auth.COOKIE, path="/")


@app.get("/api/me")
def me(user_id: str = Depends(auth.current_user)):
    with get_db() as db:
        row = db.execute(
            "SELECT id, email, adult_mode FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return {"id": row["id"], "email": row["email"], "adult_mode": bool(row["adult_mode"]),
            "onboarded": onboarding.is_onboarded(user_id)}


@app.get("/api/account")
def account(persona_id: str = "", year: int = 0, tz: int = 0, user_id: str = Depends(auth.current_user)):
    """The activity grid and how she feels about them. `tz` is the browser's getTimezoneOffset()."""
    this = int(bond.day_of(time.time(), tz)[:4])
    year = year if int(bond.START_DAY[:4]) <= year <= this else this
    return bond.account(user_id, persona_id, year, tz)


@app.post("/api/settings/adult-mode", status_code=204)
def set_adult_mode(req: AdultModeReq, user_id: str = Depends(auth.current_user)):
    with get_db() as db:
        cur = db.execute(
            "UPDATE users SET adult_mode = ? WHERE id = ? AND (adult_locked = 0 OR ? = 0)",
            (int(req.enabled), user_id, int(req.enabled)),
        )
    if not cur.rowcount:
        raise HTTPException(403, "adult mode is locked on this account")
