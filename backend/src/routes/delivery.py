from fastapi import APIRouter, Depends, HTTPException

from src.repositories import changes as change_repo
from src.schemas.retrieval import ContractVersion
from src.security.access import actor
from src.services.delivery import lookup


router = APIRouter(prefix="/api/delivery", tags=["delivery"])


@router.post("/query", dependencies=[Depends(actor)])
def query(body: ContractVersion):
    """按分切序位、卷号排序，从当前生效索引取交货箔卷。"""
    if body.tick_from > body.tick_through:
        raise HTTPException(422, "起始分切序位不能晚于结束序位")
    return lookup(body)


@router.get("/index", dependencies=[Depends(actor)])
def bound_index():
    return {"legacy": "idx_lookup", "binding": change_repo.active_binding()}
