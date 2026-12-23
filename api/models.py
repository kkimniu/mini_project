"""API에서 주고받는 데이터 모양입니다."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Level = Literal["응급", "주의", "관찰"]

DISCLAIMER = (
    "이 답변은 진단이 아닌 참고 정보입니다. "
    "증상이 계속되거나 걱정되면 동물병원에 문의해 주세요."
)


def _clean(v):
    """글이면 DB에 넣을 수 없는 NUL 문자를 빼고 앞뒤 공백을 지웁니다."""
    return v.replace("\x00", "").strip() if isinstance(v, str) else v


class DogIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    breed: str | None = Field(default=None, max_length=50)
    age_years: float | None = Field(default=None, ge=0, le=30, allow_inf_nan=False)
    weight_kg: float | None = Field(default=None, gt=0, le=100, allow_inf_nan=False)
    sex: Literal["수컷", "암컷"] | None = None
    neutered: bool | None = None
    conditions: str | None = Field(default=None, max_length=500)

    @field_validator("name", "breed", "conditions", mode="before")
    @classmethod
    def _clean_text(cls, v):
        return _clean(v)

    @field_validator("breed", "conditions")
    @classmethod
    def _empty_to_none(cls, v):
        """공백뿐인 견종·지병은 적지 않은 것으로 봅니다."""
        return v or None


class Dog(DogIn):
    id: int


class ConsultIn(BaseModel):
    dog_id: int
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = Field(default=None, description="이어서 할 대화방. 비우면 새 대화방을 만듭니다")
    location: str | None = Field(
        default=None, max_length=200, description="병원 검색용 주소나 동네 이름"
    )

    @field_validator("message", "location", mode="before")
    @classmethod
    def _strip(cls, v):
        """NUL 문자와 앞뒤 공백을 지웁니다. 공백뿐인 위치는 위치가 없는 것으로 봅니다."""
        return _clean(v)

    @field_validator("location")
    @classmethod
    def _empty_location(cls, v):
        return v or None


class Source(BaseModel):
    title: str
    url: str | None = None
    snippet: str | None = None


class Hospital(BaseModel):
    name: str
    address: str | None = None
    phone: str | None = None
    lat: float
    lon: float
    distance_km: float


class Record(BaseModel):
    """저장된 상담 한 건 = 증상 기록 한 건."""

    id: int | None = None
    dog_id: int
    created_at: datetime
    message: str
    symptoms: list[str] = []
    level: Level
    answer: str
    reasons: list[str] = []
    sources: list[Source] = []
    hospitals: list[Hospital] = []
    rule: str | None = None
    conversation_id: int | None = None


class ConsultOut(Record):
    disclaimer: str = DISCLAIMER
    notice: str | None = None
    location_label: str | None = None  # 병원을 찾은 기준 위치 (카카오가 찾은 주소)


class Conversation(BaseModel):
    """대화방 하나."""

    id: int
    dog_id: int
    title: str
    created_at: datetime
    updated_at: datetime
