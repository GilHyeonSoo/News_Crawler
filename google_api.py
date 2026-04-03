"""
구글 뉴스 API (RSS) 클라이언트 모듈

구글 뉴스 RSS 피드를 파싱하여 네이버 API와 동일한 인터페이스로 뉴스 기사를 반환합니다.
RSS 엔드포인트: https://news.google.com/rss/search?q={query}&hl=ko&gl=KR&ceid=KR:ko
"""

import time
import feedparser
from datetime import datetime


class GoogleNewsAPI:
    """구글 뉴스 RSS 클라이언트"""

    BASE_URL = "https://news.google.com/rss/search"

    def __init__(self):
        """API 클라이언트 초기화 (구글 뉴스는 인증키가 필요 없음)"""
        pass

    def search_news(
        self,
        query: str,
        display: int = 10,
        start: int = 1,
        sort: str = "date",
    ) -> dict:
        """
        뉴스 검색 RSS 호출 (네이버 API와 시그니처 호환)

        Args:
            query: 검색 키워드
            display: 한 번에 표시할 결과 수 (최대 약 100개 지원)
            start: 검색 시작 위치 (RSS 피드에서는 페이징 방식을 파라미터로 명확히 지원하지 않아 무시됨)
            sort: 정렬 기준 ('date' 또는 'sim'이나 RSS에서는 구글의 자체 연관도/최신 복합 정렬이 기본 적용됨)

        Returns:
            dict: API 응답 데이터 (네이버 API 응답 포맷인 items, total 등과 호환되도록 구성)

        Raises:
            GoogleAPIError: RSS 파싱 실패 시
        """
        # 정렬 패러미터 매핑 (구글 뉴스 RSS 파라미터에서는 한계가 있으나 기본 URL 사용,
        # 네이버와 포맷을 맞추기 위한 인터페이스 유지)
        params = f"?q={query}&hl=ko&gl=KR&ceid=KR:ko"
        feed_url = self.BASE_URL + params

        # feedparser를 사용하여 RSS 다운로드 및 파싱
        # (bozo 비트가 세팅되어있더라도 에러가 심각하지 않은 경우 데이터는 파싱됨)
        feed = feedparser.parse(feed_url)

        if getattr(feed, 'bozo', 0) and isinstance(feed.bozo_exception, Exception):
            # 일부 치명적이지 않은 워닝은 패스
            # 심각할 경우
            pass

        if not feed.entries and hasattr(feed, 'status') and feed.status != 200:
            raise GoogleAPIError(f"API 호출 실패 (HTTP {getattr(feed, 'status', 'Unknown')}): 피드를 가져올 수 없습니다.")

        items = []
        # display 수만큼 슬라이싱
        # 구글 RSS는 보통 한번에 100개 정도 내려옵니다.
        # start 패러미터를 흉내내기 위해 (start - 1) 부터 가져오도록 처리 (start는 1-based)
        start_idx = max(0, start - 1)
        end_idx = start_idx + display
        entries_to_process = feed.entries[start_idx:end_idx]

        for entry in entries_to_process:
            # 네이버 API 결과 포맷으로 매핑
            pub_date_str = entry.get('published', '')
            try:
                # 구글 RSS 날짜 형식 예: Sun, 22 Mar 2026 11:30:00 GMT
                parsed_date = datetime.strptime(pub_date_str, "%a, %d %b %Y %H:%M:%S %Z")
                pub_date_str = parsed_date.strftime("%a, %d %b %Y %H:%M:%S +0000")
            except Exception:
                pass 

            item = {
                "title": entry.get("title", ""),
                "originallink": entry.get("link", ""),
                "link": entry.get("link", ""), 
                "description": entry.get("description", ""), 
                "pubDate": pub_date_str
            }
            items.append(item)

        total = len(feed.entries)

        return {
            "lastBuildDate": feed.feed.get("updated", ""),
            "total": total,
            "start": start,
            "display": len(items),
            "items": items
        }

    def search_news_all_keywords(
        self,
        keywords: list[str],
        display: int = 10,
        start: int = 1,
        sort: str = "date",
        delay: float = 0.5,
    ) -> dict[str, dict]:
        """
        여러 키워드에 대해 순차적으로 구글 뉴스 검색
        """
        results = {}

        for i, keyword in enumerate(keywords):
            try:
                print(f"  🔍 (Google) '{keyword}' 검색 중...")
                data = self.search_news(query=keyword, display=display, start=start, sort=sort)
                results[keyword] = data
                article_count = len(data.get("items", []))
                print(f"     ✅ {article_count}건 수집 완료")

                if i < len(keywords) - 1:
                    time.sleep(delay)

            except GoogleAPIError as e:
                print(f"     ❌ '{keyword}' 검색 실패: {e}")
                results[keyword] = {"error": str(e), "items": []}
            except Exception as e:
                print(f"     ❌ '{keyword}' 검색 중 구문 에러: {e}")
                results[keyword] = {"error": str(e), "items": []}

        return results


class GoogleAPIError(Exception):
    """구글 뉴스 API 호출 커스텀 에러"""
    pass
