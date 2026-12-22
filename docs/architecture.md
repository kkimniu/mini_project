# 설계 메모

## 누가 무엇을 하는가

| 단계 | 처리 | 파일 |
|---|---|---|
| 응급 규칙 | 규칙 (AI 아님) | `api/rules.py` `check_emergency` |
| 프로필·최근 기록 확인 | Claude가 부르는 도구 `get_pet_profile` | `api/pipeline.py` |
| 자료 검색 | Claude가 부르는 도구 `search_vet_docs` | `api/rag.py` |
| 응급도 판정 | Claude (정해진 JSON 형식으로 답) | `api/agent.py` |
| 반복 규칙 | 규칙 (AI 아님) | `api/rules.py` `apply_repeat_rule` |
| 위치 찾기 | 코드가 항상 실행 `find_location` | `api/hospitals.py` |
| 병원 찾기 | 코드가 항상 실행 `search_hospitals` | `api/hospitals.py` |
| 기록 저장 | 코드가 항상 실행 `save_consultation` | `api/db.py` `save_record` |

## 왜 일부 도구는 코드가 실행하나요?

- 반복 규칙은 Claude 판정 **뒤에** 응급도를 바꿉니다.
- 그래서 병원 찾기는 최종 응급도가 정해진 뒤에 해야 합니다.
- 기록 저장은 빠뜨리면 반복 규칙이 동작하지 않습니다.
- 빠뜨리면 안 되는 단계는 AI에게 맡기지 않고 코드가 항상 실행합니다.

## Claude 호출 설정

- 모델: `claude-haiku-5-5` (`.env`의 `CLAUDE_MODEL`로 바꿀 수 있음)
- adaptive thinking, effort `medium`
- 마지막 답은 JSON 스키마로 고정: `level`, `answer`, `reasons`, `used_doc_ids`
- 안전 분류기가 거절하면 "AI가 이 요청에 답하지 않았습니다."라고 안내합니다. (Haiku 5.5는 서버 fallback을 지원하지 않습니다)
- 도구 호출은 최대 6번 주고받고 멈춥니다.

## 데이터베이스 테이블

| 테이블 | 내용 |
|---|---|
| `dogs` | 강아지 프로필 |
| `consultations` | 상담 이력 = 증상 기록 (증상, 응급도, 판정 이유, 출처, 병원) |
| `vet_docs` | RAG용 상담 자료와 1024차원 벡터 |
| `hospitals` | 공공데이터 동물병원 (위도·경도) |
