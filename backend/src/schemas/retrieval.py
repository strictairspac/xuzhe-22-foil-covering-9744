from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domain.inputs import Code


RollId = Annotated[int, Field(ge=1, le=10_000_000)]


class RollRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    roll_id: RollId
    machine: int = Field(ge=1, le=8)
    grade: int = Field(ge=1, le=5)
    cut_tick: int = Field(ge=0, le=5000)
    width_mm: int = Field(ge=1, le=5000)


class RollCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    roll_id: RollId
    machine: int | None = Field(default=None, ge=1, le=8)
    grade: int | None = Field(default=None, ge=1, le=5)
    cut_tick: int | None = Field(default=None, ge=0, le=5000)
    width_mm: int | None = Field(default=None, ge=1, le=5000)


class RollsRegister(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rolls: list[RollRecord] = Field(min_length=1, max_length=5000)


class RollsCorrect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rolls: list[RollCorrection] = Field(min_length=1, max_length=5000)


class ContractVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    code: Code
    machine: int = Field(ge=1, le=8)
    grade: int = Field(ge=1, le=5)
    tick_from: int = Field(ge=0, le=5000)
    tick_through: int = Field(ge=0, le=5000)
    take: int = Field(ge=1, le=80)


class ContractTrial(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=100)
    candidate: Literal["idx_cover"] | None = None
    contracts: list[Code] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def distinct_codes(self):
        if len(set(self.contracts)) != len(self.contracts):
            raise ValueError("试跑合同编号必须唯一")
        return self


class ChangeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["idx_cover"]
    trial_id: str = Field(min_length=36, max_length=36)


class ChangeVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trial_id: str = Field(min_length=36, max_length=36)
