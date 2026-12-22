from fastapi.testclient import TestClient

from api.main import app, get_services


def test_api_flow(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        c = TestClient(app)
        dog = c.post("/dogs", json={"name": "초코", "weight_kg": 4.5}).json()
        assert dog["id"] == 2
        r = c.post("/consult", json={"dog_id": dog["id"], "message": "포도를 먹었어요", "location": "강남역"})
        assert r.status_code == 200
        body = r.json()
        assert body["level"] == "응급" and body["disclaimer"]
        assert len(c.get(f"/dogs/{dog['id']}/records").json()) == 1
        assert c.post("/consult", json={"dog_id": 99, "message": "토"}).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_blank_inputs_are_rejected(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        c = TestClient(app)
        assert c.post("/consult", json={"dog_id": 1, "message": "   "}).status_code == 422
        assert services.agent.calls == []  # AI를 부르지 않음
        assert c.post("/dogs", json={"name": "   "}).status_code == 422
        assert c.post("/dogs", json={"name": "  보리 "}).json()["name"] == "보리"
    finally:
        app.dependency_overrides.clear()


def test_records_limit(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        c = TestClient(app)
        for _ in range(3):
            c.post("/consult", json={"dog_id": 1, "message": "포도를 먹었어요"})
        assert len(c.get("/dogs/1/records").json()) == 3
        assert len(c.get("/dogs/1/records", params={"limit": 2}).json()) == 2
    finally:
        app.dependency_overrides.clear()
