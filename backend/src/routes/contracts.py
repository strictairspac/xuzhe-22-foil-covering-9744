from fastapi import APIRouter, Depends, HTTPException

from src.repositories.contracts import version as save_version
from src.repositories.changes import invalidate_trials_for
from src.schemas.retrieval import ContractVersion
from src.security.access import Actor, can_write


router = APIRouter(prefix="/api/contracts", tags=["contracts"])


@router.post("", status_code=201)
def version_contract(body: ContractVersion, current: Actor = Depends(can_write)):
    if body.tick_from > body.tick_through:
        raise HTTPException(422, "起始分切序位不能晚于结束序位")
    row, previous = save_version(body, current.email)
    # 同一编号出了新版：旧版本上的试跑与核对结论作废。
    invalidated = invalidate_trials_for([body.code]) if previous is not None else []
    return {**row, "superseded_version": previous, "invalidated_trials": invalidated}
