"""交货检索与索引切换的端到端行为。"""

import pytest


QUERY = {"code": "F-A", "machine": 1, "grade": 1, "tick_from": 12, "tick_through": 48, "take": 5}


def test_delivery_defaults_to_legacy_index(client, operator):
    body = client.post("/api/delivery/query", headers=operator, json=QUERY).json()
    assert body["index"] == "idx_lookup"
    assert body["covering"] is False
    assert body["ordered_by"] == ["cut_tick", "roll_id"]
    keys = [(row["cut_tick"], row["roll_id"]) for row in body["rolls"]]
    assert keys == sorted(keys)


def test_trial_compares_same_roll_data(client, operator):
    trial = client.post("/api/trials", headers=operator, json={
        "label": "同数据核对", "contracts": ["F-A", "F-B"],
    }).json()
    assert trial["state"] == "verified"
    assert trial["evidence"]["roll_ids_match"] is True
    assert trial["evidence"]["order_match"] is True
    assert trial["evidence"]["covering"] is True
    assert trial["evidence"]["filesort"] is False
    assert trial["roll_count"] > 0
    for contract in trial["evidence"]["contracts"]:
        assert contract["legacy"] == contract["candidate"]


def test_activation_is_idempotent_and_switches_delivery(client, operator):
    before = client.post("/api/delivery/query", headers=operator, json=QUERY).json()
    trial = client.post("/api/trials", headers=operator, json={
        "label": "切换", "contracts": ["F-A"],
    }).json()
    created = client.post("/api/changes", headers=operator, json={
        "target": "idx_cover", "trial_id": trial["id"],
    }).json()
    change_id = created["change"]["id"]
    assert created["created"] is True

    duplicate = client.post("/api/changes", headers=operator, json={
        "target": "idx_cover", "trial_id": trial["id"],
    }).json()
    assert duplicate["created"] is False
    assert duplicate["change"]["id"] == change_id

    first = client.post(f"/api/changes/{change_id}/activate", headers=operator).json()
    assert first["changed"] is True
    client.post(f"/api/changes/{change_id}/activate", headers=operator)
    second = client.post(f"/api/changes/{change_id}/activate", headers=operator).json()
    assert second["changed"] is False

    after = client.post("/api/delivery/query", headers=operator, json=QUERY).json()
    assert after["index"] == "idx_cover"
    assert after["covering"] is True
    assert after["rolls"] == before["rolls"]

    rows = client.get("/api/changes", headers=operator).json()["items"]
    assert sum(row["target"] == "idx_cover" for row in rows) == 1


def test_new_contract_version_invalidates_trial(client, operator):
    trial = client.post("/api/trials", headers=operator, json={
        "label": "作废核对", "contracts": ["F-B"],
    }).json()
    assert trial["state"] == "verified"

    versioned = client.post("/api/contracts", headers=operator, json={
        "code": "F-B", "machine": 4, "grade": 3, "tick_from": 30, "tick_through": 90, "take": 2,
    }).json()
    assert versioned["version"] >= 2
    assert trial["id"] in versioned["invalidated_trials"]

    assert client.get(f"/api/trials/{trial['id']}", headers=operator).json()["state"] == "invalidated"


def test_contract_version_requires_fresh_verification(client, operator):
    trial = client.post("/api/trials", headers=operator, json={
        "label": "改版前", "contracts": ["F-A"],
    }).json()
    change = client.post("/api/changes", headers=operator, json={
        "target": "idx_cover", "trial_id": trial["id"],
    }).json()["change"]

    versioned = client.post("/api/contracts", headers=operator, json={
        "code": "F-A", "machine": 1, "grade": 1, "tick_from": 12, "tick_through": 48, "take": 4,
    }).json()
    assert trial["id"] in versioned["invalidated_trials"]

    blocked = client.post(f"/api/changes/{change['id']}/activate", headers=operator)
    assert blocked.status_code == 409

    refreshed = client.post("/api/trials", headers=operator, json={
        "label": "改版后", "contracts": ["F-A"],
    }).json()
    assert refreshed["state"] == "verified"
    verified = client.post(f"/api/changes/{change['id']}/verify", headers=operator, json={
        "trial_id": refreshed["id"],
    }).json()
    assert verified["state"] == "verified"
    activated = client.post(f"/api/changes/{change['id']}/activate", headers=operator).json()
    assert activated["state"] == "active"


def test_delivery_falls_back_when_bound_index_missing(client, operator):
    trial = client.post("/api/trials", headers=operator, json={
        "label": "回退", "contracts": ["F-A"],
    }).json()
    change = client.post("/api/changes", headers=operator, json={
        "target": "idx_cover", "trial_id": trial["id"],
    }).json()["change"]
    client.post(f"/api/changes/{change['id']}/activate", headers=operator)

    before = client.post("/api/delivery/query", headers=operator, json=QUERY).json()
    assert before["index"] == "idx_cover"

    from src.database import engine

    with engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX idx_cover ON foil_rolls")
    after = client.post("/api/delivery/query", headers=operator, json=QUERY).json()
    assert after["index"] == "idx_lookup"
    assert after["rolls"] == before["rolls"]


def test_roll_registration_and_correction(client, operator):
    registered = client.post("/api/rolls/register", headers=operator, json={"rolls": [
        {"roll_id": 80001, "machine": 2, "grade": 2, "cut_tick": 5, "width_mm": 600},
        {"roll_id": 80002, "machine": 2, "grade": 2, "cut_tick": 5, "width_mm": 610},
    ]})
    assert registered.status_code == 201
    duplicate = client.post("/api/rolls/register", headers=operator, json={"rolls": [
        {"roll_id": 80001, "machine": 2, "grade": 2, "cut_tick": 5, "width_mm": 600},
    ]})
    assert duplicate.status_code == 409
    corrected = client.post("/api/rolls/correct", headers=operator, json={"rolls": [
        {"roll_id": 80002, "width_mm": 615},
    ]})
    assert corrected.status_code == 200
    unknown = client.post("/api/rolls/correct", headers=operator, json={"rolls": [
        {"roll_id": 89999, "width_mm": 1},
    ]})
    assert unknown.status_code == 409


@pytest.mark.parametrize("payload", [
    {"roll_id": 1, "machine": 0, "grade": 1, "cut_tick": 1, "width_mm": 1},
    {"roll_id": 1, "machine": 1, "grade": 1, "cut_tick": 1, "width_mm": -5},
])
def test_roll_validation(client, operator, payload):
    response = client.post("/api/rolls/register", headers=operator, json={"rolls": [payload]})
    assert response.status_code == 422


def test_viewer_cannot_write(client):
    login = client.post("/api/auth/login", json={
        "email": "viewer@demo.local", "password": "Xuzhe-lab-2026",
    })
    viewer = {"Authorization": f"Bearer {login.json()['access_token']}"}
    forbidden = client.post("/api/rolls/register", headers=viewer, json={"rolls": [
        {"roll_id": 81001, "machine": 1, "grade": 1, "cut_tick": 1, "width_mm": 1},
    ]})
    assert forbidden.status_code == 403
    assert client.post("/api/delivery/query", headers=viewer, json=QUERY).status_code == 200
