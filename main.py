"""
네이버 뉴스 수집 시스템 - 통합 묶음 실행 스크립트 (Master Pipeline)

방식: 
    python main.py
    
위 명령어 하나로 
1. config.json에 정의된 모든 키워드를 대상으로 unified_crawler.py 수집 파이프라인이 실행됩니다.
2. 수집이 끝나면 자동으로 clustering.py 파이프라인이 실행되어
3. 문서 임베딩 -> 클러스터링 -> 계층형 군집 대표 기사 추출 -> 시각화(이미지 3장)까지 한 번에 완료됩니다.
"""

import json
import os
import sys
import logging

from unified_crawler import run_pipeline as run_unified_pipeline
from clustering import run_pipeline as run_clustering_pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

def load_config(config_path: str = CONFIG_PATH) -> dict:
    if not os.path.exists(config_path):
        logging.error(f"❌ 설정 파일을 찾을 수 없습니다: {config_path}")
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    # 필수 필드 검증
    api_config = config.get("api", {})
    if not api_config.get("client_id") or api_config.get("client_id") == "YOUR_CLIENT_ID":
        logging.error("❌ config.json에 네이버 API Client ID를 입력해 주세요.")
        sys.exit(1)

    if not api_config.get("client_secret") or api_config.get("client_secret") == "YOUR_CLIENT_SECRET":
        logging.error("❌ config.json에 네이버 API Client Secret을 입력해 주세요.")
        sys.exit(1)

    return config

def main():
    print("=" * 60)
    print("  🚀 핵심 뉴스 통합 파이프라인 (수집 -> 클러스터링 -> 시각화) 시작")
    print("=" * 60)
    
    config = load_config()
    keywords = config.get("keywords", [])
    
    if not keywords:
        logging.error("❌ 검색할 키워드가 없습니다. config.json에 keywords를 추가해 주세요.")
        sys.exit(1)
        
    print(f"\n[STEP 1] 뉴스 통합 스크래핑 파이프라인 가동 (키워드: {', '.join(keywords)})")
    run_unified_pipeline(keywords)
    
    print(f"\n[STEP 2] 뉴스 군집화 및 AI 기반 이슈 시각화 파이프라인 가동")
    # clustering 모듈은 cache 폴더의 crawled_merged_news.json을 비롯한 모든 json을 읽어서 처리
    run_clustering_pipeline()
    
    print("\n" + "=" * 60)
    print("  🎉 모든 파이프라인이 성공적으로 완료되었습니다!")
    print("  - 병합된 수집 원본: cache/crawled_merged_news.json")
    print("  - 주제별 그룹화 리포트: cache/clustered_result.json")
    print("  - 시각화 이미지 3종: cache/cluster_bar.png, similarity_hist.png, cluster_scatter.png")
    print("=" * 60)

if __name__ == "__main__":
    main()
