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


def _turn(message, conv_id, level="관찰"):
    return {"id": 1, "dog_id": 1, "created_at": "2026-12-23T00:00:00Z", "message": message, "symptoms": [],
            "level": level, "answer": "a", "reasons": [], "sources": [], "hospitals": [], "rule": None,
            "disclaimer": "d", "notice": None, "location_label": None, "conversation_id": conv_id}


def _send(at, text):
    at.chat_input[0].set_value(text)
    for _ in range(20):
        at.run()
        if "job" not in at.session_state:
            break
    at.run()


def test_follow_up_goes_to_same_conversation(monkeypatch):
    """새 대화의 첫 상담 뒤에는 같은 대화방 번호로 이어서 보냅니다. '새 대화'를 누르면 번호 없이 보냅니다."""
    sent, convs = [], []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/consult":
            sent.append(kw["json"])
            if not convs:
                convs.append({"id": 7, "dog_id": 1, "title": kw["json"]["message"],
                              "created_at": "2026-12-23T00:00:00Z", "updated_at": "2026-12-23T00:00:00Z"})
            return Resp(200, _turn(kw["json"]["message"], 7))
        if path == "/dogs/1/conversations":
            return Resp(200, convs)
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    _send(at, "노란 토를 했어요")
    _send(at, "그럼 밥은 언제 줘요?")
    assert [s["conversation_id"] for s in sent] == [None, 7]
    # 지금 보고 있는 방은 굵은 글씨(**…**)로, 날짜는 '오늘' 같은 말로 보입니다
    assert any(b.label.strip("*").endswith("노란 토를 했어요") and b.label.startswith("**") for b in at.sidebar.button)
    assert len(at.chat_message) == 4  # 질문 2개 + 답 2개가 한 방에 보임

    at.sidebar.button[0].click()  # ✏️ 새 대화
    at.run()
    assert len(at.chat_message) == 0
    _send(at, "귀를 긁어요")
    assert sent[-1]["conversation_id"] is None


def test_record_opens_its_conversation(monkeypatch):
    """증상 기록의 '이 대화 열기'를 누르면 상담 화면에서 그 대화를 불러옵니다."""
    record = _turn("노란 토를 했어요", 5)
    loaded = []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/dogs/1/records":
            return Resp(200, [record])
        if path == "/conversations/5/turns":
            loaded.append(5)
            return Resp(200, [record, _turn("그럼 밥은요?", 5)])
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.sidebar.radio[0].set_value("증상 기록")
    at.run()
    next(b for b in at.button if b.label == "💬 이 대화 열기").click()
    at.run()
    assert at.session_state["page"] == "증상 상담" and loaded == [5]
    assert [m.markdown[0].value for m in at.chat_message if m.name == "user"] == ["노란 토를 했어요", "그럼 밥은요?"]


def test_new_chat_clears_failed_question(monkeypatch):
    """새 대화에서 실패한 질문은 '새 대화'를 누르면 지워지고, 다음 성공한 방에 섞이지 않습니다. (8차 점검)"""
    calls = []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/consult":
            calls.append(kw["json"]["message"])
            if len(calls) == 1:
                return Resp(503, {"detail": "잠시 쓸 수 없습니다."})
            return Resp(200, _turn(kw["json"]["message"], 9))
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    _send(at, "첫번째 실패")
    _send(at, "두번째")
    users = [m.markdown[0].value for m in at.chat_message if m.name == "user"]
    assert users == ["두번째"]  # 성공한 방에는 이번 질문만
    assert at.session_state["conv_of"][1] == 9


def test_missing_room_goes_back_to_new_chat(monkeypatch):
    """열려 있던 방이 서버에 없으면(404) 새 대화로 돌아가고 입력창이 다시 보입니다."""
    convs = [{"id": 5, "dog_id": 1, "title": "없어진 방", "created_at": "2026-12-23T00:00:00Z",
              "updated_at": "2026-12-23T00:00:00Z"}]

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/dogs/1/conversations":
            return Resp(200, convs)
        if path == "/conversations/5/turns":
            convs.clear()
            return Resp(404, {"detail": "대화를 찾을 수 없습니다."})
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    next(b for b in at.sidebar.button if "없어진 방" in b.label).click()
    at.run()
    assert at.session_state["conv_of"][1] is None
    assert len(at.chat_input) == 1
    assert any("새 대화로 열었습니다" in s.value for s in at.success)
    assert not any("없어진 방" in b.label for b in at.sidebar.button)


def test_new_chat_button_clears_failed_message(monkeypatch):
    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/consult":
            return Resp(503, {"detail": "잠시 쓸 수 없습니다."})
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    _send(at, "첫번째 실패")
    assert len(at.chat_message) == 2
    at.sidebar.button[0].click()  # ✏️ 새 대화
    at.run()
    assert len(at.chat_message) == 0


def test_day_label():
    """대화 목록 날짜: 오늘/어제/같은 해는 'M월 D일', 다른 해는 연도까지."""
    import ast
    import pandas as pd
    tree = ast.parse(open(APP, encoding="utf8").read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "day_label")
    ns: dict = {"pd": pd}
    exec(compile(ast.Module([fn], []), APP, "exec"), ns)
    day_label = ns["day_label"]
    now = pd.Timestamp.now(tz="Asia/Seoul")
    assert day_label(now) == "오늘"
    assert day_label(now - pd.Timedelta(days=1)) == "어제"
    old = now - pd.Timedelta(days=400)
    assert day_label(old) == f"{old.year}년 {old.month}월 {old.day}일"


def test_room_moves_when_server_gives_new_id(monkeypatch):
    """열어 둔 방이 서버에 없어 새 방 번호가 오면, 다음 질문은 그 새 번호로 보냅니다."""
    sent = []
    convs = [{"id": 5, "dog_id": 1, "title": "옛 대화", "created_at": "2026-12-20T00:00:00Z",
              "updated_at": "2026-12-20T00:00:00Z"}]

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, [{"id": 1, "name": "콩이"}])
        if path == "/consult":
            sent.append(kw["json"])
            return Resp(200, _turn(kw["json"]["message"], 9))
        if path == "/dogs/1/conversations":
            return Resp(200, convs)
        if path == "/conversations/5/turns":
            return Resp(200, [])
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    next(b for b in at.sidebar.button if "옛 대화" in b.label).click()
    at.run()
    _send(at, "귀를 긁어요")
    _send(at, "언제부터 봐야 해요?")
    assert [s["conversation_id"] for s in sent] == [5, 9]
    assert len(at.chat_message) == 4


def test_dog_select_labels_are_unique():
    """이름이 같은 강아지는 견종과 번호를 붙여 선택칸 글자가 겹치지 않게 합니다. (12차 점검)"""
    import ast
    tree = ast.parse(open(APP, encoding="utf8").read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "dog_select_labels")
    ns: dict = {}
    exec(compile(ast.Module([fn], []), APP, "exec"), ns)
    labels = ns["dog_select_labels"]([{"id": 1, "name": "콩이", "breed": "말티즈"}, {"id": 2, "name": "콩이", "breed": None},
                                      {"id": 3, "name": "초코", "breed": "푸들"}])
    assert labels == {1: "콩이 (말티즈 · 1번)", 2: "콩이 (2번)", 3: "초코"}


def test_same_name_dogs_consult_the_chosen_one(monkeypatch):
    """'콩이'가 둘이어도 고른 강아지로 상담이 갑니다. (전에는 늘 마지막 콩이로 감)"""
    dogs = [{"id": 1, "name": "콩이", "breed": "말티즈", "age_years": 3, "weight_kg": 3},
            {"id": 2, "name": "콩이", "breed": "진돗개", "age_years": 12, "weight_kg": 20}]
    sent = []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs":
            return Resp(200, dogs)
        if path == "/consult":
            sent.append(kw["json"]["dog_id"])
            return Resp(200, {**_turn(kw["json"]["message"], 3), "dog_id": kw["json"]["dog_id"]})
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.sidebar.radio[0].set_value("증상 기록")
    at.run()
    assert at.session_state["dog_id"] == 1  # 메뉴만 눌러도 다른 콩이로 바뀌지 않음
    at.sidebar.radio[0].set_value("증상 상담")
    at.sidebar.selectbox[0].set_value(2)
    at.run()
    at.sidebar.selectbox[0].set_value(1)
    at.run()
    _send(at, "토했어요")
    assert sent == [1]


def test_eul_reul():
    """등록 문구의 조사: 받침이 있으면 '을', 없으면 '를'."""
    import ast
    tree = ast.parse(open(APP, encoding="utf8").read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "eul_reul")
    ns: dict = {}
    exec(compile(ast.Module([fn], []), APP, "exec"), ns)
    f = ns["eul_reul"]
    assert f("콩이") == "콩이를" and f("밤톨") == "밤톨을" and f("Max") == "Max을(를)"


def test_register_shows_plain_numbers_and_particle(monkeypatch):
    """나이·체중은 '3', '3.5'로 보이고, 등록 문구는 '콩이를 등록했습니다'입니다."""
    dogs = []

    def fake(method, url, timeout=None, **kw):
        path = httpx.URL(url).path
        if path == "/dogs" and method == "POST":
            dogs.append({"id": 1, **kw["json"]})
            return Resp(200, dogs[-1])
        if path == "/dogs":
            return Resp(200, dogs)
        return Resp(200, [])

    monkeypatch.setattr(httpx, "request", fake)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert [n.proto.format for n in at.number_input] == ["%g", "%g"]
    at.text_input[0].input("콩이")
    at.number_input[0].set_value(3.0)
    at.number_input[1].set_value(3.5)
    at.button[0].click()
    at.run()
    assert any("콩이를 등록했습니다" in s.value for s in at.success)
