import os
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth
from . import guard, msgstore
from .db import get_db

router = APIRouter(prefix="/api/personas")


def editable() -> None:
    if os.environ.get("ALLOW_CUSTOM_PERSONAS") != "1":
        raise HTTPException(403, "preferences are locked. refresh your account data to change them")


def public(p: dict) -> dict:
    # A locked persona's prompt is not shown to the client.
    return {"id": p["id"], "name": p["name"], "locked": True} if p["locked"] else p


class PersonaReq(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    personality: str = Field(default="", max_length=2000)
    style: str = Field(default="", max_length=2000)
    boundaries: str = Field(default="", max_length=2000)
    examples: str = Field(default="", max_length=4000)
    appearance: str = Field(default="", max_length=8000)
    brain: str = Field(default="", max_length=8000)


def get_persona(persona_id: str, user_id: str) -> dict:
    with get_db() as db:
        row = db.execute(
            "SELECT id, name, personality, style, boundaries, examples, appearance, brain, preferences, locked FROM personas"
            " WHERE id = ? AND user_id = ?", (persona_id, user_id),
        ).fetchone()
    if not row:
        raise HTTPException(404, "persona not found")
    return dict(row)


@router.get("")
def list_personas(user_id: str = Depends(auth.current_user)):
    with get_db() as db:
        rows = db.execute(
            "SELECT id, name, personality, style, boundaries, examples, appearance, brain, preferences, locked FROM personas"
            " WHERE user_id = ? ORDER BY name", (user_id,),
        ).fetchall()
    return [public(dict(r)) for r in rows]


def _vet(req: PersonaReq) -> None:
    """Persona text goes into her prompt, so it is held to the same attack checks as a chat message."""
    for text in (req.name, req.personality, req.style, req.boundaries, req.examples, req.appearance, req.brain):
        if guard.input_check(text, guard.STRICT):
            raise HTTPException(400, "that text tries to change how the system works, so it can't be used")


@router.post("", status_code=201, dependencies=[Depends(editable)])
def create_persona(req: PersonaReq, user_id: str = Depends(auth.current_user)):
    _vet(req)
    pid = str(uuid.uuid4())
    with get_db() as db:
        db.execute(
            "INSERT INTO personas (id, user_id, name, personality, style, boundaries, examples, appearance, brain)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, user_id, req.name, req.personality, req.style, req.boundaries, req.examples, req.appearance, req.brain),
        )
    return get_persona(pid, user_id)


@router.put("/{persona_id}", dependencies=[Depends(editable)])
def update_persona(persona_id: str, req: PersonaReq, user_id: str = Depends(auth.current_user)):
    get_persona(persona_id, user_id)
    _vet(req)
    with get_db() as db:
        db.execute(
            "UPDATE personas SET name = ?, personality = ?, style = ?, boundaries = ?, examples = ?, appearance = ?, brain = ?"
            " WHERE id = ? AND user_id = ?",
            (req.name, req.personality, req.style, req.boundaries, req.examples, req.appearance, req.brain, persona_id, user_id),
        )
    return get_persona(persona_id, user_id)


@router.delete("/{persona_id}", status_code=204, dependencies=[Depends(editable)])
def delete_persona(persona_id: str, user_id: str = Depends(auth.current_user)):
    msgstore.delete(user_id, persona_id)
    with get_db() as db:
        db.execute("DELETE FROM personas WHERE id = ? AND user_id = ?", (persona_id, user_id))
        for table in ("threads",):
            db.execute(f"DELETE FROM {table} WHERE user_id = ? AND persona_key = ?", (user_id, persona_id))
