import json
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select

from src.config import DEMO_PASSWORD, PROJECT
from src.constants import Role
from src.database import engine
from src.domain.fixtures import CONTRACT_SAMPLE, ROLL_COUNT, SAMPLE
from src.domain.inputs import Payload
from src.domain.rolls import manufacture
from src.encoding import checksum, new_id, now_ms
from src.models import contract_versions, contracts, foil_rolls, inputs, users
from src.repositories.seed import insert_if_missing
from src.security.passwords import hash_password


def seed() -> dict:
    parsed = Payload.model_validate(SAMPLE).model_dump(mode="json")
    with engine.begin() as connection:
        for role in Role:
            email = f"{role}@demo.local"
            if connection.execute(select(users.c.email).where(users.c.email == email)).first() is None:
                insert_if_missing(connection, users, {
                    "email": email, "role": role, "password_hash": hash_password(DEMO_PASSWORD),
                }, "email")
        demo_id = str(uuid5(NAMESPACE_URL, f"{PROJECT}/demo"))
        insert_if_missing(connection, inputs, {
            "id": demo_id, "label": "交班样本", "owner": "admin@demo.local",
            "checksum": checksum(parsed), "payload": parsed, "is_demo": True, "created_at_ms": now_ms(),
        }, "id")
        rolls = manufacture(ROLL_COUNT)
        if connection.scalar(select(func.count()).select_from(foil_rolls)) == 0:
            stamp = now_ms()
            connection.execute(foil_rolls.insert(), [
                {**roll, "revision": 1, "updated_at_ms": stamp} for roll in rolls
            ])
        # 演示合同只登记一次，重复启动不会新造版本。
        for entry in CONTRACT_SAMPLE:
            if connection.execute(
                select(contracts.c.code).where(contracts.c.code == entry["code"])
            ).first() is None:
                connection.execute(contracts.insert().values(
                    code=entry["code"], latest_version=1,
                ))
                connection.execute(contract_versions.insert().values(
                    id=new_id(), version=1, actor="admin@demo.local", created_at_ms=now_ms(),
                    **entry,
                ))
        return {
            "users": connection.scalar(select(func.count()).select_from(users)),
            "batches": connection.scalar(select(func.count()).select_from(inputs)),
            "rolls": connection.scalar(select(func.count()).select_from(foil_rolls)),
            "contracts": connection.scalar(select(func.count()).select_from(contract_versions)),
            "sample_id": demo_id,
        }


if __name__ == "__main__":
    print(json.dumps(seed(), ensure_ascii=False))
