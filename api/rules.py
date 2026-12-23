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
_A = "(?:잘|좀|제대로|계속|조금|많이|살짝|거의|전혀|아예|도저히)?"
# 키워드와 동사 사이의 수량입니다. 예: '타이레놀 두 알 먹었어요', '건전지 하나 삼켰어요', '술 한 모금 마셨어요'
_Q = ("(?:(?:[0-9]+|한|두|세|네|반|몇|하나|둘|셋|여러)(?:알|개비|개|모금|조각|입|잔|봉지|통|캔)?"
      "(?:을|를|이|가|정도|쯤|이나)?)?")

EMERGENCY_RULES: tuple[EmergencyRule, ...] = (
    # '초코바', '초코우유'는 넣지 않습니다. 이름이 '초코'면 '초코 바닥에서', '초코 우유 먹었어요'를 잡기 때문입니다.
    EmergencyRule("초콜릿 섭취", ("초콜릿", "초콜렛", "초코렛", "쵸콜릿", "쵸콜렛", "쵸코렛", "쪼꼬렛", "쪼꼬릿", "쪼코렛",
                              "초코파이", "초코과자", "초코쿠키", "초코케이크", "초코케익", "초코칩", "초코빵", "초코크림",
                              "초코머핀", "코코아")),
    EmergencyRule("포도·건포도 섭취", ("포도", "머스캣", "거봉")),
    EmergencyRule("자일리톨 섭취", ("자일리톨", "무설탕껌")),
    EmergencyRule("양파·마늘 섭취", ("양파", "마늘")),
    EmergencyRule("마카다미아 섭취", ("마카다미",)),
    EmergencyRule("술·알코올 섭취", ("알코올", f"(?:술|맥주|소주|와인){_P}{_Q}{_A}(?:마시|마셨|마셔|핥|먹|줬|주었)")),
    EmergencyRule("사람 약 섭취", ("사람약", f"(?:알약|진통제|감기약|타이레놀|아세트아미노펜|이부프로펜|부루펜|아스피린)"
                                f"{_P}{_Q}{_A}(?:먹|삼키|삼켰|삼켜|삼킴|삼킨|씹|줬|주었)",
                                f"약{_P}잘못먹")),
    EmergencyRule("쥐약·살충제·부동액 섭취", ("쥐약", "살충제", "농약", "부동액")),
    EmergencyRule("담배·니코틴 섭취", ("꽁초", "니코틴", f"담배{_P}{_Q}{_A}(?:먹|삼키|삼켰|삼켜|삼킴|삼킨|씹)")),
    EmergencyRule("건전지 삼킴", (f"(?:건전지|배터리|코인전지|수은전지){_P}{_Q}{_A}(?:먹|삼키|삼켰|삼켜|삼킴|삼킨|씹|깨물)",)),
    EmergencyRule("세제·락스 섭취", ("락스", "표백제", f"세제{_P}{_Q}{_A}(?:먹|마시|마셨|마셔|핥)")),
    EmergencyRule("경련·발작", ("경련", "발작")),
    EmergencyRule("호흡 곤란", (f"숨{_P}{_A}(?:못|안)쉬", f"숨쉬기{_P}{_A}힘", "호흡곤란")),
    EmergencyRule("잇몸·혀 색 이상", (f"(?:혀|잇몸){_P}(?:파랗|파래|파란|퍼렇|퍼래|퍼런|보라|청색)",
                                  f"잇몸{_P}(?:하얗|하얘|하얀|창백)")),
    EmergencyRule("의식 저하", (f"의식{_P}(?:없|잃)", "쓰러졌", "쓰러져", "일어나(?:지|질|지를)못", "못일어나", "기절",
                              f"불러도반응{_P}(?:없|안)")),
    EmergencyRule("피를 토하거나 많은 혈변", (f"피{_P}토(?:했|해|하|함)", "토(?:사물|한거|한것)?(?:에|에서)피", "피가?섞인토",
                                           "혈변", "피똥")),
    # '피가 계속 나요', '피가 나고 안 멈춰요'도 잡습니다.
    EmergencyRule("출혈이 멈추지 않음", (f"(?:피|출혈){_P}{_A}(?:멈추지|멈추질|안멈)",
                                       f"(?:피|출혈){_P}계속(?:나|흘|흐르)",
                                       f"(?:피|출혈){_P}(?:나|흘러|흐르)[가-힣]{{0,3}}?(?:안멈|멈추지|멈추질)")),
    EmergencyRule("헛구역질과 배 부풂", (f"배{_P}(?:부풀|부푼|빵빵|부어)", f"헛구역질{_P}(?:만|계속|자꾸)")),
    # '소변을 못 가려요'(배변 훈련), '오줌을 못 참아요'는 응급이 아니라 뺍니다.
    EmergencyRule("소변을 못 봄", (f"(?:소변|오줌){_P}(?:하루종일|종일|하루동안|하루넘게|며칠째|이틀째)?{_A}못(?!가리|가려|참)",
                               f"(?:소변|오줌){_P}안나")),
    EmergencyRule("사고·추락", ("교통사고", f"(?:차|오토바이|자전거|트럭|버스){_P}(?:치(?:였|여|임|인)|부딪(?:혔|혀|힘|힌|쳤))",
                             "높은곳에서떨어", "높은데서떨어", "계단에서떨어", "(?:[0-9]+|이|삼|사|오)층에서떨어",
                             "베란다에서떨어", "창문(?:에서|밖으로)떨어", "추락")),
    EmergencyRule("목막힘·질식", ("목에(?:뭐가|뭔가|무언가|뼈가|가시가|이물질이)?걸(?:려|렸|린)", "질식")),
    EmergencyRule("감전·화상·물에 빠짐", ("감전", f"전선{_P}{_A}(?:깨|씹|물)", f"화상{_P}입", "물에빠", "익사")),
    EmergencyRule("벌·뱀에 물림", ("벌(?:에|한테|에게)?(?:쏘|쐬)", "뱀(?:에|한테|에게|이)?물")),
    EmergencyRule("열사병 의심", ("열사병",)),
)
_EMERGENCY_RE = [(rule, re.compile("|".join(rule.keywords))) for rule in EMERGENCY_RULES]

# 키워드가 들어 있어도 위험과 상관없는 말입니다. 검사 전에 지웁니다.
# '항경련제'·'경련약'은 지병 약 이름이고, '기절할 만큼 놀랐어요'는 보호자의 비유입니다.
# '락스로 청소', '알코올 솜'은 청소·소독이라 뺍니다. '소독용 알코올을 마셨어요'는 그대로 잡습니다.
EMERGENCY_IGNORE: tuple[str, ...] = ("처방약", "처방받은약", "포도당", "청포도맛", "포도맛",
                                     "포도막", "포도상구균",
                                     "초콜릿색", "초콜렛색", "초콜릿푸들", "초콜렛푸들", "코코아색",
                                     "무농약", "농약안친", "농약을안친", "농약안뿌린",
                                     "락스로청소", "락스로바닥", "락스로소독", "락스로닦", "락스청소",
                                     "알코올솜", "알코올스왑", "알코올소독", "알코올로소독", "알코올로닦",
                                     "항경련제", "항경련", "경련약", "발작약", "발작예방약",
                                     "기절할만큼", "기절할뻔", "기절하는줄", "기절초풍",
                                     "마늘냄새", "양파냄새", "마늘향", "양파향")

# 구토의 '토'는 한 글자라 글자 포함 검사로는 '토마토', '토요일'도 잡습니다.
# 그래서 '토' 앞이 한글이 아니거나 조사, 또는 '다시·자꾸·계속·먹고·어제'처럼 흔히 붙는 말일 때만 구토로 봅니다.
# '토를 달다'(말대꾸)는 구토가 아닙니다.
_VOMIT_RE = re.compile(r"(?:(?<![가-힣])|(?<=[을를이가은는도만또번막])"
                       r"|(?<=다시|자꾸|계속|먹고|어제|오늘|아침|저녁|또다|벽에|밤새|이나|번씩))"
                       r"토\s*(?:[만도는]\s*)?(?:했|해|를(?!\s*달)|가|함|하|한|할)")

SYMPTOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "구토": ("구토", "토사물", "노란토", "누런토", "하얀토", "흰토", "거품토", "갈색토", "초록토", "게워", "게우", "게웠"),
    "설사": ("설사", "묽은변", "묽은똥", "물똥", "무른변", "무른똥"),
    "혈변": ("혈변", "피똥", "변에피", "변에서피", "피가섞인변", "피섞인변"),
    "식욕 부진": ("밥을안먹", "밥을못", "식욕이없", "식욕이떨어", "식욕이줄", "식욕부진", "식욕저하",
              "입맛이없", "식욕없", "입맛없", "안먹어", "안먹고", "안먹네", "사료를안먹", "간식도안"),
    "기침": ("기침", "켁켁", "캑캑"),
    "무기력": ("기운이없", "기운없", "기력이없", "기력없", "힘이없", "무기력", "축처", "늘어져", "처져"),
    "다리 절음": ("절뚝", "다리를절", "절어"),
    # '밥그릇을 핥아요', '바닥을 긁어요'는 가려움이 아니라, 부위나 '계속·자꾸'가 함께 있을 때만 봅니다.
    "가려움": ("가려", "가렵", "긁고", "계속긁", "자꾸긁", "몸을긁", "귀를긁", "피부를긁", "얼굴을긁", "발을긁",
            "발을핥", "발을계속핥", "계속핥", "자꾸핥", "몸을핥", "다리를핥", "긁어대", "핥아대"),
    "이물 섭취": ("삼켰", "주워먹", "먹어버렸", "뜯어먹"),
    "경련": ("경련", "발작"),
    # '호흡이 정상이에요', '숨이 안 차요'는 증상이 아니라, 이상 표현이 붙을 때만 봅니다.
    "호흡 이상": ("숨을못", "숨을잘못", "숨을안쉬", "숨이안쉬", "숨이잘안쉬", "헐떡", "숨소리가이상", "숨소리가거칠", "숨이차", "숨이가빠", "숨이가쁘",
              "숨이거칠", "숨이빨라", "숨이빠르", "숨이막", "숨쉬기힘", "숨쉬기를힘", "호흡이가빠", "호흡이가쁘",
              "호흡이거칠", "호흡이빨라", "호흡이빠르", "호흡이불규칙", "호흡이힘들", "호흡이이상", "호흡곤란"),
    "배뇨 이상": ("소변을자주", "오줌을자주", "소변이안", "소변을못", "오줌을못", "소변에피",
              "혈뇨", "소변이붉", "찔끔", "소변을많이", "오줌을많이", "소변실수", "오줌실수"),
}


# 증상 바로 뒤에 오는 부정 표현입니다. 예: '구토는 안 해요', '구토가 없어요', '가려워하지는 않아요'
# '숨이 안 쉬어져요'처럼 '안' 뒤가 '하다'가 아니면 부정으로 보지 않습니다.
# '없어지지 않아요'(아직 있음)는 부정이 아니고, '없어졌어요'(사라짐)는 부정입니다.
# '구토 증상은 없는데'처럼 '증상'이, '전혀 안 해요'처럼 '전혀·이제' 같은 말이 끼어도 부정으로 봅니다.
# '설사는 아니에요', '입맛없는 건 아니에요'도 부정입니다.
# '멈추지·그치지·멎지·낫지·줄지 않아요'는 아직 있다는 뜻이라 부정이 아닙니다.
_NEG_ADV = r"(?:\s*(?:전혀|이제|더\s*이상|더는|별로|딱히|아직|다))?"
# '토한 적 없어요', '구토는 멈췄어요·나았어요·좋아졌어요', '기침 소리는 안 나요'도 부정(지금 없음)으로 봅니다.
_NEG_RE = re.compile(
    r"^(?:\s*(?:증상|소리|기미|기색))?(?:[은는이가을를도만]?" + _NEG_ADV
    + r"\s*(?:안\s*(?:하|해|했|함|한|나)|없(?!어지[지질진]))"
    r"|(?:한|했던|하던|난)?\s*적\s*(?:은|이|도)?\s*없"
    r"|[은는이가도]?" + _NEG_ADV + r"\s*(?:멈췄|멈춘|멎었|나았|좋아졌|사라졌|괜찮아졌|그쳤|괜찮)(?!다가|었다가|아졌다가)"
    r"|[은는이가을를도만]?\s*(?:하|되|나)(?:지|진|질)[은는도]?\s*않"
    r"|[은는이가]?\s*(?:건|게)?\s*아(?:니|닌|냐|님)"
    r"|(?![은는이가을를도만]?(?:멈추|그치|없어|멎|낫|줄|나아))[가-힣]{0,2}?(?:지|진|질)[은는도]?\s*않)"
)
_SKIP_CHARS = re.compile(r"[\s\.,!?~·]")


# 응급 키워드 바로 뒤(띄어쓰기를 지운 글)가 부정이거나 가정하는 질문이면 응급 규칙을 건너뛰고 AI에게 맡깁니다.
# 예: '초콜릿은 안 먹었어요', '경련 없어요', '경련하진 않았어요', '초콜릿 먹으면 위험해요?', '포도 줘도 돼요?'
# 애매하면 응급 쪽으로 둡니다. 그래서 아래는 건너뛰지 않습니다.
# '먹었으면'(이미 일어난 일), '안 멈춰요'·'멈추지 않아요'(멈추지 않음), '하면서'(동시에),
# '없어졌어요'(먹었을 수 있음), '안 했는데 지금 해요'(뒤에 '는데', '지만', '다가')
# '혈변은 아니고', '먹은 적 없어요', '경련 증상은 없어요', '발작할까 봐 걱정이에요'도 건너뜁니다.
# '경련은 아닌 것 같아요'처럼 확신이 없는 말은 응급 쪽으로 둡니다.
_EMERGENCY_SKIP_RE = re.compile(
    r"^(?:증상)?(?:은|는|이|가|을|를|도|만)?"
    r"(?:안(?:했|해|하|함|먹|마셨|마셔|마시|핥|삼켰|삼키|씹|줬|줘|들어|넣)"
    r"|(?:뺀|빼고|빠진)"
    r"|(?:하는|한|먹은|마신|핥은|삼킨)?(?:건|게|거)?아(?:니(?:고|에요|예요|야|라|었)|님)"
    r"|(?:먹은|마신|한|핥은|삼킨|씹은)적(?:은|이)?없"
    r"|(?:할|일으킬)?까봐|걱정"
    r"|없(?!어졌|어진|어지|어져)"
    r"|(?:하|했|먹|마시|핥|삼키|씹|쉬|있|토하)?(?:지|진|질)(?:은|는|도)?않"
    r"|(?:먹이|먹|마시|핥|씹|삼키|하|주|이)?으?면(?!서)"
    r"|(?:먹어|먹여|줘|주어|마셔|핥아|해|여|어|아|워)?도(?:되|돼))"
)
_CONTRAST_RE = re.compile(r"[가-힣]{0,8}?(?:는데|지만|다가)")


def _skip_emergency(rest: str) -> bool:
    """응급 키워드 바로 뒤(rest)가 부정이나 가정이라 AI에게 맡길 글이면 True.

    '먹어도 되는 줄 알고 줬어요'처럼 '되는 줄 알고'가 오면 이미 한 일이라 건너뛰지 않습니다.
    """
    m = _EMERGENCY_SKIP_RE.match(rest)
    if not m:
        return False
    after = rest[m.end():]
    return not after.startswith("는줄") and not _CONTRAST_RE.match(after)


# '구토나 설사는 없어요', '구토, 설사 없어요'처럼 증상을 늘어놓은 뒤에 부정이 오는 경우입니다.
# 늘어놓은 말이 증상일 때만 건너뜁니다. ('구토와 기운 없어요'의 '기운 없어요'는 무기력이라 부정이 아님)
_LIST_RE = re.compile(r"^(?:\s*(?:이나|나|와|과|이랑|랑|,|및|도|이고|고)\s*"
                      r"(?:구토|토|설사|혈변|기침|경련|발작|재채기|콧물|가려움|혈뇨|피똥)(?:도|나|는|은|이|가)?)+")


def _negated(rest: str) -> bool:
    """증상 표현 바로 뒤(rest)가 부정이면 True."""
    if m := _LIST_RE.match(rest):
        rest = rest[m.end():]
    return bool(_NEG_RE.match(rest))


def _normalize(text: str) -> str:
    """띄어쓰기와 문장부호를 지워 '초콜릿 을 먹었' 같은 변형도 찾게 합니다."""
    return re.sub(r"[\s\.,!?~·]+", "", text)


# 강아지 이름 뒤에 오는 조사입니다. 이름 '포도'가 '포도 섭취'로 잡히지 않게, 이 조사가 붙은 자리만 이름으로 봅니다.
# '포도를 먹었어요', '포도와 치즈', '포도도 먹었어요'는 과일일 수 있어 이름으로 보지 않습니다(응급 쪽으로 둠).
# '아'는 넣지 않습니다. 이름이 '코코'면 '코코아'(응급)를 이름으로 보기 때문입니다.
_NAME_PARTICLES = ("이랑", "이한테", "이가", "이는", "한테", "에게", "랑", "가", "는", "의", "야")
_BEFORE_OK = re.compile(r"(?:^|[^가-힣])(?:(?:우리|울|저희)\s*)?$")  # 이름 앞: 글 처음, 한글 아님, 또는 '우리'
_WITH_PREFIX = re.compile(r"(?:^|[^가-힣])(?:우리|울|저희)\s*$")
_PARTICLE_RE = re.compile("(?:" + "|".join(_NAME_PARTICLES) + ")(?![가-힣])")


def _name_pattern(name: str) -> re.Pattern:
    """이름 글자 사이의 띄어쓰기는 있어도 없어도 되게 합니다. ('코코 볼' = '코코볼')"""
    return re.compile(r"\s*".join(re.escape(c) for c in name))


def _name_spans(text: str, name: str, pos: list[int]) -> list[tuple[int, int]]:
    """강아지 이름으로 쓰인 자리(이름+조사)를 띄어쓰기를 지운 글의 위치로 돌려줍니다.

    이름 앞이 글 처음·한글 아님·'우리'이고, 뒤에 조사가 붙고 그 뒤가 한글이 아닐 때만 이름으로 봅니다.
    '우리 포도 설사해요'처럼 '우리' 뒤면 조사가 없어도 됩니다.
    '건포도', '초코과자', '겨울포도', '포도가루'는 이름으로 보지 않습니다.
    """
    spans = []
    for m in _name_pattern(name).finditer(text):
        before, after = text[:m.start()], text[m.end():]
        if not _BEFORE_OK.search(before):
            continue
        if p := _PARTICLE_RE.match(after):
            end = m.end() + p.end()
        elif _WITH_PREFIX.search(before) and not re.match(r"[가-힣]", after):
            end = m.end()
        else:
            continue
        start_n = next(i for i, raw in enumerate(pos) if raw >= m.start())
        end_n = sum(1 for raw in pos if raw < end)
        spans.append((start_n, end_n))
    return spans


def check_emergency(text: str, dog_name: str | None = None) -> EmergencyRule | None:
    """응급 키워드가 있으면 그 규칙을, 없으면 None을 돌려줍니다.

    키워드 바로 뒤가 '안 먹었어요' 같은 부정이나 '먹으면 위험해요?' 같은 가정이면 건너뜁니다.
    이런 글은 AI가 판단합니다. 같은 키워드가 한 번이라도 그냥 나오면 응급입니다.
    키워드가 강아지 이름 자리('포도가 토했어요'의 '포도')에 딱 맞게 들어 있을 때만 무시합니다.
    강아지 전용 앱이라, 다른 동물 이름이 함께 나와도 이 강아지의 일로 봅니다(놓치지 않기 위해).
    """
    pos = [i for i, c in enumerate(text) if not _SKIP_CHARS.match(c)]
    norm = "".join(text[i] for i in pos)
    name = _normalize(dog_name or "")
    spans = _name_spans(text, name, pos) if name else []
    for word in EMERGENCY_IGNORE:  # 위치가 바뀌지 않게 같은 길이의 기호로 바꿉니다.
        norm = norm.replace(word, "#" * len(word))
    for rule, pattern in _EMERGENCY_RE:
        for m in pattern.finditer(norm):
            if any(s <= m.start() and m.end() <= e for s, e in spans):
                continue  # 강아지 이름 자리
            if not _skip_emergency(norm[m.end():]):
                return rule
    return None


_VERB_TAIL_RE = re.compile(r"(?:을|를|이|가|은|는|도|에|에서|한테|에게)?(?:잘|좀|제대로|계속|조금|많이|살짝|거의|전혀|아예|도저히)?"
                           r"(?:먹|마시|마셨|마셔|핥|삼키|삼켰|삼켜|삼킴|삼킨|씹|깨물|줬|주었)$")


# 먹거나 삼켜서 생기는 응급 규칙입니다. '방금 그거 먹었어요'처럼 앞 질문을 가리킬 때는 이 규칙만 다시 봅니다.
INGESTION_RULES = frozenset({"초콜릿 섭취", "포도·건포도 섭취", "자일리톨 섭취", "양파·마늘 섭취", "마카다미아 섭취",
                             "술·알코올 섭취", "사람 약 섭취", "쥐약·살충제·부동액 섭취", "담배·니코틴 섭취",
                             "건전지 삼킴", "세제·락스 섭취"})


def emergency_words(text: str, dog_name: str | None = None) -> list[tuple[EmergencyRule, str]]:
    """글에 나온 응급 단어(초콜릿, 타이레놀 등)를 (규칙, 단어)로 돌려줍니다. 부정·가정이어도 꺼냅니다.

    대화방에서 '방금 그거 먹었어요'처럼 앞 질문을 가리킬 때, 앞 질문의 단어를 이번 메시지에 붙여 다시 확인하는 데 씁니다.
    """
    pos = [i for i, c in enumerate(text) if not _SKIP_CHARS.match(c)]
    norm = "".join(text[i] for i in pos)
    name = _normalize(dog_name or "")
    spans = _name_spans(text, name, pos) if name else []
    for word in EMERGENCY_IGNORE:
        norm = norm.replace(word, "#" * len(word))
    found = []
    for rule, pattern in _EMERGENCY_RE:
        for m in pattern.finditer(norm):
            if not any(s <= m.start() and m.end() <= e for s, e in spans):
                found.append((rule, _VERB_TAIL_RE.sub("", m.group()) or m.group()))
    return list(dict.fromkeys(found))


def rule_by_name(name: str | None) -> EmergencyRule | None:
    return next((r for r in EMERGENCY_RULES if r.name == name), None)


# '문을 자꾸 긁어요', '바닥을 계속 핥아요'처럼 물건을 긁거나 핥는 것은 가려움이 아닙니다.
_THING_BEFORE_RE = re.compile(r"(?:문|바닥|이불|벽|땅|소파|방석|그릇|장난감|매트|쿠션|카펫)(?:을|를)?$")
# '약을 안 먹어요', '영양제를 안 먹어요'는 식욕 부진이 아닙니다.
_MEDICINE_BEFORE_RE = re.compile(r"(?:약|영양제|알약|캡슐)(?:을|를|은|는|도)?$")


def _has_keyword(text: str, norm: str, pos: list[int], key: str, symptom: str = "") -> bool:
    """norm 안에 key가 있고, 그중 하나라도 뒤에 부정 표현이 없으면 True."""
    start = norm.find(key)
    while start != -1:
        raw_end = pos[start + len(key) - 1] + 1  # 원래 글에서 키워드가 끝나는 위치
        thing = ((symptom == "가려움" and _THING_BEFORE_RE.search(norm[:start]))
                 or (symptom == "식욕 부진" and _MEDICINE_BEFORE_RE.search(norm[:start])))
        if not thing and not _negated(text[raw_end:]):
            return True
        start = norm.find(key, start + 1)
    return False


def extract_symptoms(text: str) -> list[str]:
    """글에서 증상을 뽑습니다. '구토는 안 해요'처럼 부정한 증상은 뺍니다."""
    pos = [i for i, c in enumerate(text) if not _SKIP_CHARS.match(c)]  # norm 글자 → 원래 글 위치
    norm = "".join(text[i] for i in pos)
    found = []
    for name, keys in SYMPTOM_KEYWORDS.items():
        hit = any(_has_keyword(text, norm, pos, k, name) for k in keys)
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
