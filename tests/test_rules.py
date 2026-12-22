from datetime import datetime, timedelta, timezone

from api import rules

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def test_emergency_keywords_with_spacing():
    rule = rules.check_emergency("초코가 초콜릿 을 먹었어요!")
    assert rule is not None and rule.name == "초콜릿 섭취"
    assert rules.check_emergency("갑자기 경련을 해요").name == "경련·발작"


def test_normal_symptom_is_not_emergency():
    assert rules.check_emergency("아침에 노란 토를 한 번 했어요") is None
    assert rules.check_emergency("요즘 식욕이 떨어졌어요") is None


def test_extract_symptoms():
    assert rules.extract_symptoms("토를 하고 설사도 해요") == ["구토", "설사"]
    assert rules.extract_symptoms("밥 잘 먹었어요") == []


def test_repeat_rule_raises_one_level_on_third_time():
    recent = [(NOW - timedelta(days=2), ["구토"]), (NOW - timedelta(days=1), ["구토"])]
    level, reason = rules.apply_repeat_rule("관찰", ["구토"], recent, NOW)
    assert level == "주의"
    assert "최근 3일 동안 구토 3번" in reason


def test_repeat_rule_ignores_old_and_other_symptoms():
    recent = [(NOW - timedelta(days=5), ["구토"]), (NOW - timedelta(hours=3), ["설사"])]
    assert rules.apply_repeat_rule("관찰", ["구토"], recent, NOW) == ("관찰", None)


def test_repeat_rule_keeps_emergency():
    recent = [(NOW - timedelta(hours=1), ["구토"])] * 2
    level, reason = rules.apply_repeat_rule("응급", ["구토"], recent, NOW)
    assert level == "응급" and reason


# --- 오탐·누락 점검 ---


def test_appetite_loss_is_not_emergency_but_is_symptom():
    assert rules.check_emergency("식욕이 떨어졌어요") is None
    assert rules.extract_symptoms("식욕이 떨어졌어요") == ["식욕 부진"]


def test_good_appetite_is_not_symptom():
    assert rules.extract_symptoms("식욕이 왕성해요") == []
    assert rules.extract_symptoms("소변도 잘 봤어요") == []


def test_vomit_spacing_variants():
    for text in ["노란 토", "토 했어요", "토했어요", "음식을 토했어요", "아침에 토를 했어요", "거품 토를 해요"]:
        assert rules.extract_symptoms(text) == ["구토"], text
        assert rules.check_emergency(text) is None, text


def test_vomit_false_positives():
    for text in ["토요일에 산책했어요", "토끼 인형을 좋아해요", "토마토를 먹었어요", "토마토가 맛있대요"]:
        assert rules.extract_symptoms(text) == [], text


def test_prescribed_medicine_is_not_emergency():
    assert rules.check_emergency("처방약을 먹였어요") is None
    assert rules.check_emergency("병원에서 받은 처방받은 약을 먹였어요") is None


def test_more_known_dangers():
    cases = {
        "마카다미아를 먹었어요": "마카다미아 섭취",
        "초코파이를 먹었어요": "초콜릿 섭취",
        "락스를 핥았어요": "세제·락스 섭취",
        "숨을 안 쉬어요": "호흡 곤란",
        "뱀에 물렸어요": "벌·뱀에 물림",
        "목에 걸렸어요": "목막힘·질식",
        "피가 멈추지 않아요": "출혈이 멈추지 않음",
    }
    for text, name in cases.items():
        rule = rules.check_emergency(text)
        assert rule is not None and rule.name == name, text


def test_dog_name_choco_alone_is_not_emergency():
    assert rules.check_emergency("초코가 토했어요") is None
    assert rules.extract_symptoms("초코가 토했어요") == ["구토"]


def test_every_rule_keyword_is_normalized_form():
    # 키워드에 공백이 있으면 정규화된 글에서 영원히 못 찾습니다.
    for rule in rules.EMERGENCY_RULES:
        assert all(k == k.strip() and " " not in k for k in rule.keywords), rule.name
    for name, keys in rules.SYMPTOM_KEYWORDS.items():
        assert all(" " not in k for k in keys), name
