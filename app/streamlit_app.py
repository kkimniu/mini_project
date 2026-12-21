"""병원갈까 화면 (Streamlit)

실행: streamlit run app/streamlit_app.py
FastAPI 서버(uvicorn api.main:app)가 먼저 켜져 있어야 합니다.
"""

import os

import httpx
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
API_URL = os.getenv("API_URL", "http://localhost:8000")
LEVEL_STYLE = {"응급": ("🚨", "error"), "주의": ("⚠️", "warning"), "관찰": ("👀", "info")}

st.set_page_config(page_title="병원갈까", page_icon="🐶")


def api(method: str, path: str, **kwargs):
    try:
        res = httpx.request(method, f"{API_URL}{path}", timeout=120, **kwargs)
    except httpx.HTTPError:
        st.error(f"AI 서버({API_URL})에 연결하지 못했습니다. 서버가 켜져 있는지 확인해 주세요.")
        st.stop()
    if res.status_code >= 400:
        st.error(res.json().get("detail", "요청에 실패했습니다."))
        st.stop()
    return res.json()


def show_result(r: dict) -> None:
    icon, kind = LEVEL_STYLE[r["level"]]
    getattr(st, kind)(f"{icon} 응급도: **{r['level']}**")
    st.markdown(r["answer"].replace("\n", "  \n"))  # 줄바꿈 유지

    with st.expander("판정 이유", expanded=True):
        for reason in r["reasons"]:
            st.markdown(f"- {reason}")
    if r["sources"]:
        with st.expander("참고한 자료"):
            for s in r["sources"]:
                title = f"[{s['title']}]({s['url']})" if s.get("url") else s["title"]
                st.markdown(f"- {title}")
                if s.get("snippet"):
                    st.caption(s["snippet"])
    if r["hospitals"]:
        st.subheader("근처 동물병원")
        st.map(pd.DataFrame(r["hospitals"])[["lat", "lon"]])
        for h in r["hospitals"]:
            phone = f" · ☎ {h['phone']}" if h.get("phone") else ""
            st.markdown(f"**{h['name']}** ({h['distance_km']}km){phone}  \n{h.get('address') or ''}")
    if r.get("notice"):
        st.caption(r["notice"])
    st.caption(r["disclaimer"])


st.title("🐶 병원갈까")
st.caption("강아지 증상을 적으면 지금 병원에 가야 하는지 판단을 도와 드립니다.")

dogs = api("GET", "/dogs")
page = st.sidebar.radio("메뉴", ["증상 상담", "증상 기록", "강아지 등록"])

if page == "강아지 등록" or not dogs:
    if not dogs:
        st.info("먼저 강아지를 등록해 주세요.")
    with st.form("dog"):
        name = st.text_input("이름")
        breed = st.text_input("견종")
        c1, c2 = st.columns(2)
        age = c1.number_input("나이(살)", 0.0, 30.0, 3.0, 0.5)
        weight = c2.number_input("체중(kg)", 0.1, 100.0, 5.0, 0.1)
        sex = c1.selectbox("성별", ["수컷", "암컷"])
        neutered = c2.checkbox("중성화")
        conditions = st.text_input("지병 (없으면 비워 두세요)")
        if st.form_submit_button("등록") and name:
            api("POST", "/dogs", json=dict(name=name, breed=breed or None, age_years=age,
                                          weight_kg=weight, sex=sex, neutered=neutered,
                                          conditions=conditions or None))
            st.success(f"{name}을(를) 등록했습니다.")
            st.rerun()
    st.stop()

dog = st.sidebar.selectbox("강아지", dogs, format_func=lambda d: d["name"])

if page == "증상 상담":
    location = st.sidebar.text_input("내 위치 (병원 찾기용)", placeholder="예: 서울 강남구 역삼동")
    if "history" not in st.session_state:
        st.session_state.history = []
    for msg in st.session_state.history:
        with st.chat_message(msg["role"]):
            show_result(msg["data"]) if msg["role"] == "assistant" else st.markdown(msg["data"])

    if text := st.chat_input(f"{dog['name']}의 증상을 적어 주세요"):
        st.session_state.history.append({"role": "user", "data": text})
        with st.chat_message("user"):
            st.markdown(text)
        with st.chat_message("assistant"), st.spinner("상담 중입니다..."):
            result = api("POST", "/consult",
                         json={"dog_id": dog["id"], "message": text, "location": location or None})
            show_result(result)
        st.session_state.history.append({"role": "assistant", "data": result})

else:
    st.subheader(f"{dog['name']}의 증상 기록")
    st.caption("병원에 가면 이 화면을 수의사에게 보여 주세요.")
    records = api("GET", f"/dogs/{dog['id']}/records")
    if not records:
        st.info("아직 기록이 없습니다.")
    for r in records:
        icon, _ = LEVEL_STYLE[r["level"]]
        when = pd.Timestamp(r["created_at"]).tz_convert("Asia/Seoul").strftime("%Y-%m-%d %H:%M")
        with st.expander(f"{when} · {icon} {r['level']} · {', '.join(r['symptoms']) or r.get('rule') or '증상 미분류'}"):
            st.markdown(f"**보호자 입력:** {r['message']}")
            st.markdown(r["answer"].replace("\n", "  \n"))
            for reason in r["reasons"]:
                st.markdown(f"- {reason}")
