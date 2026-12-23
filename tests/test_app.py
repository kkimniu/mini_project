"""화면(Streamlit) 흐름 확인. API는 가짜로 바꿔 실제 서버를 부르지 않습니다."""

from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")


class Resp:
    def __init__(self, code, data):
        self.status_code, self._data = code, data

    def json(self):
        return self._data


def test_location_survives_menu_change(monkeypatch):
    dogs, sent = [{"id": 1, "name": "콩이"}], []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, dogs)
        if path == "/consult":
            sent.append(kw["json"])
            return Resp(200, {"id": 1, "dog_id": 1, "created_at": "2026-12-23T00:00:00Z",
                              "message": kw["json"]["message"], "symptoms": [], "level": "응급",
                              "answer": "a", "reasons": [], "sources": [], "hospitals": [], "rule": "x",
                              "disclaimer": "d", "notice": None, "location_label": None})
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.sidebar.text_input[0].input("강남역")
    at.run()
    at.sidebar.radio[0].set_value("증상 기록")
    at.run()
    at.sidebar.radio[0].set_value("증상 상담")
    at.run()
    assert at.sidebar.text_input[0].value == "강남역"
    at.chat_input[0].set_value("초콜릿 먹었어요")
    for _ in range(20):
        at.run()
        if "job" not in at.session_state:
            break
    assert sent and sent[0]["location"] == "강남역"


def test_consult_error_shows_server_message(monkeypatch):
    """서버가 보낸 오류 안내가 화면에 그대로 나옵니다 (다시 그려도 '예상하지 못한 오류'로 바뀌지 않음)."""
    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/consult":
            return Resp(503, {"detail": "AI 상담을 쓸 수 없습니다. 키가 없습니다."})
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.chat_input[0].set_value("토했어요")
    for _ in range(20):
        at.run()
        if "job" not in at.session_state:
            break
    at.run()
    shown = " ".join(e.value for e in at.error)
    assert "AI 상담을 쓸 수 없습니다" in shown and "예상하지 못한" not in shown


def test_records_page_shows_disclaimer(monkeypatch):
    rec = {"id": 1, "dog_id": 1, "created_at": "2026-12-23T00:00:00Z", "message": "토했어요", "symptoms": ["구토"],
           "level": "관찰", "answer": "지켜봐 주세요.", "reasons": [], "sources": [], "hospitals": [], "rule": None}

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        return Resp(200, [rec])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.sidebar.radio[0].set_value("증상 기록")
    at.run()
    assert any("진단이 아닌 참고 정보" in c.value for c in at.caption)


def test_screen_disclaimer_matches_api():
    import ast

    from api.models import DISCLAIMER

    tree = ast.parse(Path(APP).read_text(encoding="utf-8"))
    value = next(ast.literal_eval(n.value) for n in ast.walk(tree)
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DISCLAIMER")
    assert value == DISCLAIMER


def test_same_message_calls_server_each_time(monkeypatch):
    """같은 글을 다시 보내도 서버를 다시 부릅니다. 앞의 실패가 다음 상담에 남지 않습니다."""
    calls = []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/consult":
            calls.append(1)
            if len(calls) == 1:
                return Resp(503, {"detail": "잠시 쓸 수 없습니다."})
            return Resp(200, {"id": 1, "dog_id": 1, "created_at": "2026-12-23T00:00:00Z",
                              "message": kw["json"]["message"], "symptoms": [], "level": "관찰",
                              "answer": "a", "reasons": [], "sources": [], "hospitals": [], "rule": None,
                              "disclaimer": "d", "notice": None, "location_label": None})
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    for _ in range(2):
        at.chat_input[0].set_value("토했어요")
        for _ in range(20):
            at.run()
            if "job" not in at.session_state:
                break
        at.run()
    assert len(calls) == 2
