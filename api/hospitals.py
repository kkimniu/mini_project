"""근처 동물병원 찾기: 카카오 로컬 API로 위치를 좌표로 바꾸고, DB에서 가까운 병원을 찾습니다."""

import math

import httpx

from .db import Repository
from .models import Hospital

KAKAO_ADDRESS_URL = "https://dapi.kakao.com/v2/local/search/address.json"
KAKAO_KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


class KakaoError(RuntimeError):
    """카카오 API 호출 실패. message는 사용자에게 보여 줄 한국어 문장입니다."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class KakaoGeocoder:
    def __init__(self, rest_api_key: str, client: httpx.Client | None = None) -> None:
        self.headers = {"Authorization": f"KakaoAK {rest_api_key}"}
        self.client = client or httpx.Client(timeout=5.0)

    def find_location(self, query: str) -> dict | None:
        """주소 검색을 먼저 하고, 없으면 장소 키워드 검색(예: '강남역')을 합니다."""
        for url in (KAKAO_ADDRESS_URL, KAKAO_KEYWORD_URL):
            try:
                res = self.client.get(url, headers=self.headers, params={"query": query, "size": 1})
                res.raise_for_status()
                docs = res.json().get("documents", [])
                if docs:
                    d = docs[0]
                    lat, lon = float(d["y"]), float(d["x"])
                    if not (math.isfinite(lat) and math.isfinite(lon)
                            and -90 <= lat <= 90 and -180 <= lon <= 180):
                        raise ValueError("좌표가 올바르지 않습니다.")
                    label = d.get("address_name") or d.get("place_name") or query
                    return {"lat": lat, "lon": lon, "label": label}
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 401:
                    raise KakaoError("카카오 API 키가 올바르지 않아 위치를 찾지 못했습니다.") from e
                if e.response.status_code == 403:  # 앱에서 카카오맵 사용 설정이 꺼져 있을 때도 403입니다.
                    raise KakaoError("카카오 API 권한이 없어 위치를 찾지 못했습니다. "
                                     "카카오 앱에서 카카오맵 사용 설정을 확인해 주세요.") from e
                raise KakaoError("카카오 위치 검색에 실패했습니다.") from e
            except httpx.HTTPError as e:  # 시간 초과, 연결 실패 등
                raise KakaoError("카카오 위치 검색에 연결하지 못했습니다.") from e
            except (ValueError, KeyError, TypeError, AttributeError, IndexError) as e:  # JSON이 아니거나 모양이 다름
                raise KakaoError("카카오 위치 검색 결과를 읽지 못했습니다.") from e
        return None


def format_phone(phone: str | None) -> str | None:
    """공공데이터 전화번호에 하이픈을 넣습니다. 지역번호가 없는 번호는 추측하지 않고 표시만 합니다."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if not digits:
        return None
    if digits.startswith("02") and len(digits) in (9, 10):
        return f"02-{digits[2:-4]}-{digits[-4:]}"
    if digits.startswith("0") and len(digits) in (10, 11):
        return f"{digits[:3]}-{digits[3:-4]}-{digits[-4:]}"
    if digits[:2] in ("15", "16", "18") and len(digits) == 8:  # 1577-0000 같은 전국 대표번호
        return f"{digits[:4]}-{digits[4:]}"
    if not digits.startswith("0") and len(digits) in (7, 8):
        return f"{digits[:-4]}-{digits[-4:]} (지역번호 없음)"
    return phone


def search_hospitals(repo: Repository, lat: float, lon: float,
                     radius_km: float = 5.0, limit: int = 5) -> list[Hospital]:
    hospitals = repo.nearby_hospitals(lat, lon, radius_km, limit)
    return [h.model_copy(update={"phone": format_phone(h.phone)}) for h in hospitals]
