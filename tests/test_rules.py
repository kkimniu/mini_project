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
