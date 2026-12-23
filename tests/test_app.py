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
