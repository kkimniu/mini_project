"""근처 동물병원 찾기: 카카오 로컬 API로 위치를 좌표로 바꾸고, DB에서 가까운 병원을 찾습니다."""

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
                    label = d.get("address_name") or d.get("place_name") or query
                    return {"lat": float(d["y"]), "lon": float(d["x"]), "label": label}
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (401, 403):
                    raise KakaoError("카카오 API 키가 올바르지 않아 위치를 찾지 못했습니다.") from e
                raise KakaoError("카카오 위치 검색에 실패했습니다.") from e
            except httpx.HTTPError as e:  # 시간 초과, 연결 실패 등
                raise KakaoError("카카오 위치 검색에 연결하지 못했습니다.") from e
            except (ValueError, KeyError, TypeError) as e:  # JSON이 아니거나 모양이 다름
                raise KakaoError("카카오 위치 검색 결과를 읽지 못했습니다.") from e
        return None


def search_hospitals(repo: Repository, lat: float, lon: float,
                     radius_km: float = 5.0, limit: int = 5) -> list[Hospital]:
    return repo.nearby_hospitals(lat, lon, radius_km, limit)
