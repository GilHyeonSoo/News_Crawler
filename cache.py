"""
JSON 캐시 저장/로드 모듈

수집한 뉴스 기사 데이터를 JSON 파일로 캐시하여 저장하고,
이전에 저장된 캐시를 불러오는 기능을 제공합니다.
"""

import json
import os
import re
from datetime import datetime
from typing import Optional


class NewsCache:
    """뉴스 기사 JSON 캐시 관리 클래스"""

    def __init__(self, cache_dir: str = "./cache"):
        """
        캐시 매니저 초기화

        Args:
            cache_dir: 캐시 파일 저장 디렉토리 경로 (기본: ./cache)
        """
        self.cache_dir = cache_dir
        self._ensure_cache_dir()

    def _ensure_cache_dir(self):
        """캐시 디렉토리가 없으면 생성"""
        os.makedirs(self.cache_dir, exist_ok=True)

    def _sanitize_filename(self, keyword: str) -> str:
        """
        키워드를 파일명으로 사용할 수 있도록 정리

        Args:
            keyword: 원본 키워드

        Returns:
            str: 파일명에 안전한 문자열
        """
        # 파일명에 사용할 수 없는 문자 제거, 공백은 언더스코어로 대체
        sanitized = re.sub(r'[\\/*?:"<>|]', "", keyword)
        sanitized = sanitized.replace(" ", "_")
        return sanitized

    def _generate_filename(self, keyword: str, source: str = "naver") -> str:
        """
        키워드, 소스, 타임스탬프 기반 파일명 생성

        Args:
            keyword: 검색 키워드
            source: 뉴스 소스 (naver, google 등)

        Returns:
            str: 캐시 파일명 (예: 인공지능_naver_20260322_194000.json)
        """
        sanitized = self._sanitize_filename(keyword)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{sanitized}_{source}_{timestamp}.json"

    def save(self, keyword: str, data: dict, source: str = "naver") -> str:
        """
        검색 결과를 JSON 파일로 저장

        Args:
            keyword: 검색 키워드
            data: API 응답 데이터
            source: 뉴스 소스 (naver, google 등)

        Returns:
            str: 저장된 파일의 전체 경로
        """
        filename = self._generate_filename(keyword, source)
        filepath = os.path.join(self.cache_dir, filename)

        # 메타데이터 추가
        cache_data = {
            "meta": {
                "keyword": keyword,
                "source": source,
                "cached_at": datetime.now().isoformat(),
                "total_results": data.get("total", 0),
                "display": data.get("display", 0),
                "start": data.get("start", 1),
            },
            "articles": data.get("items", []),
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)

        return filepath

    def load(self, filepath: str) -> Optional[dict]:
        """
        특정 캐시 파일 로드

        Args:
            filepath: 캐시 파일 경로

        Returns:
            dict: 캐시 데이터 또는 None (파일이 없을 경우)
        """
        if not os.path.exists(filepath):
            return None

        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)

    def load_latest(self, keyword: str, source: str = None) -> Optional[dict]:
        """
        특정 키워드의 가장 최근 캐시 파일 로드

        Args:
            keyword: 검색 키워드
            source: 선택적 소스 필터 (naver, google 등)

        Returns:
            dict: 캐시 데이터 또는 None (캐시가 없을 경우)
        """
        sanitized = self._sanitize_filename(keyword)
        matching_files = []

        for filename in os.listdir(self.cache_dir):
            if filename.startswith(sanitized) and filename.endswith(".json"):
                if source:
                    # 파일명 예: 키워드_소스_타임스탬프.json
                    parts = filename.replace(".json", "").split("_")
                    # 적어도 키워드, 소스, 날짜, 시간 4부분은 있어야 함
                    if len(parts) >= 4 and parts[-3] != source:
                        continue
                matching_files.append(filename)

        if not matching_files:
            return None

        # 파일명의 타임스탬프 기준으로 정렬하여 최신 파일 선택
        matching_files.sort(reverse=True)
        latest_file = os.path.join(self.cache_dir, matching_files[0])

        return self.load(latest_file)

    def list_cached(self) -> list[dict]:
        """
        캐시된 파일 목록 반환

        Returns:
            list: 캐시 파일 정보 딕셔너리 리스트
                  각 항목: {"filename": str, "path": str, "size_kb": float}
        """
        cached_files = []

        if not os.path.exists(self.cache_dir):
            return cached_files

        for filename in sorted(os.listdir(self.cache_dir)):
            if filename.endswith(".json"):
                filepath = os.path.join(self.cache_dir, filename)
                size_kb = os.path.getsize(filepath) / 1024

                cached_files.append({
                    "filename": filename,
                    "path": filepath,
                    "size_kb": round(size_kb, 2),
                })

        return cached_files
