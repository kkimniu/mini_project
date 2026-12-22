"""오류 처리 확인: Claude API 예외 변환, 카카오 실패, 키 없이 켜지는 서버 (실제 API 호출 없음)."""

from types import SimpleNamespace as NS

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from api import main
from api.agent import AgentError, run_agent, translate_api_error
from api.hospitals import KakaoError, KakaoGeocoder
from api.main import app, get_services
from api.models import ConsultIn
from api.pipeline import consult

REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(cls, code):
    return cls("오류", response=httpx.Response(code, request=REQ), body=None)


API_CASES = [
    (status_error(anthropic.AuthenticationError, 401), 503, "API 키가 올바르지"),
    (status_error(anthropic.PermissionDeniedError, 403), 503, "권한"),
    (status_error(anthropic.RateLimitError, 429), 429, "요청이 많아"),
    (anthropic.APITimeoutError(request=REQ), 504, "너무 늦어"),  # APIConnectionError의 하위 클래스
    (anthropic.APIConnectionError(request=REQ), 502, "연결하지 못했습니다"),
    (status_error(anthropic.InternalServerError, 500), 503, "바쁩니다"),
    (status_error(anthropic.BadRequestError, 400), 502, "올바르지 않습니다"),
    (status_error(anthropic.NotFoundError, 404), 502, "코드 404"),
]


@pytest.mark.parametrize("exc,status,text", API_CASES)
def test_translate_api_error(exc, status, text):
    err = translate_api_error(exc)
    assert err.status_code == status and text in err.message


def test_run_agent_wraps_sdk_error():
    def boom(**_):
        raise status_error(anthropic.RateLimitError, 429)

    client = NS(messages=NS(create=boom))
    with pytest.raises(AgentError) as e:
        run_agent(client, "m", "x", {})
    assert e.value.status_code == 429


def test_bad_json_is_agent_error():
    resp = NS(stop_reason="end_turn", content=[NS(type="text", text="JSON 아님")])
    client = NS(messages=NS(create=lambda **_: resp))
    with pytest.raises(AgentError):
        run_agent(client, "m", "x", {})


def test_consult_returns_agent_status_code(services):
    def failing(message, tools):
        raise AgentError("요청이 많아 AI가 바로 답하지 못합니다.", 429)

    services.agent = failing
    app.dependency_overrides[get_services] = lambda: services
    try:
        r = TestClient(app).post("/consult", json={"dog_id": 1, "message": "토해요"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 429 and "요청이 많아" in r.json()["detail"]


# 카카오 실패
def test_kakao_failure_does_not_fail_consult(services):
    def broken(_):
        raise KakaoError("카카오 위치 검색에 연결하지 못했습니다.")

    services.find_location = broken
    out = consult(ConsultIn(dog_id=1, message="초콜릿을 먹었어요", location="강남역"), services)
    assert out.level == "응급" and out.hospitals == []
    assert "카카오 위치 검색에 연결하지 못했습니다." in out.notice and "직접 문의" in out.notice


def test_no_kakao_key_gives_notice(services):
    services.find_location = None
    out = consult(ConsultIn(dog_id=1, message="초콜릿을 먹었어요", location="강남역"), services)
    assert out.level == "응급" and "카카오 키" in out.notice


def geocoder(handler):
    return KakaoGeocoder("key", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_geocoder_network_error():
    def handler(request):
        raise httpx.ConnectError("끊김")

    with pytest.raises(KakaoError):
        geocoder(handler).find_location("강남역")


def test_geocoder_bad_key():
    with pytest.raises(KakaoError) as e:
        geocoder(lambda r: httpx.Response(401, json={})).find_location("강남역")
    assert "키" in e.value.message


def test_geocoder_map_service_off():
    body = {"errorType": "NotAuthorizedError", "message": "App disabled OPEN_MAP_AND_LOCAL service."}
    with pytest.raises(KakaoError) as e:
        geocoder(lambda r: httpx.Response(403, json=body)).find_location("강남역")
    assert "카카오맵 사용 설정" in e.value.message


def test_geocoder_ok_and_empty():
    doc = {"documents": [{"x": "127.03", "y": "37.5", "address_name": "서울"}]}
    assert geocoder(lambda r: httpx.Response(200, json=doc)).find_location("a")["lat"] == 37.5
    assert geocoder(lambda r: httpx.Response(200, json={"documents": []})).find_location("a") is None


# 키 없이 서버 켜기
def test_server_starts_without_anthropic_key(monkeypatch):
    st = main.get_settings()
    monkeypatch.setattr(main, "get_settings", lambda: st.__class__(**{**st.__dict__, "anthropic_api_key": None,
                                                                      "database_url": None}))
    monkeypatch.setattr(main, "BGEM3Embedder", lambda name: object())
    get_services.cache_clear()
    try:
        c = TestClient(app)
        dog = c.post("/dogs", json={"name": "콩이"}).json()
        # 응급 규칙 상담은 키 없이 동작합니다.
        r = c.post("/consult", json={"dog_id": dog["id"], "message": "포도를 먹었어요"})
        assert r.status_code == 200 and r.json()["level"] == "응급"
        assert len(c.get(f"/dogs/{dog['id']}/records").json()) == 1
        # AI가 필요한 상담은 503과 안내 문장을 돌려줍니다.
        r = c.post("/consult", json={"dog_id": dog["id"], "message": "노란 토를 했어요"})
        assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    finally:
        get_services.cache_clear()
