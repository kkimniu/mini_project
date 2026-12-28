"""병원갈까 화면 (Streamlit)

실행: streamlit run app/streamlit_app.py
FastAPI 서버(uvicorn api.main:app)가 먼저 켜져 있어야 합니다.
"""

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
API_URL = os.getenv("API_URL", "http://localhost:8000")

# 응급도별 (아이콘, 색, 한 줄 안내)
LEVELS = {
    "응급": ("🚨", "red", "지금 바로 동물병원에 가야 합니다."),
    "주의": ("⚠️", "orange", "오늘 안에 동물병원 상담을 권합니다."),
    "관찰": ("👀", "green", "집에서 지켜보며 변화를 기록해 주세요."),
}
LEVEL_BOX = {"응급": st.error, "주의": st.warning, "관찰": st.success}
RULE_PREFIXES = ("응급 규칙", "반복 규칙")

st.set_page_config(page_title="병원갈까", page_icon="🐶")
# 입력칸의 영어 안내('Press Enter to submit form')는 Streamlit에 한글 설정이 없어 숨깁니다. 글자 수는 남깁니다.
st.markdown("""<style>
[data-testid="stTextInput"] [data-testid="InputInstructions"] > span:first-child,
[data-testid="stNumberInput"] [data-testid="InputInstructions"] > span:first-child { display: none; }
[data-testid="InputInstructions"] > span:nth-child(2)::before { content: none !important; }
/* 사이드바 대화 목록은 왼쪽 정렬 */
section[data-testid="stSidebar"] .stButton button { justify-content: flex-start; }
section[data-testid="stSidebar"] .stButton button > div { justify-content: flex-start; text-align: left; }
section[data-testid="stSidebar"] .stButton button p { text-align: left; }
</style>""", unsafe_allow_html=True)
# 나이·체중 칸은 숫자 전용이지만, 크롬에서는 한글 입력기가 글자를 조합하는 동안 한글이 칸에 보입니다.
# (저장되지는 않지만 입력되는 것처럼 보임) 조합이 시작되면 칸을 잠깐 벗어났다 돌아와 조합을 취소합니다.
# 휴대폰에서는 숫자 키패드가 뜨게 합니다.
st.html("""<script>
(() => {
  if (window.__numberGuard) return;
  window.__numberGuard = true;
  const cancel = (input) => { input.blur(); setTimeout(() => input.focus(), 0); };
  const guard = (input) => {
    if (input.dataset.numberGuard) return;
    input.dataset.numberGuard = "1";
    input.setAttribute("inputmode", "decimal");
    input.addEventListener("compositionstart", () => cancel(input));
    input.addEventListener("keydown", (e) => { if (e.isComposing) { e.preventDefault(); cancel(input); } });
  };
  const scan = () => document.querySelectorAll('[data-testid="stNumberInput"] input').forEach(guard);
  scan();
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
})();
</script>""", unsafe_allow_javascript=True)


URGENT_HINT = "급하면 기다리지 말고 동물병원에 전화해 주세요."
# api/models.py의 DISCLAIMER와 같은 문장입니다. 기록 화면에는 서버가 이 문장을 보내지 않아 여기 둡니다.
DISCLAIMER = ("이 답변은 진단이 아닌 참고 정보입니다. "
              "증상이 계속되거나 걱정되면 동물병원에 문의해 주세요.")
FIELD_NAMES = {"name": "이름", "breed": "견종", "age_years": "나이", "weight_kg": "체중",
               "sex": "성별", "conditions": "지병", "message": "증상", "location": "위치"}


class ApiError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def call_api(method: str, path: str, **kwargs):
    """API를 부릅니다. 실패하면 사용자에게 보여 줄 문장으로 ApiError를 냅니다."""
    try:
        res = httpx.request(method, f"{API_URL}{path}", timeout=120, **kwargs)
    except httpx.TimeoutException:
        raise ApiError("AI 서버의 답변이 너무 늦습니다. 잠시 뒤 다시 시도해 주세요.")
    except httpx.HTTPError:
        raise ApiError("AI 서버에 연결하지 못했습니다. 서버가 켜져 있는지 확인해 주세요.")
    if res.status_code >= 400:
        try:
            body = res.json()
        except ValueError:
            body = None
        detail = body.get("detail") if isinstance(body, dict) else None
        if res.status_code >= 500:
            reason = detail if isinstance(detail, str) else "AI 서버에 문제가 생겼습니다."
            raise ApiError(f"{reason}\n\n잠시 뒤 다시 시도해 주세요. {URGENT_HINT}")
        if isinstance(detail, list):  # 입력 오류(422): 어느 칸이 잘못됐는지 알려 줍니다.
            fields = [FIELD_NAMES.get(str(e.get("loc", [""])[-1]), "입력")
                      for e in detail if isinstance(e, dict) and e.get("loc")]
            if fields:
                detail = f"{', '.join(dict.fromkeys(fields))} 값을 확인해 주세요."
        if not isinstance(detail, str):
            detail = "요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요."
        raise ApiError(detail, res.status_code)
    try:
        return res.json()
    except ValueError:
        raise ApiError("AI 서버의 답을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.")


def api(method: str, path: str, **kwargs):
    """실패하면 화면에 오류를 보이고 멈춥니다."""
    try:
        return call_api(method, path, **kwargs)
    except ApiError as e:
        st.error(str(e))
        st.stop()


def to_kst(value: str) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    return ts.tz_convert("Asia/Seoul")


def md(text: str) -> str:
    """마크다운에서 '~'가 취소선이 되지 않게 합니다. 예: '2~3번'"""
    return text.replace("~", r"\~")


def answer_md(text: str) -> str:
    """AI 답변의 줄바꿈을 유지합니다. 번호 목록 바로 뒤 문장이 마지막 항목에 붙지 않게 빈 줄을 넣습니다."""
    lines = md(text).split("\n")
    out = []
    for i, line in enumerate(lines):
        if i and re.match(r"\s*\d+\.\s", lines[i - 1]) and line.strip() and not re.match(r"\s*\d+\.\s", line):
            out.append("")
        out.append(line)
    return "  \n".join(out)


def eul_reul(name: str) -> str:
    """이름 뒤에 '을'이나 '를'을 붙입니다. 예: '콩이를', '보리를', '밤톨을'. 한글로 끝나지 않으면 '을(를)'."""
    last = name.strip()[-1:] or " "
    if not "가" <= last <= "힣":
        return f"{name}을(를)"
    return f"{name}{'을' if (ord(last) - 0xAC00) % 28 else '를'}"


def plain(text: str, one_line: bool = True) -> str:
    """사용자 글·공공데이터처럼 서식이 아닌 글을 글자 그대로 보이게 합니다.

    예: 병원 이름의 '*출장진료', 자료 제목의 줄바꿈, '# 1. 토했어요' 같은 입력
    """
    lines = [" ".join(text.split())] if one_line else [" ".join(x.split()) for x in text.splitlines()]
    out = []
    for line in lines:
        line = re.sub(r"([\\`*_\[\]#>~|$])", r"\\\1", line)
        line = re.sub(r"^(\d+)\.", r"\1\\.", line)  # '1.'로 시작하면 번호 목록이 되지 않게
        line = re.sub(r"^([-+])", r"\\\1", line)  # '-'로 시작하면 글머리 기호가 되지 않게
        out.append(line)
    return "  \n".join(out)


def level_badge(level: str) -> str:
    icon, color, _ = LEVELS[level]
    return f":{color}-badge[{icon} {level}]"


def show_reasons(reasons: list[str], rule: str | None) -> None:
    st.markdown("**판정 이유**")
    if rule and not any(x.startswith("응급 규칙") for x in reasons):
        st.warning(f"규칙으로 바로 판정했습니다: **{rule}**", icon="📌")
    for reason in reasons:
        if reason.startswith(RULE_PREFIXES):
            st.warning(plain(reason), icon="📌")
        else:
            st.markdown(f"- {plain(reason)}")


def show_sources(sources: list[dict]) -> None:
    if not sources:
        return
    with st.expander(f"참고한 자료 {len(sources)}건"):
        for s in sources:
            st.markdown(f"- [{plain(s['title'])}]({s['url']})" if s.get("url") else f"- {plain(s['title'])}")
            if s.get("snippet"):
                st.caption(plain(s["snippet"]))


def show_hospitals(hospitals: list[dict], location_label: str | None = None) -> None:
    if not hospitals:
        return
    st.subheader("근처 동물병원")
    if location_label:
        st.caption(f"기준 위치: {plain(location_label)} · 다른 곳이면 왼쪽 '내 위치'를 더 자세히 적어 주세요.")
    st.map(pd.DataFrame(hospitals)[["lat", "lon"]], size=40)
    for i, h in enumerate(hospitals, 1):
        p = h.get("phone")
        # 지역번호가 없는 번호는 눌러서 걸면 다른 곳으로 갈 수 있어 글자로만 보여 줍니다.
        phone = "" if not p else (f" · ☎ {p}" if "지역번호 없음" in p else f" · [☎ {p}](tel:{p})")
        st.markdown(f"**{i}. {plain(h['name'])}** · {h['distance_km']}km{phone}")
        if h.get("address"):
            st.caption(plain(h["address"]))


def show_result(r: dict) -> None:
    icon, _, guide = LEVELS[r["level"]]
    LEVEL_BOX[r["level"]](f"### {icon} 응급도: {r['level']}\n{guide}")
    if r["level"] == "응급":  # 응급이면 병원 목록과 위치 안내를 다른 안내보다 먼저 보여 줍니다.
        show_hospitals(r["hospitals"], r.get("location_label"))
        if r.get("notice"):
            st.info(r["notice"], icon="📞")
    st.markdown(answer_md(r["answer"]))  # 줄바꿈 유지
    show_reasons(r["reasons"], r.get("rule"))
    show_sources(r["sources"])
    if r["level"] != "응급":
        show_hospitals(r["hospitals"], r.get("location_label"))
    if r.get("notice") and r["level"] != "응급":
        st.info(r["notice"], icon="📞")
    st.caption(r["disclaimer"])


def register_form(first: bool) -> None:
    if first:
        st.info("먼저 강아지를 등록해 주세요. 한 번만 등록하면 됩니다.")
    else:
        st.subheader("강아지 등록")
    with st.form("dog", clear_on_submit=True):
        name = st.text_input("이름 (필수)", max_chars=50)
        breed = st.text_input("견종", max_chars=50)
        c1, c2 = st.columns(2)
        # 모르는 칸은 비워 두면 저장하지 않습니다. 임의 값이 AI 판단에 쓰이지 않게 하기 위해서입니다.
        # '3.00'이 아니라 '3', '3.5'처럼 보이게 합니다.
        age = c1.number_input("나이(살)", 0.0, 30.0, None, 0.5, format="%g", placeholder="모름")
        weight = c2.number_input("체중(kg)", 0.1, 100.0, None, 0.1, format="%g", placeholder="모름")
        sex = c1.selectbox("성별", ["수컷", "암컷"], index=None, placeholder="모름")
        neutered = c2.selectbox("중성화", ["했음", "안 했음"], index=None, placeholder="모름")
        conditions = st.text_input("지병 (없으면 비워 두세요)", max_chars=500)
        submitted = st.form_submit_button("등록", type="primary")
    if submitted:
        if not name.strip():
            st.error("이름을 입력해 주세요.")
            return
        new = api("POST", "/dogs", json=dict(
            name=name.strip(), breed=breed.strip() or None, age_years=age, weight_kg=weight,
            sex=sex, neutered=None if neutered is None else neutered == "했음",
            conditions=conditions.strip() or None))
        # 사이드바 위젯이 이미 그려진 뒤라 바로 바꾸면 오류가 납니다. 다음 실행 때 위젯보다 먼저 바꿉니다.
        st.session_state["next"] = {"dog_id": new["id"], "page": "증상 상담"}
        st.session_state["flash"] = f"{eul_reul(plain(new['name']))} 등록했습니다. 증상을 상담해 보세요."
        st.rerun()


def run_consult(payload: dict) -> dict:
    """상담을 부르고 결과를 {'data': ...} 또는 {'error': 문장}으로 돌려줍니다.

    Streamlit은 화면을 다시 그릴 때마다 이 파일을 처음부터 다시 실행해 ApiError 클래스가 새로 생깁니다.
    그래서 오류를 예외로 넘기지 않고, 이 작업 안에서 문장으로 바꿔 둡니다.
    """
    try:
        return {"data": call_api("POST", "/consult", json=payload)}
    except ApiError as e:
        return {"error": str(e)}
    except Exception:
        return {"error": "예상하지 못한 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."}


@st.cache_resource
def consult_runner() -> ThreadPoolExecutor:
    """화면을 다시 그려도 사라지지 않는 상담 작업 실행기입니다."""
    return ThreadPoolExecutor(max_workers=2)


def open_conversation(dog_id: int, conversation_id: int | None) -> None:
    """대화방을 엽니다. None이면 새 대화입니다. (버튼 콜백에서도 씁니다)

    기록 화면에서 다른 강아지의 대화를 열면 그 강아지로 바꿉니다.
    '새 대화'는 빈 방으로 엽니다. 실패한 질문이 남아 있어도 지웁니다. (그 방에서 상담 중이면 그대로 둠)
    """
    st.session_state.setdefault("conv_of", {})[dog_id] = conversation_id
    st.session_state["dog_id"] = dog_id
    st.session_state["page"] = "증상 상담"
    job = st.session_state.get("job")
    if conversation_id is None and not (job and job["room"] == ("new", dog_id)):
        st.session_state.setdefault("histories", {}).pop(("new", dog_id), None)


def room_key(dog_id: int, conversation_id: int | None) -> tuple:
    return ("conv", conversation_id) if conversation_id else ("new", dog_id)


def load_room(key: tuple) -> list[dict]:
    """대화방 내용을 처음 열 때 한 번만 서버에서 불러옵니다."""
    histories = st.session_state.setdefault("histories", {})
    if key not in histories:
        history = []
        if key[0] == "conv":
            try:
                turns = call_api("GET", f"/conversations/{key[1]}/turns")
            except ApiError as e:
                if e.status != 404:
                    st.error(str(e))
                    st.stop()
                return None  # 서버에 없는 방
            for t in turns:
                history += [{"role": "user", "data": t["message"]}, {"role": "assistant", "data": t}]
        histories[key] = history
    return histories[key]


def dog_select_labels(dogs: list[dict]) -> dict[int, str]:
    """강아지 선택칸에 보일 글자. 이름이 같으면 '콩이 (말티즈 · 74번)'처럼 견종과 번호를 붙입니다.

    Streamlit 선택칸은 보이는 글자로 값을 주고받아서, 글자가 같으면 다른 강아지가 골라집니다.
    """
    names = [d["name"] for d in dogs]
    labels = {}
    for d in dogs:
        if names.count(d["name"]) == 1:
            labels[d["id"]] = d["name"]
        else:
            extra = " · ".join(filter(None, [d.get("breed"), f"{d['id']}번"]))
            labels[d["id"]] = f"{d['name']} ({extra})"
    return labels


def day_label(ts: pd.Timestamp) -> str:
    """'오늘', '어제', '12월 21일', 올해가 아니면 '2025년 12월 23일'."""
    today = pd.Timestamp.now(tz=ts.tz).date()
    d = ts.date()
    if d == today:
        return "오늘"
    if (today - d).days == 1:
        return "어제"
    return f"{d.month}월 {d.day}일" if d.year == today.year else f"{d.year}년 {d.month}월 {d.day}일"


def conversation_list(dog: dict) -> None:
    """사이드바: 새 대화 버튼과 이 강아지의 대화방 목록. 지금 보고 있는 방은 테두리와 굵은 글씨로 표시합니다."""
    current = st.session_state.setdefault("conv_of", {}).get(dog["id"])
    st.sidebar.button("**✏️ 새 대화**" if current is None else "✏️ 새 대화", on_click=open_conversation,
                      args=(dog["id"], None), use_container_width=True, type="secondary")
    lists = st.session_state.setdefault("conv_lists", {})
    if dog["id"] not in lists:
        lists[dog["id"]] = api("GET", f"/dogs/{dog['id']}/conversations")
    convs = lists[dog["id"]]
    if convs:
        st.sidebar.caption(f"지난 대화 {len(convs)}개")
    for c in convs:
        label = f"{day_label(to_kst(c['updated_at']))} · {plain(c['title'])}"
        selected = c["id"] == current
        st.sidebar.button(f"**{label}**" if selected else label, key=f"conv-{c['id']}", on_click=open_conversation,
                          args=(dog["id"], c["id"]), use_container_width=True,
                          type="secondary" if selected else "tertiary")


def consult_page(dog: dict) -> None:
    # 다른 메뉴에 다녀오면 Streamlit이 입력칸 값을 지웁니다. 따로 보관해 두었다가 되살립니다.
    if "location" not in st.session_state:
        st.session_state["location"] = st.session_state.get("saved_location", "")
    location = st.sidebar.text_input("내 위치 (병원 찾기용)", placeholder="예: 서울 강남구 역삼동",
                                     max_chars=200, key="location")
    st.session_state["saved_location"] = location
    conversation_list(dog)
    conversation_id = st.session_state["conv_of"].get(dog["id"])
    key = room_key(dog["id"], conversation_id)
    history = load_room(key)
    if history is None:
        # 열려 있던 방이 서버에 없습니다. (DB를 되돌렸거나 지운 경우) 새 대화로 돌아가고 목록을 새로 불러옵니다.
        st.session_state["conv_of"][dog["id"]] = None
        st.session_state.get("conv_lists", {}).pop(dog["id"], None)
        st.session_state["flash"] = "이전 대화를 찾지 못해 새 대화로 열었습니다."
        st.rerun()
    histories = st.session_state["histories"]
    if not history:
        st.caption(f"{plain(dog['name'])}의 증상을 아래 입력창에 적어 주세요. 위치를 적으면 근처 병원도 찾아 드립니다.")
    for msg in history:
        with st.chat_message(msg["role"]):
            if "error" in msg:
                st.error(msg["error"], icon="😢")
            elif msg["role"] == "assistant":
                ts = to_kst(msg["data"]["created_at"])
                st.caption(f"{day_label(ts)} {ts.strftime('%H:%M')}")
                show_result(msg["data"])
            else:
                st.markdown(plain(msg["data"], one_line=False))

    # 상담은 따로 도는 작업으로 보냅니다. 화면이 다시 그려져도(새 입력, 사이드바 클릭) 끊기지 않습니다.
    # 상담이 끝날 때까지 입력창을 잠가 답이 사라지거나 겹치지 않게 합니다.
    job = st.session_state.get("job")
    text = st.chat_input(f"{dog['name']}의 증상을 적어 주세요", max_chars=2000, disabled=job is not None)
    if text and text.strip() and job is None:
        history.append({"role": "user", "data": text})
        st.session_state["job"] = {"dog_id": dog["id"], "room": key, "text": text, "future": consult_runner().submit(
            run_consult, {"dog_id": dog["id"], "message": text, "location": location or None,
                          "conversation_id": conversation_id})}
        st.rerun()
    if job is None:
        return
    if not job["future"].done():
        if job["room"] == key:
            with st.chat_message("assistant"):
                st.markdown("⏳ 상담 중입니다...")
        else:
            st.info("다른 대화의 상담이 끝나면 입력할 수 있습니다.")
        time.sleep(0.5)
        st.rerun()
    target = histories.setdefault(job["room"], [])
    # 어떤 오류가 나도 job을 지워, 입력창이 잠긴 채로 남지 않게 합니다.
    del st.session_state["job"]
    try:
        result = job["future"].result()
    except Exception:
        result = {"error": "예상하지 못한 오류가 났습니다. 잠시 뒤 다시 시도해 주세요."}
    if "data" in result:
        target.append({"role": "assistant", "data": result["data"]})
        new_id = result["data"].get("conversation_id")
        if new_id and job["room"] != ("conv", new_id):
            # 서버가 대화방을 새로 만들었습니다. (새 대화였거나, 열려 있던 방이 서버에 없던 경우)
            # 이번 질문과 답만 그 방으로 옮기고, 다음 질문부터 그 방 번호로 보냅니다.
            # (앞서 실패한 질문은 서버에 없는 내용이라 옮기지 않습니다)
            if job["room"][0] == "new":
                histories.pop(job["room"], None)
            else:
                del target[-2:]  # 옛 방에 붙였던 이번 질문과 답
            histories[("conv", new_id)] = [{"role": "user", "data": job["text"]},
                                          {"role": "assistant", "data": result["data"]}]
            old_id = job["room"][1] if job["room"][0] == "conv" else None
            if st.session_state["conv_of"].get(job["dog_id"]) == old_id:
                st.session_state["conv_of"][job["dog_id"]] = new_id
        st.session_state.get("conv_lists", {}).pop(job["dog_id"], None)
    else:
        # 어떤 이유로 실패하든 안전 안내를 붙입니다. (5xx 문구에 이미 있으면 다시 붙이지 않습니다)
        msg = result["error"]
        msg = msg if URGENT_HINT in msg else f"{msg}\n\n{URGENT_HINT}"
        target.append({"role": "assistant", "error": f"상담하지 못했습니다.\n\n{msg}"})
    st.rerun()


def records_page(dog: dict) -> None:
    st.subheader(f"{plain(dog['name'])}의 증상 기록")
    st.caption("병원에 가면 이 화면을 수의사에게 보여 주세요. 시간은 한국 시간입니다.")
    st.caption(DISCLAIMER)
    records = api("GET", f"/dogs/{dog['id']}/records", params={"limit": 1000})
    if not records:
        st.info("아직 기록이 없습니다. '증상 상담'에서 상담하면 자동으로 쌓입니다.")
        return
    records = sorted(records, key=lambda r: to_kst(r["created_at"]), reverse=True)

    counts = pd.Series([r["level"] for r in records]).value_counts()
    cols = st.columns(3)
    for col, level in zip(cols, LEVELS):
        col.metric(f"{LEVELS[level][0]} {level}", f"{counts.get(level, 0)}건")

    all_symptoms = sorted({s for r in records for s in r["symptoms"]})
    f1, f2 = st.columns(2)
    picked = f1.multiselect("증상으로 걸러 보기", all_symptoms, placeholder="전체")
    levels = f2.multiselect("응급도", list(LEVELS), placeholder="전체")
    shown = [r for r in records
             if (not picked or set(picked) & set(r["symptoms"]))
             and (not levels or r["level"] in levels)]
    st.caption(f"{len(shown)}건 / 전체 {len(records)}건")
    if not shown:
        st.info("조건에 맞는 기록이 없습니다.")

    current_day = None
    for r in shown:
        ts = to_kst(r["created_at"])
        if ts.date() != current_day:
            current_day = ts.date()
            st.markdown(f"#### {ts.strftime('%Y년 %m월 %d일')}")
        label = ", ".join(r["symptoms"]) or r.get("rule") or "증상 미분류"
        with st.expander(f"{ts.strftime('%H:%M')} · {LEVELS[r['level']][0]} {r['level']} · {label}"):
            st.markdown(f"{level_badge(r['level'])} " + " ".join(f":gray-badge[{s}]" for s in r["symptoms"]))
            st.markdown(f"**보호자 입력:** {plain(r['message'])}")
            st.markdown(answer_md(r["answer"]))
            show_reasons(r["reasons"], r.get("rule"))
            show_sources(r["sources"])
            if r["hospitals"]:
                st.caption("안내한 병원: " + ", ".join(plain(h["name"]) for h in r["hospitals"]))
            if r.get("conversation_id"):
                st.button("💬 이 대화 열기", key=f"open-{r['id']}", on_click=open_conversation,
                          args=(dog["id"], r["conversation_id"]))


# ---------- 화면 ----------
st.title("🐶 병원갈까")
st.caption("강아지 증상을 적으면 지금 병원에 가야 하는지 판단을 도와 드립니다.")
if flash := st.session_state.pop("flash", None):
    st.success(flash)

dogs = api("GET", "/dogs")
if not dogs:
    register_form(first=True)
    st.stop()

st.session_state.update(st.session_state.pop("next", {}))  # 강아지 등록 직후: 새 강아지, 상담 화면으로
st.sidebar.radio("메뉴", ["증상 상담", "증상 기록", "강아지 등록"], key="page")
ids = [d["id"] for d in dogs]
if st.session_state.get("dog_id") not in ids:
    st.session_state["dog_id"] = ids[0]
dog_labels = dog_select_labels(dogs)
dog_id = st.sidebar.selectbox("강아지", ids, key="dog_id", format_func=dog_labels.get)
dog = next(d for d in dogs if d["id"] == dog_id)
st.sidebar.caption(" · ".join(filter(None, [
    plain(dog["breed"]) if dog.get("breed") else None, f"{dog['age_years']:g}살" if dog.get("age_years") is not None else None,
    f"{dog['weight_kg']:g}kg" if dog.get("weight_kg") else None])))

page = st.session_state["page"]
if page == "증상 상담":
    consult_page(dog)
elif page == "증상 기록":
    records_page(dog)
else:
    register_form(first=False)
