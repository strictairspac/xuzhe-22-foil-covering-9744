from fastapi import APIRouter, Depends, HTTPException, Query

from src.domain.indexes import CANDIDATES
from src.repositories import changes as change_repo
from src.schemas.retrieval import ChangeCreate, ChangeVerify
from src.security.access import Actor, can_write
from src.services.promotion import activate, record_change, verify_change


router = APIRouter(prefix="/api/changes", tags=["changes"])


@router.get("/candidates", dependencies=[Depends(can_write)])
def candidates():
    return {"legacy": "idx_lookup", "candidates": [
        {"name": name, "columns": list(columns)} for name, columns in CANDIDATES.items()
    ]}


@router.post("", status_code=201)
def create_change(body: ChangeCreate, current: Actor = Depends(can_write)):
    try:
        row, created = record_change(body, current.email)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    return {"created": created, "change": row}


@router.get("", dependencies=[Depends(can_write)])
def list_changes(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": change_repo.list_changes(limit, offset), "limit": limit, "offset": offset}


@router.get("/{change_id}", dependencies=[Depends(can_write)])
def read_change(change_id: str):
    row = change_repo.get(change_id)
    if row is None:
        raise HTTPException(404, "变更单不存在")
    return {**row, "verifications": change_repo.verifications_for(change_id)}


@router.post("/{change_id}/verify")
def verify(change_id: str, body: ChangeVerify, current: Actor = Depends(can_write)):
    try:
        return verify_change(change_id, body.trial_id, current.email)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/{change_id}/activate")
def promote(change_id: str, current: Actor = Depends(can_write)):
    try:
        return activate(change_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except PermissionError as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:  # 建索引或切换失败：旧绑定保留，检索回退旧索引
        raise HTTPException(502, f"索引切换失败，检索继续使用旧索引：{error}") from error
