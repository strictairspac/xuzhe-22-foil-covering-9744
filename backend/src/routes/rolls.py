from fastapi import APIRouter, Depends, HTTPException

from src.repositories.rolls import correct, register
from src.schemas.retrieval import RollsCorrect, RollsRegister
from src.security.access import Actor, can_write


router = APIRouter(prefix="/api/rolls", tags=["rolls"])


def _fields(row):
    return row.model_dump(exclude_none=True)


@router.post("/register", status_code=201)
def register_rolls(body: RollsRegister, current: Actor = Depends(can_write)):
    try:
        return register([_fields(row) for row in body.rolls], current.email)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/correct")
def correct_rolls(body: RollsCorrect, current: Actor = Depends(can_write)):
    if any(not _fields(row) or set(_fields(row)) == {"roll_id"} for row in body.rolls):
        raise HTTPException(422, "每条更正至少要给出一个字段")
    try:
        return correct([_fields(row) for row in body.rolls], current.email)
    except ValueError as error:
        missing = str(error).startswith("卷号尚未登记")
        raise HTTPException(409 if missing else 422, str(error)) from error
