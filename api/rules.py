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
    keywords: tuple[str, ...]


EMERGENCY_RULES: tuple[EmergencyRule, ...] = (
    EmergencyRule("초콜릿 섭취", ("초콜릿", "초콜렛")),
    EmergencyRule("포도·건포도 섭취", ("포도", "건포도")),
    EmergencyRule("자일리톨 섭취", ("자일리톨", "무설탕껌")),
    EmergencyRule("양파·마늘 섭취", ("양파", "마늘")),
    EmergencyRule("사람 약 섭취", ("사람약", "약을먹", "약을삼", "알약을먹", "진통제를먹", "감기약을먹")),
    EmergencyRule("쥐약·살충제·부동액 섭취", ("쥐약", "살충제", "농약", "부동액")),
    EmergencyRule("경련·발작", ("경련", "발작")),
    EmergencyRule("호흡 곤란", ("숨을못", "숨쉬기힘", "호흡곤란", "혀가파랗", "잇몸이파랗")),
    EmergencyRule("의식 저하", ("의식이없", "의식을잃", "쓰러졌", "일어나지못")),
    EmergencyRule("피를 토하거나 많은 혈변", ("피를토", "토에피", "피가섞인토", "혈변", "피똥")),
    EmergencyRule("헛구역질과 배 부풂", ("배가부풀", "배가빵빵", "헛구역질만")),
    EmergencyRule("소변을 못 봄", ("소변을못", "오줌을못", "소변이안나")),
    EmergencyRule("사고·추락", ("교통사고", "차에치", "높은곳에서떨어", "계단에서떨어", "추락")),
    EmergencyRule("열사병 의심", ("열사병",)),
)

SYMPTOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "구토": ("구토", "토했", "토해", "토를", "토함", "토가", "노란토", "하얀토", "거품토", "게워"),
    "설사": ("설사", "묽은변", "물똥"),
    "혈변": ("혈변", "피똥", "변에피"),
    "식욕 부진": ("밥을안", "밥을못", "식욕", "안먹어", "안먹고", "사료를안"),
    "기침": ("기침", "켁켁", "캑캑"),
    "무기력": ("기운이없", "무기력", "축처", "늘어져"),
    "다리 절음": ("절뚝", "다리를절", "절어"),
    "가려움": ("가려", "긁어", "긁고", "핥아"),
    "이물 섭취": ("삼켰", "주워먹", "먹어버렸", "뜯어먹"),
    "경련": ("경련", "발작"),
    "호흡 이상": ("숨을못", "호흡", "헐떡"),
    "배뇨 이상": ("소변", "오줌"),
}


def _normalize(text: str) -> str:
    """띄어쓰기와 문장부호를 지워 '초콜릿 을 먹었' 같은 변형도 찾게 합니다."""
    return re.sub(r"[\s\.,!?~·]+", "", text)


def check_emergency(text: str) -> EmergencyRule | None:
    """응급 키워드가 있으면 그 규칙을, 없으면 None을 돌려줍니다.

    '안 먹었어요' 같은 부정문도 응급으로 잡을 수 있습니다.
    놓치는 것보다 한 번 더 병원을 권하는 쪽이 안전하다고 보고 그대로 둡니다.
    """
    norm = _normalize(text)
    for rule in EMERGENCY_RULES:
        if any(k in norm for k in rule.keywords):
            return rule
    return None


def extract_symptoms(text: str) -> list[str]:
    norm = _normalize(text)
    return [name for name, keys in SYMPTOM_KEYWORDS.items() if any(k in norm for k in keys)]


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
                return level, f"반복 규칙: 최근 3일 동안 {symptom} {count}번"
            return new_level, (
                f"반복 규칙: 최근 3일 동안 {symptom} {count}번이라 "
                f"응급도를 {level}에서 {new_level}(으)로 올렸습니다."
            )
    return level, None
