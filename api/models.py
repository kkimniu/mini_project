"""API에서 주고받는 데이터 모양입니다."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["응급", "주의", "관찰"]

DISCLAIMER = (
    "이 답변은 진단이 아닌 참고 정보입니다. "
    "증상이 계속되거나 걱정되면 동물병원에 문의해 주세요."
)


class DogIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    breed: str | None = None
    age_years: float | None = Field(default=None, ge=0, le=30)
    weight_kg: float | None = Field(default=None, gt=0, le=100)
    sex: Literal["수컷", "암컷"] | None = None
    neutered: bool | None = None
    conditions: str | None = Field(default=None, max_length=500)


class Dog(DogIn):
    id: int


class ConsultIn(BaseModel):
    dog_id: int
    message: str = Field(min_length=1, max_length=2000)
    location: str | None = Field(
        default=None, max_length=200, description="병원 검색용 주소나 동네 이름"
    )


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


class ConsultOut(Record):
    disclaimer: str = DISCLAIMER
    notice: str | None = None
