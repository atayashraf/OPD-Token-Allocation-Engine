"""End-to-end tests through the HTTP API."""

import pytest

DATE = "2026-01-28"
API = "/api/v1"


def create_doctor(client):
    r = client.post(f"{API}/doctors", json={"name": "Dr. API", "department": "ENT"})
    assert r.status_code == 201
    return r.json()["id"]


def create_slot(client, doctor_id, start="09:00", end="10:00", capacity=2):
    r = client.post(f"{API}/slots", json={
        "doctor_id": doctor_id, "start_time": start, "end_time": end,
        "max_capacity": capacity, "date": DATE,
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def allocate(client, slot_id, source="walk_in", **extra):
    return client.post(f"{API}/tokens", json={
        "patient_name": "Pat", "patient_phone": "9876543210",
        "slot_id": slot_id, "source": source, **extra,
    })


def test_health(client):
    assert client.get("/health").json()["status"] == "healthy"


@pytest.mark.parametrize("body_override, reason", [
    ({"start_time": "25:00"}, "impossible hour"),
    ({"start_time": "10:00", "end_time": "09:00"}, "end before start"),
    ({"start_time": "10:00", "end_time": "10:00"}, "zero-length slot"),
    ({"date": "2026-02-30"}, "impossible date"),
    ({"max_capacity": 0}, "zero capacity"),
])
def test_slot_validation(client, body_override, reason):
    doctor_id = create_doctor(client)
    body = {"doctor_id": doctor_id, "start_time": "09:00", "end_time": "10:00",
            "max_capacity": 2, "date": DATE, **body_override}
    assert client.post(f"{API}/slots", json=body).status_code == 422, reason


def test_full_slot_returns_409_or_waitlists(client):
    slot_id = create_slot(client, create_doctor(client), capacity=1)
    assert allocate(client, slot_id).status_code == 201
    assert allocate(client, slot_id).status_code == 409

    r = allocate(client, slot_id, waitlist_if_full=True)
    assert r.status_code == 201
    body = r.json()
    assert body["waitlisted"] is True
    assert body["token"]["status"] == "waitlisted"
    assert body["queue_position"] == 1


def test_cancel_promotes_and_reports(client):
    slot_id = create_slot(client, create_doctor(client), capacity=1)
    first = allocate(client, slot_id).json()["token"]
    waiting = allocate(client, slot_id, waitlist_if_full=True).json()["token"]

    r = client.post(f"{API}/tokens/{first['id']}/cancel")
    assert r.status_code == 200
    assert r.json()["promoted_from_waitlist"] == [waiting["token_number"]]

    status = client.get(f"{API}/slots/{slot_id}").json()["status"]
    assert status["waitlisted_count"] == 0
    assert [t["id"] for t in status["active_queue"]] == [waiting["id"]]

    log = client.get(f"{API}/reallocations", params={"slot_id": slot_id}).json()
    assert [e["type"] for e in log] == ["waitlist_promotion"]


def test_call_next_returns_204_when_empty(client):
    slot_id = create_slot(client, create_doctor(client))
    r = client.post(f"{API}/slots/{slot_id}/call-next")
    assert r.status_code == 204
    assert r.content == b""


def test_call_next_unknown_slot_is_404(client):
    assert client.post(f"{API}/slots/NOPE/call-next").status_code == 404


def test_emergency_takes_json_body_and_bumps(client):
    doctor_id = create_doctor(client)
    slot_id = create_slot(client, doctor_id, capacity=1)
    later_id = create_slot(client, doctor_id, "10:00", "11:00", capacity=2)
    walk = allocate(client, slot_id).json()["token"]

    r = client.post(f"{API}/slots/{slot_id}/emergency", json={
        "patient_name": "Em", "patient_phone": "9876543210", "notes": "chest pain",
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["queue_position"] == 1
    assert body["bumped_token"]["token_number"] == walk["token_number"]
    assert body["bumped_token"]["new_slot"] == later_id

    log = client.get(f"{API}/reallocations", params={"doctor_id": doctor_id}).json()
    assert [e["type"] for e in log] == ["emergency_bump"]


def test_emergency_missing_body_is_422(client):
    slot_id = create_slot(client, create_doctor(client))
    assert client.post(f"{API}/slots/{slot_id}/emergency").status_code == 422


def test_simulation_events_returned_after_run(client):
    assert client.get(f"{API}/simulation/events").json()["count"] == 0

    run = client.post(f"{API}/simulation/run")
    assert run.status_code == 200
    events = client.get(f"{API}/simulation/events").json()
    assert events["count"] == len(run.json()["events"]) > 0
    assert events["events"][0]["description"] == "=== STARTING FULL OPD SIMULATION ==="


def test_simulation_respects_capacity(client):
    """Only emergencies may push a slot past capacity."""
    from src.services.data_store import get_data_store

    result = client.post(f"{API}/simulation/run").json()
    store = get_data_store()
    for doctor in result["doctor_summaries"]:
        for slot in doctor["slots_summary"]:
            emergencies = sum(
                1 for t in store.get_slot_tokens(slot["slot"]["id"])
                if t.source.value == "emergency"
            )
            assert slot["booked_count"] <= slot["slot"]["max_capacity"] + emergencies
