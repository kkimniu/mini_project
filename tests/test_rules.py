from datetime import datetime, timedelta, timezone

import pytest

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
    assert level == "응급" and reason == ("반복 규칙: 최근 3일 동안 '구토' 증상이 3번 있었습니다. "
                                         "이미 응급이라 응급도는 그대로입니다.")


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
        "피가 멈추지 않아요": "출혈이 많거나 멈추지 않음",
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


def test_negated_symptoms_are_not_recorded():
    assert rules.extract_symptoms("구토는 안 하고 설사만 해요") == ["설사"]
    assert rules.extract_symptoms("기침은 안 해요") == []
    assert rules.extract_symptoms("가려워하지는 않아요") == []
    assert rules.extract_symptoms("토하지 않았어요") == []
    assert rules.extract_symptoms("구토가 없어요") == []


def test_negation_check_keeps_real_symptoms():
    assert rules.extract_symptoms("구토 후 기운이 없어요") == ["구토", "무기력"]
    assert rules.extract_symptoms("토하고 안 먹어요") == ["구토", "식욕 부진"]
    assert rules.extract_symptoms("기침이 멈추지 않아요") == ["기침"]
    assert rules.extract_symptoms("숨이 안 쉬어져요") == ["호흡 이상"]


def test_negated_vomit_does_not_trigger_repeat_rule():
    recent = [(NOW - timedelta(days=2), ["구토"]), (NOW - timedelta(days=1), ["구토"])]
    symptoms = rules.extract_symptoms("구토는 안 하고 설사만 해요")
    assert rules.apply_repeat_rule("관찰", symptoms, recent, NOW) == ("관찰", None)


def test_vomit_without_spaces():
    assert rules.extract_symptoms("또토했어요") == ["구토"]
    assert rules.extract_symptoms("두번토했어요") == ["구토"]


def test_medical_terms_with_grape_are_not_emergency():
    assert rules.check_emergency("눈에 포도막염이 있다고 들었어요") is None
    assert rules.check_emergency("포도상구균 피부염 같아요") is None
    assert rules.check_emergency("포도를 먹었어요").name == "포도·건포도 섭취"


def test_dog_name_is_not_emergency_keyword():
    assert rules.check_emergency("우리 포도가 토했어요", dog_name="포도") is None
    # 이름을 지워도 진짜 응급은 그대로 잡습니다.
    assert rules.check_emergency("포도가 포도를 먹었어요", dog_name="포도").name == "포도·건포도 섭취"
    assert rules.check_emergency("코코가 코코아를 핥았어요", dog_name="코코").name == "초콜릿 섭취"


def test_emergency_without_particles():
    cases = {
        "진통제 먹었어요": "사람 약 섭취", "알약 삼켰어요": "사람 약 섭취",
        "세제 먹었어요": "세제·락스 섭취", "술 마셨어요": "술·알코올 섭취",
        "숨 못 쉬어요": "호흡 곤란", "숨을 잘 못 쉬어요": "호흡 곤란", "잇몸이 하얘요": "잇몸·혀 색 이상",
        "소변 못 봐요": "소변을 못 봄", "못 일어나요": "의식 저하",
        "피 토했어요": "피를 토하거나 많은 혈변", "뼈가 목에 걸린 것 같아요": "목막힘·질식",
        "전선 씹었어요": "감전·화상·물에 빠짐", "벌한테 쏘였어요": "벌·뱀에 물림",
        "뱀한테 물렸어요": "벌·뱀에 물림", "피가 안 멈춰요": "출혈이 많거나 멈추지 않음",
    }
    for text, name in cases.items():
        rule = rules.check_emergency(text)
        assert rule is not None and rule.name == name, text


def test_wider_patterns_do_not_catch_everyday_sentences():
    for text in ["소변을 못 가려요", "오줌을 못 참아요", "차를 치웠어요", "목에 목걸이를 걸었어요",
                 "술래잡기하다 넘어졌어요", "노란 거품을 토했어요", "벌써 토했어요", "숨이 가빠요"]:
        assert rules.check_emergency(text) is None, text


def test_negated_or_hypothetical_emergency_goes_to_ai():
    for t in ["초콜릿은 안 먹었어요", "경련은 안 했어요", "경련 없어요", "경련은 하지 않았어요",
              "경련하진 않았어요", "초콜릿 먹진 않았어요", "포도를 먹지는 않았어요",
              "피를 토하진 않았어요", "의식이 없진 않아요", "숨을 못쉬진 않아요",
              "혹시 초콜릿 먹으면 위험한가요?", "양파 먹으면 안 되죠?", "경련하면 어떻게 해요?",
              "포도 줘도 돼요?", "혈변은 없어요"]:
        assert rules.check_emergency(t) is None, t


def test_real_emergency_still_caught_next_to_negation():
    for t, name in [("숨을 안 쉬어요", "호흡 곤란"), ("의식이 없어요", "의식 저하"),
                    ("초콜릿 먹었는데 토는 안 해요", "초콜릿 섭취"),
                    ("초콜릿을 먹었으면 어떡해요", "초콜릿 섭취"),
                    ("어제는 경련했는데 오늘은 괜찮아요", "경련·발작"),
                    ("포도는 안 먹었는데 초콜릿을 먹었어요", "초콜릿 섭취"),
                    ("경련은 없었는데 방금 또 경련했어요", "경련·발작")]:
        rule = rules.check_emergency(t)
        assert rule is not None and rule.name == name, t


def test_vomit_with_particles():
    for t in ["토만 했어요", "토도 했어요", "설사는 없고 토만 했어요", "토는 했어요"]:
        assert "구토" in rules.extract_symptoms(t), t
    assert "구토" not in rules.extract_symptoms("토도 안 했어요")


def test_more_negated_symptoms():
    for t in ["토하진 않았어요", "안 토해요", "피는 안 토했어요"]:
        assert "구토" not in rules.extract_symptoms(t), t
    assert "경련" not in rules.extract_symptoms("경련하진 않았어요")


def test_not_stopping_or_while_or_gone_is_still_emergency():
    for t, name in [("경련이 안 멈춰요", "경련·발작"), ("경련 안 멈춰요", "경련·발작"),
                    ("발작이 안 끝나요", "경련·발작"), ("경련이 멈추지 않아요", "경련·발작"),
                    ("발작이 끝나지 않아요", "경련·발작"), ("경련이 그치지 않아요", "경련·발작"),
                    ("경련이 줄지 않아요", "경련·발작"),
                    ("혈변이 멈추지 않아요", "피를 토하거나 많은 혈변"),
                    ("혈변이 안 멈춰요", "피를 토하거나 많은 혈변"),
                    ("경련하면서 침 흘려요", "경련·발작"), ("발작하면서 오줌 쌌어요", "경련·발작"),
                    ("포도 먹으면서 놀았어요", "포도·건포도 섭취"),
                    ("식탁 위 초콜릿이 없어졌어요", "초콜릿 섭취"), ("포도가 없어졌어요", "포도·건포도 섭취"),
                    ("경련 안 했는데 지금 해요", "경련·발작"),
                    ("초콜릿은 안 먹었는데 토해요", "초콜릿 섭취")]:
        rule = rules.check_emergency(t)
        assert rule is not None and rule.name == name, t


def test_sourced_dangers_are_emergency():
    for t, name in [("쵸콜릿 먹었어요", "초콜릿 섭취"), ("타이레놀 먹었어요", "사람 약 섭취"),
                    ("아스피린 먹었어요", "사람 약 섭취"), ("이부프로펜을 삼켰어요", "사람 약 섭취"),
                    ("부루펜 먹었어요", "사람 약 섭취"), ("담배꽁초 먹었어요", "담배·니코틴 섭취"),
                    ("담배를 씹었어요", "담배·니코틴 섭취"), ("건전지 삼켰어요", "건전지 삼킴"),
                    ("배터리를 깨물었어요", "건전지 삼킴"), ("혀가 보라색이에요", "잇몸·혀 색 이상"),
                    ("잇몸이 창백해요", "잇몸·혀 색 이상"), ("소변을 하루 종일 못 봐요", "소변을 못 봄"),
                    ("높은 데서 떨어졌어요", "사고·추락")]:
        rule = rules.check_emergency(t)
        assert rule is not None and rule.name == name, t


def test_new_keywords_skip_everyday_sentences():
    for t in ["타이레놀 먹여도 돼요?", "진통제 먹여도 돼요?", "타이레놀 먹이면 안 돼요?",
              "타이레놀은 안 먹었어요", "핸드폰 배터리가 없어요", "배터리 충전했어요",
              "아빠가 담배 피워요", "담배 냄새가 나요", "보라색 옷 입혔어요",
              "잇몸이 분홍색이에요", "소변을 못 가려요", "소파에서 떨어졌어요"]:
        assert rules.check_emergency(t) is None, t


def test_repeat_rule_sentence_particle():
    recent = [(NOW - timedelta(hours=1), ["구토"])] * 2
    assert rules.apply_repeat_rule("관찰", ["구토"], recent, NOW)[1].endswith("관찰에서 주의로 올렸습니다.")
    assert rules.apply_repeat_rule("주의", ["구토"], recent, NOW)[1].endswith("주의에서 응급으로 올렸습니다.")


def test_other_animal_words_never_skip_rule():
    """강아지 전용 앱이라 다른 동물 이름이 나와도 응급 규칙을 건너뛰지 않습니다."""
    assert rules.check_emergency("고양이가 초콜릿을 먹었어요", "콩이").name == "초콜릿 섭취"
    assert rules.check_emergency("햄스터가 포도를 먹었어요", "콩이").name == "포도·건포도 섭취"
    assert rules.check_emergency("고양이랑 강아지가 같이 초콜릿을 먹었어요", "콩이").name == "초콜릿 섭취"
    assert rules.check_emergency("콩이가 고양이 간식이랑 초콜릿을 먹었어요", "콩이").name == "초콜릿 섭취"
    assert rules.check_emergency("초콜릿을 먹었어요", "콩이").name == "초콜릿 섭취"


@pytest.mark.parametrize("text, name, rule", [
    ("건포도가 든 빵을 먹었어요", "포도", "포도·건포도 섭취"),
    ("청포도가 들어간 케이크를 먹었어요", "포도", "포도·건포도 섭취"),
    ("적양파가 든 햄버거 먹었어요", "양파", "양파·마늘 섭취"),
    ("산마늘가루 먹었어요", "마늘", "양파·마늘 섭취"),
    ("포도를 먹었어요", "포도", "포도·건포도 섭취"),
])
def test_name_inside_other_word_is_kept(text, name, rule):
    assert rules.check_emergency(text, name).name == rule


@pytest.mark.parametrize("text, name", [
    ("포도가 토했어요", "포도"), ("우리 포도 설사해요", "포도"), ("포도는 기침해요", "포도"),
    ("포도한테 산책시켰어요", "포도"),
])
def test_dog_name_is_not_food(text, name):
    assert rules.check_emergency(text, name) is None


@pytest.mark.parametrize("text, name", [
    ("포도와 산책하다 다리를 절어요", "포도"), ("포도도 토했어요", "포도"), ("마늘이 기침해요", "마늘"),
])
def test_unclear_name_use_stays_emergency(text, name):
    """'포도와 치즈를 먹었어요'와 구별할 수 없어, 놓치지 않도록 응급 쪽에 둡니다."""
    assert rules.check_emergency(text, name) is not None


@pytest.mark.parametrize("text, rule", [
    ("고양이 사료 먹고 경련해요", "경련·발작"),
    ("고양이 간식 먹더니 발작해요", "경련·발작"),
    ("토끼 인형 삼키고 숨을 못 쉬어요", "호흡 곤란"),
    ("고양이 쫓아가다 차에 치였어요", "사고·추락"),
    ("우리 애가 고양이랑 놀다 쓰러졌어요", "의식 저하"),
])
def test_other_animal_word_alone_does_not_skip_rule(text, rule):
    assert rules.check_emergency(text, "콩이").name == rule


@pytest.mark.parametrize("text, symptom", [
    ("계속토해요", "구토"), ("밥먹고토했어요", "구토"), ("게웠어요", "구토"),
    ("기운 없어요", "무기력"), ("입맛 없어요", "식욕 부진"), ("자꾸 긁어요", "가려움"), ("가렵대요", "가려움"),
    ("기침이멈추지않아요", "기침"), ("구토가그치지않아요", "구토"), ("기침이 없어지지 않아요", "기침"),
])
def test_more_symptom_phrasings(text, symptom):
    assert symptom in rules.extract_symptoms(text)


def test_symptom_said_absent_with_jeungsang():
    assert rules.extract_symptoms("구토 증상은 없는데 설사해요") == ["설사"]


# 버그 담당자 4차 점검에서 찾은 문장들
@pytest.mark.parametrize("text, name, rule", [
    ("초코과자를 먹었어요", "초코", "초콜릿 섭취"),
    ("포도과즙을 마셨어요", "포도", "포도·건포도 섭취"),
    ("포도와인 마셨어요", "포도", "포도·건포도 섭취"),
    ("소주도 핥았어요", "소주", "술·알코올 섭취"),
    ("양파도 조금 먹었어요", "양파", "양파·마늘 섭취"),
    ("약도 잘못 먹었어요", "약", "사람 약 섭취"),
    ("저희 초코파이를 강아지가 먹었어요", "초코", "초콜릿 섭취"),
    ("우리 초코쿠키를 먹었어요", "초코", "초콜릿 섭취"),
    ("우리 코코아 가루를 먹었어요", "코코", "초콜릿 섭취"),
    ("우리 코코아 먹었어요", "코", "초콜릿 섭취"),
    ("우리 마늘빵을 먹었어요", "마늘", "양파·마늘 섭취"),
    ("겨울포도를 먹었어요", "포도", "포도·건포도 섭취"),
    ("포도가루를 먹었어요", "포도", "포도·건포도 섭취"),
    ("포도도 먹었어요", "포도", "포도·건포도 섭취"),
    ("포도와 치즈를 먹었어요", "포도", "포도·건포도 섭취"),
    ("마늘이 들어간 음식을 먹었어요", "마늘", "양파·마늘 섭취"),
    ("우리 포도가 포도를 먹었어요", "포도", "포도·건포도 섭취"),
    ("코코가 코코아 마셨어요", "코코", "초콜릿 섭취"),
    ("고양이가 할퀴어서 우리콩이 피가 안 멈춰요", "콩", "출혈이 많거나 멈추지 않음"),
    ("고양이가 물어서 울콩이 쓰러졌어요", "콩이", "의식 저하"),
    ("고양이가 할퀴어서 코코 볼 피가 안 멈춰요", "코코 볼", "출혈이 많거나 멈추지 않음"),
    ("고양이가 할퀴어서 피가 안 멈춰요", "콩이", "출혈이 많거나 멈추지 않음"),
    ("토끼가 물어서 쓰러졌어요", "콩이", "의식 저하"),
    ("고양이가 공격해서 숨을 못 쉬어요", "콩이", "호흡 곤란"),
    ("고양이가 남긴 초콜릿을 먹었어요", "콩이", "초콜릿 섭취"),
    ("고양이가 먹던 포도를 먹었어요", "콩이", "포도·건포도 섭취"),
    ("고양이도 키우는데 초콜릿을 먹었어요", "콩이", "초콜릿 섭취"),
    ("고양이는 안 먹었고 얘만 포도를 먹었어요", "콩이", "포도·건포도 섭취"),
    ("고양이 모래 먹고 경련해요", "콩이", "경련·발작"),
])
def test_round4_emergencies_are_caught(text, name, rule):
    r = rules.check_emergency(text, name)
    assert r is not None and r.name == rule


# 버그 담당자 5차 점검: 다른 동물 이름이 앞에 와도 응급을 놓치지 않음
@pytest.mark.parametrize("text, rule", [
    ("고양이 구토물 먹고 경련해요", "경련·발작"), ("고양이 기침약 먹고 경련해요", "경련·발작"),
    ("고양이 진통제를 먹었어요", "사람 약 섭취"), ("햄스터 쥐약을 먹었어요", "쥐약·살충제·부동액 섭취"),
    ("고양이가 할퀸 곳에서 피가 안 멈춰요", "출혈이 많거나 멈추지 않음"),
    ("고양이가 때려서 피가 안 멈춰요", "출혈이 많거나 멈추지 않음"), ("고양이 경련해요", "경련·발작"),
])
def test_other_animal_name_never_hides_emergency(text, rule):
    assert rules.check_emergency(text, "콩이").name == rule


@pytest.mark.parametrize("text, expected", [
    ("구토가 없어졌어요", []), ("설사가 없어졌어요", []), ("기침이 없어졌어요", []),
    ("밥그릇을 핥아요", []), ("제 얼굴을 핥아줘요", []), ("바닥을 긁어요", []), ("문을 자꾸 긁어요", []), ("바닥을 계속 핥아요", []),
    ("입맛없는 건 아니에요", []), ("설사는 아니에요", []), ("구토는 아니고 헛구역질이에요", []),
    ("구토는 전혀 안 해요", []), ("구토는 이제 안 해요", []), ("설사는 더 이상 없어요", []),
    ("자꾸 토를 달아요", []),
    ("설사가멎지않아요", ["설사"]), ("설사가낫지않아요", ["설사"]), ("기침이줄지않아요", ["기침"]),
    ("새벽에토했어요", ["구토"]), ("밤새토했어요", ["구토"]), ("막토해요", ["구토"]),
    ("세번이나토했어요", ["구토"]), ("몸을 계속 핥아요", ["가려움"]),
])
def test_round4_symptoms(text, expected):
    assert rules.extract_symptoms(text) == expected


@pytest.mark.parametrize("text", [
    # 수량·부사가 끼거나 '삼킴·줬어요'로 쓴 경우 (6차 점검)
    "타이레놀 두알 먹었어요", "진통제 2알 먹었어", "건전지 하나 삼켰어요", "담배 한개비 먹었어",
    "술을 한 모금 마셨어요", "세제를 조금 핥았어요", "진통제 삼킴", "알약을 삼킨 것 같아요",
    "강아지한테 타이레놀 줬어요", "맥주 줬어요", "타이레놀 반알 먹였어요",
    # 먹어도 되는 줄 알고 이미 준 경우
    "포도 먹어도 되는 줄 알고 줬어요", "초콜릿 먹으면 안 되는 거 알지만 한 조각 먹었어요",
    # 다른 표현
    "일어나질 못해요", "불러도 반응이 없어", "피섞인 토를 해요", "토사물에 피가 있어요",
    "오토바이에 치였어", "차에 부딪혔어요", "2층에서 떨어졌어요", "베란다에서 떨어졌어요",
    "헛구역질을 계속해요", "배가 부어올랐어요", "샤인머스캣 먹었어요", "거봉 먹었어요",
    "쪼꼬렛 먹었어", "초코 케이크 먹었어",
    # 확신이 없거나 뒤에 다른 일이 오면 응급 쪽으로 둠
    "경련은 아닌 것 같아요", "혈변은 아니지만 피가 나요", "소독용 알코올을 마셨어요", "경련약 먹었는데 또 경련해요",
])
def test_round6_emergencies_are_caught(text):
    assert rules.check_emergency(text) is not None


@pytest.mark.parametrize("text", [
    "초콜릿 푸들이에요", "코코아색 털이에요", "무농약 사과 줬어요", "농약 안 친 채소 줬어요",
    "락스로 바닥 청소했어요", "알코올 솜으로 닦았어요", "항경련제 먹고 있어요", "경련 약 먹고 있어요",
    "발작 예방약 먹여요", "기절할 만큼 놀랐어요", "경련 걱정돼요", "발작할까봐 걱정이에요",
    "혈변은 아니고 설사만 해요", "피똥은 아니에요", "경련하는 건 아니고 떨기만 해요",
    "경련 증상은 없어요", "초콜릿 먹은 적 없어요", "초콜릿 먹은건 아니에요", "타이레놀 줘도 돼요?",
])
def test_round6_not_emergencies(text):
    assert rules.check_emergency(text) is None


def test_choco_name_is_not_chocolate_food():
    """데모 강아지 이름 '초코'와 겹치는 말은 넣지 않았습니다."""
    assert rules.check_emergency("초코 바닥에서 자요", "초코") is None
    assert rules.check_emergency("초코 우유 먹었어요", "초코") is None
    assert rules.check_emergency("초코가 초코케이크 먹었어요", "초코") is not None


@pytest.mark.parametrize("text", ["구토는 아닌 것 같아요", "설사는 아닌 것 같아요", "기침 아냐"])
def test_symptom_not_recorded_when_denied(text):
    assert rules.extract_symptoms(text) == []


@pytest.mark.parametrize("text", [
    "구토나 설사는 없어요", "구토, 설사 없어요", "토한 적 없어요", "설사한 적은 없어요",
    "구토는 멈췄어요", "설사는 나았어요", "기침은 좋아졌어요", "구토 증상은 사라졌어요",
    "호흡이 정상이에요", "숨이 안 차요", "숨소리는 괜찮아요", "약을 안 먹어요", "밥을 안 줬어요",
    "기침 소리는 안 나요", "설사 기미는 없어요",
])
def test_round7_denied_or_recovered_symptoms_not_recorded(text):
    assert rules.extract_symptoms(text) == []


@pytest.mark.parametrize("text, symptoms", [
    ("구토와 설사를 해요", ["구토", "설사"]), ("구토와 기운 없어요", ["구토", "무기력"]),
    ("구토하고 설사는 없어요", ["구토"]), ("설사 나았다가 다시 해요", ["설사"]),
    ("구토는 멈췄는데 설사해요", ["설사"]), ("숨이 차요", ["호흡 이상"]), ("숨이 안 쉬어져요", ["호흡 이상"]),
    ("밥을 안 먹어요", ["식욕 부진"]), ("설사가 멈추지 않아요", ["설사"]),
])
def test_round7_real_symptoms_kept(text, symptoms):
    assert rules.extract_symptoms(text) == symptoms


@pytest.mark.parametrize("text", [
    "숨을 거의 못 쉬어요", "숨을 전혀 못 쉬어요", "소변을 전혀 못 봐요", "오줌을 아예 못 싸요",
    "피가 계속 나요", "상처에서 피가 계속 나고 안 멈춰요",
])
def test_round7_emergencies_are_caught(text):
    assert rules.check_emergency(text) is not None


@pytest.mark.parametrize("text", ["피가 났었는데 멈췄어요", "피가 조금 났어요"])
def test_round7_stopped_bleeding_goes_to_ai(text):
    assert rules.check_emergency(text) is None


@pytest.mark.parametrize("text, rule", [
    ("초콜릿 안 들어간 줄 알고 줬어요", "초콜릿 섭취"), ("마늘 빠진 줄 알고 먹였어요", "양파·마늘 섭취"),
    ("포도 안 넣은 줄 알고 먹였어요", "포도·건포도 섭취"), ("양파 뺀 줄 알고 줬어요", "양파·마늘 섭취"),
])
def test_thought_it_was_free_of_it_is_emergency(text, rule):
    """'~안 들어간 줄 알고 줬어요'는 이미 먹인 일이라 응급입니다. (10차 점검)"""
    r = rules.check_emergency(text)
    assert r is not None and r.name == rule


def test_every_symptom_has_kisti_code():
    """증상마다 KISTI 동물질병 증상분류 항목이 적혀 있어야 합니다. 원본 CSV가 있으면 코드가 실제로 있는지도 봅니다."""
    import csv
    from pathlib import Path
    assert set(rules.SYMPTOM_KISTI) == set(rules.SYMPTOM_KEYWORDS)
    path = Path(__file__).parents[1] / "api" / "data" / "한국과학기술정보연구원_동물질병 증상분류_20200924.csv"
    if not path.exists():
        pytest.skip("KISTI 원본 CSV가 없습니다 (깃허브에 올리지 않음)")
    codes = {r["증상목록코드"] for r in csv.DictReader(open(path, encoding="cp949"))}
    for name, cs in rules.SYMPTOM_KISTI.items():
        assert set(cs) <= codes, name


@pytest.mark.parametrize("text, symptoms", [
    ("재채기를 해요", ["재채기·콧물"]), ("눈곱이 많이 껴요", ["눈 이상"]), ("머리를 자꾸 흔들어요", ["귀 이상"]),
    ("물을 많이 마셔요", ["물을 많이 마심"]), ("살이 빠졌어요", ["체중 감소"]), ("덜덜 떨어요", ["떨림"]),
    ("침을 흘려요", ["침 흘림"]), ("변비가 있어요", ["변비"]), ("배가 빵빵해요", ["배 부풂"]),
    ("다리를 만지면 아파해요", ["통증"]), ("털이 빠져요", ["피부 이상"]), ("비틀거려요", ["걸음 이상"]),
    ("입냄새가 심해요", ["입 냄새"]), ("배에 혹이 생겼어요", ["혹"]),
    ("아파하는 기색은 없어요", []), ("혹시 괜찮을까요", []), ("재채기는 안 해요", []), ("소변을 못 봐요", ["배뇨 이상"]),
])
def test_kisti_based_symptoms(text, symptoms):
    """KISTI 증상분류와 대조해 더한 증상들 (10차)"""
    assert rules.extract_symptoms(text) == symptoms


@pytest.mark.parametrize("text", [
    "양파는 빼고 줄게요", "양파 뺀 고기 줄게요", "양파 빼고 줄까요?", "마늘 빼고 줄 거예요",
    "포도 주면 줄어들까요", "포도는 안 줄게요", "초콜릿은 안 줄 거예요",
    "배가 부풀거나 하진 않았어요", "배가 부풀어 있진 않아요", "배가 빵빵하거나 하지 않아요",
])
def test_not_given_or_not_bloated_is_not_emergency(text):
    """주지 않겠다는 말, 배가 부풀지 않았다는 말은 AI에게 맡깁니다. (11차 점검)"""
    assert rules.check_emergency(text) is None


@pytest.mark.parametrize("text", ["배가 부었어요", "배가 불룩해지고 헛구역질해요", "배가 땡땡해요",
                                  "먹어도 되는 줄 알고 포도 줬어요"])
def test_bloat_and_gave_it_are_emergency(text):
    assert rules.check_emergency(text) is not None


@pytest.mark.parametrize("text, symptoms", [
    ("기침이 계속 나와요", ["기침"]), ("기침이 많이 나요", ["기침"]), ("갑자기 침을 흘려요", ["침 흘림"]),
    ("자기 침대에서 자요", []),
    ("딱지 장난감을 좋아해요", []), ("딱지치기 하다가 다쳤어요", []), ("딱지와 같은 것이 생겼어요", ["피부 이상"]),
    ("비틀즈 노래 틀어줬어요", []), ("제가 잘못 걸었어요", []), ("대변을 안 치웠어요", []), ("똥을 못 찾겠어요", []),
    ("고개를 흔들며 좋아해요", []), ("머리를 흔들어요", ["귀 이상"]),
    ("신나서 빙빙 돌아요", []), ("계속해서 빙빙 돌고 있어요", ["걸음 이상"]),
    ("물을 많이 마시게 하래요", []), ("살이 빠질까봐 걱정이에요", []), ("다이어트로 살이 빠졌어요", []),
    ("털갈이로 털이 빠져요", []), ("변을 며칠째 못 봐요", ["변비"]),
    ("털이 빠지는 건 아니에요", []), ("살이 빠진 건 아니에요", []), ("물을 많이 마시는 건 아니에요", []),
    ("만지면 아파하는 건 아닌데요", []), ("살이 빠지거나 하진 않았어요", []), ("몸을 떨거나 하지 않아요", []),
    ("눈곱이나 눈물은 없어요", []), ("혹이나 멍울은 없어요", []), ("재채기나 콧물, 눈곱은 없어요", []),
    ("기침은 계속 안 해요", []), ("덜덜 떨지는 않아요", []), ("눈물을 많이 흘리진 않아요", []),
])
def test_symptom_false_matches_round11(text, symptoms):
    """새 증상 키워드가 상관없는 말이나 부정에 걸리지 않게 합니다. (11차 점검)"""
    assert rules.extract_symptoms(text) == symptoms


@pytest.mark.parametrize("text, rule", [
    ("지혈이 안 돼요", "출혈이 많거나 멈추지 않음"), ("숨쉬는 걸 힘들어해요", "호흡 곤란"), ("숨을 힘들게 쉬어요", "호흡 곤란"),
    ("계단에서 굴러떨어졌어요", "사고·추락"), ("혈압약을 먹었어요", "사람 약 섭취"), ("수면제를 먹었어요", "사람 약 섭취"),
    ("아빠 당뇨약 먹었어요", "사람 약 섭취"), ("사람 먹는 약을 먹었어요", "사람 약 섭취"),
    ("엄마가 먹던 약을 삼켰어요", "사람 약 섭취"),
])
def test_more_emergency_phrasings(text, rule):
    """같은 뜻 다른 표현을 응급으로 잡습니다. (12차 점검)"""
    r = rules.check_emergency(text)
    assert r is not None and r.name == rule


@pytest.mark.parametrize("text", [
    "심장사상충약을 먹었어요", "약을 먹었는데도 낫지 않아요", "구충제를 먹였어요", "제가 약을 먹였어요",
    "엄마가 약을 먹였어요", "지혈은 잘 됐어요", "숨쉬는 건 괜찮아요", "수면제 먹여도 되나요?", "혈압약 안 먹었어요",
    "소파에서 굴러떨어졌어요",
])
def test_dog_medicine_and_denials_are_not_emergency(text):
    """강아지가 원래 먹는 약, 부정, 질문은 응급 규칙에 걸지 않습니다."""
    assert rules.check_emergency(text) is None


@pytest.mark.parametrize("text, rule", [
    ("차에 살짝 치였어요", "사고·추락"), ("차에 좀 부딪혔어요", "사고·추락"), ("아빠 약 먹었어요", "사람 약 섭취"),
    ("할머니 약 삼켰어요", "사람 약 섭취"), ("엄마의 약을 먹었어요", "사람 약 섭취"),
    ("엄마 신경안정제 먹었어요", "사람 약 섭취"), ("사람 신경안정제 먹었어요", "사람 약 섭취"),
    ("엄마가 먹는 항우울제 삼켰어요", "사람 약 섭취"), ("피가 많이 나요", "출혈이 많거나 멈추지 않음"),
    ("피가 철철 흘러요", "출혈이 많거나 멈추지 않음"), ("베란다에서 뛰어내렸어요", "사고·추락"),
    ("창문 밖으로 뛰어내렸어요", "사고·추락"),
])
def test_emergency_phrasings_round13(text, rule):
    """'살짝 치였어요', '피가 철철'처럼 놓치던 표현을 잡습니다. (13차 점검)"""
    r = rules.check_emergency(text)
    assert r is not None and r.name == rule


@pytest.mark.parametrize("text", [
    "엄마 약 줬어요", "아빠 약 먹였는데 토해요", "신경안정제 먹였어요", "병원에서 받은 항우울제 먹고 있어요",
    "우울증약 처방받았어요", "소파에서 뛰어내렸어요", "피가 조금 났어요",
    "높은 곳에서 뛰어내리는 행동을 많이 해요", "계단에서 뛰어내린 뒤 절뚝거려요",
])
def test_dog_prescriptions_are_not_emergency_round13(text):
    """강아지도 처방받는 약, 보호자가 먹인 약은 응급 규칙에 걸지 않습니다. (13차 점검)"""
    assert rules.check_emergency(text) is None


def test_rapid_breathing_phrase_is_symptom():
    assert rules.extract_symptoms("숨을 가쁘게 쉬어요") == ["호흡 이상"]


@pytest.mark.parametrize("text, rule", [
    ("바닥에 떨어진 타이레놀을 주워 먹었어요", "사람 약 섭취"), ("건전지를 몰래 삼켰어요", "건전지 삼킴"),
    ("타이레놀 한 통 다 먹었어요", "사람 약 섭취"), ("타이레놀 2정 먹었어요", "사람 약 섭취"),
    ("타이레놀을 섭취했어요", "사람 약 섭취"), ("건전지를 물어뜯었어요", "건전지 삼킴"),
    ("술을 몰래 마셨어요", "술·알코올 섭취"), ("세제를 다 핥았어요", "세제·락스 섭취"),
    ("진통제를 먹었어요", "사람 약 섭취"), ("제 약을 먹었어요", "사람 약 섭취"), ("내 약 먹었어요", "사람 약 섭취"),
    ("제가 먹는 약을 먹었어요", "사람 약 섭취"),
    ("피가 너무 많이 나요", "출혈이 많거나 멈추지 않음"), ("발톱 깎다가 피가 많이 났어요", "출혈이 많거나 멈추지 않음"),
    ("피가 줄줄 나요", "출혈이 많거나 멈추지 않음"), ("출혈이 심해요", "출혈이 많거나 멈추지 않음"),
    ("출혈이 계속돼요", "출혈이 많거나 멈추지 않음"),
    ("높은 데서 떨어지고 나서 못 걸어요", "사고·추락"), ("3층에서 떨어졌어요", "사고·추락"),
])
def test_emergency_phrasings_round14(text, rule):
    """'주워 먹었어요', '2정', '피가 너무 많이'처럼 놓치던 표현을 잡습니다. (14차 점검)"""
    r = rules.check_emergency(text, "콩이")
    assert r is not None and r.name == rule


@pytest.mark.parametrize("text", [
    "계단에서 떨어지지 않게 하려면 어떻게 해요", "높은 곳에서 떨어지진 않았어요", "베란다에서 떨어지면 위험한가요",
    "계단에서 떨어질까 봐 걱정이에요", "창문에서 뛰어내리지는 않았어요", "베란다에서 뛰어내리면 어떡해요",
    "높은 곳에서 떨어진 적은 없어요",
    "알약 먹이는 법 알려주세요", "알약을 줬는데 뱉어요", "감기약 먹이는 방법이 궁금해요",
    "병원에서 처방받은 진통제를 먹였어요", "수의사가 준 진통제 먹었어요", "수술 후 진통제를 먹고 있어요",
    "포도 말고 사과를 먹었어요", "포도 대신 사과를 줬어요", "구충제 약 먹었어요", "출혈이 심하지 않아요",
    "혈압약을 복용하고 있어요", "혈압약 복용 중이에요", "출혈이 심할 수 있나요", "출혈이 심해질까요",
])
def test_not_emergency_round14(text):
    """부정·가정, 강아지에게 먹인 약, '말고·대신'은 응급 규칙에 걸지 않습니다. (14차 점검)"""
    assert rules.check_emergency(text, "콩이") is None
