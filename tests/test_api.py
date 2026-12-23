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


def test_bad_inputs_get_422_not_500(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        c = TestClient(app)
        for body in ('{"name":"a","age_years":NaN}', '{"name":"a","weight_kg":Infinity}'):
            r = c.post("/dogs", content=body, headers={"content-type": "application/json"})
            assert r.status_code == 422
        assert c.post("/dogs", json={"name": "a", "breed": "x" * 51}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_text_is_cleaned(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        c = TestClient(app)
        dog = c.post("/dogs", json={"name": "보\u0000리", "breed": "   ", "conditions": "  "}).json()
        assert dog["name"] == "보리" and dog["breed"] is None and dog["conditions"] is None
        r = c.post("/consult", json={"dog_id": 1, "message": "포도를 먹었어요\u0000"})
        assert r.status_code == 200 and r.json()["level"] == "응급"
        assert "\u0000" not in r.json()["message"]
    finally:
        app.dependency_overrides.clear()


def test_records_of_unknown_dog_is_404(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        assert TestClient(app).get("/dogs/9999/records").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_conversation_api(services):
    app.dependency_overrides[get_services] = lambda: services
    try:
        c = TestClient(app)
        first = c.post("/consult", json={"dog_id": 1, "message": "노란 토를 했어요"}).json()
        cid = first["conversation_id"]
        r = c.post("/consult", json={"dog_id": 1, "message": "그럼 밥은요?", "conversation_id": cid})
        assert r.status_code == 200 and r.json()["conversation_id"] == cid
        convs = c.get("/dogs/1/conversations").json()
        assert [x["id"] for x in convs] == [cid] and convs[0]["title"] == "노란 토를 했어요"
        turns = c.get(f"/conversations/{cid}/turns").json()
        assert [t["message"] for t in turns] == ["노란 토를 했어요", "그럼 밥은요?"]
        assert c.get("/dogs/99/conversations").status_code == 404
        assert c.get("/conversations/999/turns").status_code == 404
        moved = c.post("/consult", json={"dog_id": 1, "message": "또 토했어요", "conversation_id": 999})
        assert moved.status_code == 200 and moved.json()["conversation_id"] not in (cid, 999)
        assert "새 대화로 시작했습니다" in moved.json()["notice"]
    finally:
        app.dependency_overrides.clear()
