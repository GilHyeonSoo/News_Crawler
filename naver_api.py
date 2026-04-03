"""
네이버 뉴스 검색 API 클라이언트 모듈

네이버 Open API를 사용하여 뉴스 기사를 검색합니다.
API 엔드포인트: https://openapi.naver.com/v1/search/news.json
"""

import requests
import time
from typing import Optional


class NaverNewsAPI:
    """네이버 뉴스 검색 API 클라이언트"""

    BASE_URL = "https://openapi.naver.com/v1/search/news.json"

    def __init__(self, client_id: str, client_secret: str):
        """
        API 클라이언트 초기화

        Args:
            client_id: 네이버 개발자센터에서 발급받은 Client ID
            client_secret: 네이버 개발자센터에서 발급받은 Client Secret
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self.headers = {
            "X-Naver-Client-Id": self.client_id,
            "X-Naver-Client-Secret": self.client_secret,
        }

    def search_news(
        self,
        query: str,
        display: int = 10,
        start: int = 1,
        sort: str = "date",
    ) -> dict:
        """
        뉴스 검색 API 호출

        Args:
            query: 검색 키워드 (UTF-8)
            display: 한 번에 표시할 결과 수 (1~100, 기본값 10)
            start: 검색 시작 위치 (1~1000, 기본값 1)
            sort: 정렬 기준 ('date'=날짜순, 'sim'=정확도순)

        Returns:
            dict: API 응답 데이터 (items, total, start, display 포함)

        Raises:
            NaverAPIError: API 호출 실패 시
        """
        # 파라미터 유효성 검사
        display = max(1, min(100, display))
        start = max(1, min(1000, start))
        if sort not in ("date", "sim"):
            sort = "date"

        params = {
            "query": query,
            "display": display,
            "start": start,
            "sort": sort,
        }

        try:
            response = requests.get(
                self.BASE_URL,
                headers=self.headers,
                params=params,
                timeout=10,
            )

            # HTTP 에러 코드 처리
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 401:
                raise NaverAPIError(
                    "인증 실패: Client ID 또는 Client Secret이 올바르지 않습니다."
                )
            elif response.status_code == 429:
                raise NaverAPIError(
                    "API 호출 한도 초과: 잠시 후 다시 시도해 주세요."
                )
            else:
                raise NaverAPIError(
                    f"API 호출 실패 (HTTP {response.status_code}): {response.text}"
                )

        except requests.exceptions.Timeout:
            raise NaverAPIError("API 요청 시간 초과 (10초)")
        except requests.exceptions.ConnectionError:
            raise NaverAPIError("네트워크 연결 실패: 인터넷 연결을 확인해 주세요.")
        except requests.exceptions.RequestException as e:
            raise NaverAPIError(f"API 요청 중 오류 발생: {str(e)}")

    def search_news_all_keywords(
        self,
        keywords: list[str],
        display: int = 10,
        start: int = 1,
        sort: str = "date",
        delay: float = 0.5,
    ) -> dict[str, dict]:
        """
        여러 키워드에 대해 순차적으로 뉴스 검색

        Args:
            keywords: 검색할 키워드 리스트
            display: 한 번에 표시할 결과 수
            start: 검색 시작 위치
            sort: 정렬 기준
            delay: 각 호출 간 대기 시간(초) - API 호출 제한 방지

        Returns:
            dict: {키워드: API 응답 데이터} 형태의 딕셔너리
        """
        results = {}

        for i, keyword in enumerate(keywords):
            try:
                print(f"  🔍 '{keyword}' 검색 중...")
                data = self.search_news(query=keyword, display=display, start=start, sort=sort)
                results[keyword] = data
                article_count = len(data.get("items", []))
                print(f"     ✅ {article_count}건 수집 완료")

                # API 호출 제한 방지를 위한 대기 (마지막 키워드 제외)
                if i < len(keywords) - 1:
                    time.sleep(delay)

            except NaverAPIError as e:
                print(f"     ❌ '{keyword}' 검색 실패: {e}")
                results[keyword] = {"error": str(e), "items": []}

        return results


class NaverAPIError(Exception):
    """네이버 API 호출 관련 커스텀 에러"""
    pass
