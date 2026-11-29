from fastapi import APIRouter, Depends, HTTPException, Query

from src.repositories import trials as trial_repo
from src.schemas.retrieval import ContractTrial
from src.security.access import Actor, can_write
from src.services.promotion import run_trial


router = APIRouter(prefix="/api/trials", tags=["trials"])


@router.post("", status_code=201)
def create_trial(body: ContractTrial, current: Actor = Depends(can_write)):
    try:
        return run_trial(body, current.email)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.get("", dependencies=[Depends(can_write)])
def list_trials(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": trial_repo.list_trials(limit, offset), "limit": limit, "offset": offset}


@router.get("/{trial_id}", dependencies=[Depends(can_write)])
def read_trial(trial_id: str):
    row = trial_repo.get(trial_id)
    if row is None:
        raise HTTPException(404, "试跑不存在")
    return row
