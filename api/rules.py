"""AI가 아닌 규칙으로 처리하는 부분입니다.

1. 응급 규칙: 응급 키워드가 있으면 AI를 거치지 않고 바로 '응급'으로 판정합니다.
2. 증상 추출: 글에서 증상을 뽑아 기록에 남깁니다.
3. 반복 규칙: 최근 3일 동안 같은 증상이 3번 이상이면 응급도를 한 단계 올립니다.

키워드 목록은 초안입니다. KISTI 동물질병 증상분류 데이터로 다듬어야 하며,
수의사 검수를 받지 않았습니다. (api/data/emergency_rules_sources.md 참고)
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

LEVELS = ["관찰", "주의", "응급"]

REPEAT_WINDOW = timedelta(days=3)
REPEAT_THRESHOLD = 3

EMERGENCY_ADVICE = (
    "응급일 수 있습니다. 지금 바로 동물병원에 전화하고 방문해 주세요.\n"
    "밤이나 휴일이면 24시 동물병원에 먼저 전화해 주세요.\n"
    "무엇을, 얼마나, 언제 먹었는지(또는 증상이 언제 시작됐는지) 메모해 가면 진료에 도움이 됩니다.\n"
    "병원 안내 없이 집에서 억지로 토하게 하거나 약을 먹이지 마세요."
)


@dataclass(frozen=True)
class EmergencyRule:
    name: str
    keywords: tuple[str, ...]  # 정규식. 띄어쓰기와 문장부호를 지운 글에서 찾습니다.


# 조사와 '잘', '좀'은 있어도 없어도 되게 합니다. 예: '진통제를 먹었어요', '진통제 먹었어요' 둘 다 잡음
_P = "(?:을|를|이|가|은|는|도|에|에서|한테|에게)?"
_A = "(?:잘|좀|제대로|계속)?"

EMERGENCY_RULES: tuple[EmergencyRule, ...] = (
    EmergencyRule("초콜릿 섭취", ("초콜릿", "초콜렛", "초코렛", "쵸콜릿", "쵸콜렛", "쵸코렛", "초코파이", "초코과자", "초코쿠키", "코코아")),
    EmergencyRule("포도·건포도 섭취", ("포도",)),
    EmergencyRule("자일리톨 섭취", ("자일리톨", "무설탕껌")),
    EmergencyRule("양파·마늘 섭취", ("양파", "마늘")),
    EmergencyRule("마카다미아 섭취", ("마카다미",)),
    EmergencyRule("술·알코올 섭취", ("알코올", f"(?:술|맥주|소주|와인){_P}{_A}(?:마시|마셨|마셔|핥|먹)")),
    EmergencyRule("사람 약 섭취", ("사람약", f"(?:알약|진통제|감기약|타이레놀|아세트아미노펜|이부프로펜|부루펜|아스피린)"
                                f"{_P}{_A}(?:먹|삼키|삼켰|삼켜|씹)",
                                f"약{_P}잘못먹")),
    EmergencyRule("쥐약·살충제·부동액 섭취", ("쥐약", "살충제", "농약", "부동액")),
    EmergencyRule("담배·니코틴 섭취", ("꽁초", "니코틴", f"담배{_P}{_A}(?:먹|삼키|삼켰|삼켜|씹)")),
    EmergencyRule("건전지 삼킴", (f"(?:건전지|배터리|코인전지|수은전지){_P}{_A}(?:먹|삼키|삼켰|삼켜|씹|깨물)",)),
    EmergencyRule("세제·락스 섭취", ("락스", "표백제", f"세제{_P}{_A}(?:먹|마시|마셨|마셔|핥)")),
    EmergencyRule("경련·발작", ("경련", "발작")),
    EmergencyRule("호흡 곤란", (f"숨{_P}{_A}(?:못|안)쉬", f"숨쉬기{_P}{_A}힘", "호흡곤란")),
    EmergencyRule("잇몸·혀 색 이상", (f"(?:혀|잇몸){_P}(?:파랗|파래|파란|퍼렇|퍼래|퍼런|보라|청색)",
                                  f"잇몸{_P}(?:하얗|하얘|하얀|창백)")),
    EmergencyRule("의식 저하", (f"의식{_P}(?:없|잃)", "쓰러졌", "쓰러져", "일어나지못", "못일어나", "기절")),
    EmergencyRule("피를 토하거나 많은 혈변", (f"피{_P}토(?:했|해|하|함)", "토(?:에|에서)피", "피가섞인토",
                                           "혈변", "피똥")),
    EmergencyRule("출혈이 멈추지 않음", (f"(?:피|출혈){_P}{_A}(?:멈추지|멈추질|안멈)",)),
    EmergencyRule("헛구역질과 배 부풂", (f"배{_P}(?:부풀|부푼|빵빵)", "헛구역질만")),
    # '소변을 못 가려요'(배변 훈련), '오줌을 못 참아요'는 응급이 아니라 뺍니다.
    EmergencyRule("소변을 못 봄", (f"(?:소변|오줌){_P}(?:하루종일|종일|하루동안|하루넘게|며칠째|이틀째)?{_A}못(?!가리|가려|참)",
                               f"(?:소변|오줌){_P}안나")),
    EmergencyRule("사고·추락", ("교통사고", f"차{_P}치(?:였|여|임|인)", "높은곳에서떨어", "높은데서떨어", "계단에서떨어", "추락")),
    EmergencyRule("목막힘·질식", ("목에(?:뭐가|뭔가|무언가|뼈가|가시가|이물질이)?걸(?:려|렸|린)", "질식")),
    EmergencyRule("감전·화상·물에 빠짐", ("감전", f"전선{_P}{_A}(?:깨|씹|물)", f"화상{_P}입", "물에빠", "익사")),
    EmergencyRule("벌·뱀에 물림", ("벌(?:에|한테|에게)?(?:쏘|쐬)", "뱀(?:에|한테|에게|이)?물")),
    EmergencyRule("열사병 의심", ("열사병",)),
)
_EMERGENCY_RE = [(rule, re.compile("|".join(rule.keywords))) for rule in EMERGENCY_RULES]

# 키워드가 들어 있어도 위험과 상관없는 말입니다. 검사 전에 지웁니다.
EMERGENCY_IGNORE: tuple[str, ...] = ("처방약", "처방받은약", "포도당", "청포도맛", "포도맛",
                                     "포도막", "포도상구균")

# 구토의 '토'는 한 글자라 글자 포함 검사로는 '토마토', '토요일'도 잡습니다.
# 그래서 '토' 앞이 한글이 아니거나 조사, 또는 '다시·자꾸·계속·먹고·어제'처럼 흔히 붙는 말일 때만 구토로 봅니다.
_VOMIT_RE = re.compile(r"(?:(?<![가-힣])|(?<=[을를이가은는도만또번])|(?<=다시|자꾸|계속|먹고|어제|오늘|아침|저녁|또다))"
                       r"토\s*(?:[만도는]\s*)?(?:했|해|를|가|함|하|한|할)")

SYMPTOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "구토": ("구토", "토사물", "노란토", "누런토", "하얀토", "흰토", "거품토", "갈색토", "초록토", "게워", "게우", "게웠"),
    "설사": ("설사", "묽은변", "묽은똥", "물똥", "무른변", "무른똥"),
    "혈변": ("혈변", "피똥", "변에피", "변에서피", "피가섞인변", "피섞인변"),
    "식욕 부진": ("밥을안", "밥을못", "식욕이없", "식욕이떨어", "식욕이줄", "식욕부진", "식욕저하",
              "입맛이없", "식욕없", "입맛없", "안먹어", "안먹고", "안먹네", "사료를안", "간식도안"),
    "기침": ("기침", "켁켁", "캑캑"),
    "무기력": ("기운이없", "기운없", "기력이없", "기력없", "힘이없", "무기력", "축처", "늘어져", "처져"),
    "다리 절음": ("절뚝", "다리를절", "절어"),
    "가려움": ("가려", "가렵", "긁고", "긁어", "계속긁", "몸을긁", "귀를긁", "발을핥", "발을계속핥", "계속핥", "핥아"),
    "이물 섭취": ("삼켰", "주워먹", "먹어버렸", "뜯어먹"),
    "경련": ("경련", "발작"),
    "호흡 이상": ("숨을못", "호흡이", "숨이", "헐떡", "숨소리"),
    "배뇨 이상": ("소변을자주", "오줌을자주", "소변이안", "소변을못", "오줌을못", "소변에피",
              "혈뇨", "소변이붉", "찔끔", "소변을많이", "오줌을많이", "소변실수", "오줌실수"),
}


# 증상 바로 뒤에 오는 부정 표현입니다. 예: '구토는 안 해요', '구토가 없어요', '가려워하지는 않아요'
# '숨이 안 쉬어져요'처럼 '안' 뒤가 '하다'가 아니면 부정으로 보지 않습니다.
# '없어지지 않아요'(아직 있음)는 부정이 아닙니다. '구토 증상은 없는데'처럼 '증상'이 끼어도 부정으로 봅니다.
_NEG_RE = re.compile(
    r"^(?:\s*증상)?(?:[은는이가을를도만]?\s*(?:안\s*(?:하|해|했|함|한)|없(?!어지|어졌|어진|어져))"
    r"|[은는이가을를도만]?\s*(?:하|되|나)(?:지|진|질)[은는도]?\s*않"
    r"|(?!멈추|그치|없어|멎)[가-힣]{0,2}?(?:지|진|질)[은는도]?\s*않)"
)
_SKIP_CHARS = re.compile(r"[\s\.,!?~·]")


# 응급 키워드 바로 뒤(띄어쓰기를 지운 글)가 부정이거나 가정하는 질문이면 응급 규칙을 건너뛰고 AI에게 맡깁니다.
# 예: '초콜릿은 안 먹었어요', '경련 없어요', '경련하진 않았어요', '초콜릿 먹으면 위험해요?', '포도 줘도 돼요?'
# 애매하면 응급 쪽으로 둡니다. 그래서 아래는 건너뛰지 않습니다.
# '먹었으면'(이미 일어난 일), '안 멈춰요'·'멈추지 않아요'(멈추지 않음), '하면서'(동시에),
# '없어졌어요'(먹었을 수 있음), '안 했는데 지금 해요'(뒤에 '는데', '지만', '다가')
_EMERGENCY_SKIP_RE = re.compile(
    r"^(?:은|는|이|가|을|를|도|만)?"
    r"(?:안(?:했|해|하|함|먹|마셨|마셔|마시|핥|삼켰|삼키|씹|줬|줘)"
    r"|없(?!어졌|어진|어지|어져)"
    r"|(?:하|했|먹|마시|핥|삼키|씹|쉬|있|토하)?(?:지|진|질)(?:은|는|도)?않"
    r"|(?:먹이|먹|마시|핥|씹|삼키|하|주|이)?으?면(?!서)"
    r"|(?:먹어|먹여|줘|주어|마셔|핥아|해|여|어|아|워)?도(?:되|돼))"
)
_CONTRAST_RE = re.compile(r"[가-힣]{0,4}?(?:는데|지만|다가)")


def _skip_emergency(rest: str) -> bool:
    """응급 키워드 바로 뒤(rest)가 부정이나 가정이라 AI에게 맡길 글이면 True."""
    m = _EMERGENCY_SKIP_RE.match(rest)
    return bool(m) and not _CONTRAST_RE.match(rest[m.end():])


def _negated(rest: str) -> bool:
    """증상 표현 바로 뒤(rest)가 부정이면 True."""
    return bool(_NEG_RE.match(rest))


def _normalize(text: str) -> str:
    """띄어쓰기와 문장부호를 지워 '초콜릿 을 먹었' 같은 변형도 찾게 합니다."""
    return re.sub(r"[\s\.,!?~·]+", "", text)


# 강아지 이름 뒤에 오는 조사입니다. 이름 '포도'가 '포도 섭취'로 잡히지 않게, 이 조사가 붙은 이름만 지웁니다.
# ('포도를 먹었어요'는 과일일 수 있어 지우지 않습니다.)
# '아'는 넣지 않습니다. 이름이 '코코'면 '코코아'(응급)를 지워 버리기 때문입니다.
# 이름을 지운 뒤 응급 키워드가 없으면 AI가 글 전체를 보고 판단합니다.
_NAME_PARTICLES = ("이랑", "이하고", "이한테", "이가", "이는", "이도", "이만", "한테", "에게", "하고",
                   "랑", "와", "과", "가", "는", "도", "만", "의", "야")


def _has_batchim(ch: str) -> bool:
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _strip_dog_name(text: str, dog_name: str) -> str:
    """글에서 강아지 이름으로 쓰인 부분을 지웁니다.

    '건포도'처럼 다른 낱말 안에 든 이름은 지우지 않습니다(이름 앞이 한글이면 그대로 둠).
    '우리 포도 설사해요'처럼 '우리' 뒤의 이름은 조사가 없어도 지웁니다.
    """
    name = re.escape(dog_name)
    particles = _NAME_PARTICLES + (("이",) if _has_batchim(dog_name[-1]) else ())
    after = "(?:" + "|".join(particles) + ")"
    text = re.sub(rf"(?:우리|울|저희)\s*{name}{after}?", " ", text)
    return re.sub(rf"(?<![가-힣]){name}{after}", " ", text)


# 다른 동물 이야기면 응급 규칙을 건너뛰고 AI가 판단합니다. AI가 관계없는 질문으로 보면 기록에 남기지 않습니다.
OTHER_ANIMALS = ("고양이", "냥이", "햄스터", "토끼", "앵무새", "기니피그", "고슴도치", "페럿")


_OTHER_ANIMAL_SUBJECT_RE = re.compile(
    "(?:" + "|".join(OTHER_ANIMALS) + ")(?:이가|이는|이도|가|는|이|도)(?![가-힣]*(?:사료|간식|장난감|인형|먹이|모래))"
)


def about_other_animal(text: str, dog_name: str | None = None) -> bool:
    """다른 동물이 문장의 주어('고양이가')이고, '강아지'나 강아지 이름이 없으면 True.

    '고양이 사료 먹고 경련해요'처럼 다른 동물이 꾸미는 말이면 우리 강아지 이야기로 봅니다.
    """
    norm = _normalize(text)
    if not _OTHER_ANIMAL_SUBJECT_RE.search(norm):
        return False
    if any(w in norm for w in ("강아지", "댕댕이", "멍멍이")):
        return False
    # 이름이 '양이'면 '고양이' 안의 글자는 이름으로 보지 않습니다.
    name = _normalize(dog_name or "")
    return not (name and re.search(rf"(?<![가-힣]){re.escape(name)}", text))


def check_emergency(text: str, dog_name: str | None = None) -> EmergencyRule | None:
    """응급 키워드가 있으면 그 규칙을, 없으면 None을 돌려줍니다.

    키워드 바로 뒤가 '안 먹었어요' 같은 부정이나 '먹으면 위험해요?' 같은 가정이면 건너뜁니다.
    이런 글은 AI가 판단합니다. 같은 키워드가 한 번이라도 그냥 나오면 응급입니다.
    '고양이가 초콜릿을 먹었어요'처럼 다른 동물 이야기도 AI에게 맡깁니다.
    """
    if about_other_animal(text, dog_name):
        return None
    if dog_name and (name := _normalize(dog_name)):
        text = _strip_dog_name(text, name)
    norm = _normalize(text)
    for word in EMERGENCY_IGNORE:
        norm = norm.replace(word, "")
    for rule, pattern in _EMERGENCY_RE:
        if any(not _skip_emergency(norm[m.end():]) for m in pattern.finditer(norm)):
            return rule
    return None


def _has_keyword(text: str, norm: str, pos: list[int], key: str) -> bool:
    """norm 안에 key가 있고, 그중 하나라도 뒤에 부정 표현이 없으면 True."""
    start = norm.find(key)
    while start != -1:
        raw_end = pos[start + len(key) - 1] + 1  # 원래 글에서 키워드가 끝나는 위치
        if not _negated(text[raw_end:]):
            return True
        start = norm.find(key, start + 1)
    return False


def extract_symptoms(text: str) -> list[str]:
    """글에서 증상을 뽑습니다. '구토는 안 해요'처럼 부정한 증상은 뺍니다."""
    pos = [i for i, c in enumerate(text) if not _SKIP_CHARS.match(c)]  # norm 글자 → 원래 글 위치
    norm = "".join(text[i] for i in pos)
    found = []
    for name, keys in SYMPTOM_KEYWORDS.items():
        hit = any(_has_keyword(text, norm, pos, k) for k in keys)
        if not hit and name == "구토":
            # '안 토해요'처럼 앞에 '안'이 오는 것도 부정으로 봅니다.
            hit = any(not _negated(text[m.end():]) and not re.search(r"안\s*$", text[:m.start()])
                      for m in _VOMIT_RE.finditer(text))
        if hit:
            found.append(name)
    return found


def raise_level(level: str) -> str:
    i = LEVELS.index(level)
    return LEVELS[min(i + 1, len(LEVELS) - 1)]


def apply_repeat_rule(
    level: str,
    symptoms: list[str],
    recent: list[tuple[datetime, list[str]]],
    now: datetime,
) -> tuple[str, str | None]:
    """최근 3일 기록에 같은 증상이 이번 것을 포함해 3번 이상이면 한 단계 올립니다.

    recent: (기록 시각, 증상 목록) 리스트. 이번 상담은 아직 저장 전이라 포함하지 않습니다.
    돌려주는 값: (최종 응급도, 판정 이유 문장 또는 None)
    """
    since = now - REPEAT_WINDOW
    for symptom in symptoms:
        count = 1 + sum(1 for at, syms in recent if at >= since and symptom in syms)
        if count >= REPEAT_THRESHOLD:
            new_level = raise_level(level)
            if new_level == level:
                return level, f"반복 규칙: 최근 3일 동안 '{symptom}' 증상이 {count}번 있었습니다. 이미 응급이라 응급도는 그대로입니다."
            return new_level, (
                f"반복 규칙: 최근 3일 동안 {symptom} {count}번이라 "
                f"응급도를 {level}에서 {new_level}{'으로' if new_level == '응급' else '로'} 올렸습니다."
            )
    return level, None
