# 뉴스 모닝 브리핑 프로젝트 - Supabase 데이터베이스 설계안

본 문서는 파이썬 기반 뉴스 수집/클러스터링 파이프라인(`unified_crawler.py`, `clustering.py`)과 완벽히 연동되는 **Supabase(PostgreSQL)** 데이터베이스 스키마 설계안입니다. 

팀원이 제안한 기존 `supabase.pdf` 설계의 문제점을 분석하고, 이를 우리 실제 파이프라인 구조에 맞게 수정한 최종 버전을 설명합니다.

---

## 1. 기존 설계안(supabase.pdf)의 문제점 및 수정 사항

기존 설계안은 "모닝 브리핑"이라는 큰 틀은 잡혀 있으나, **현재 우리가 파이썬으로 구현한 통합 크롤러 및 클러스터링 파이프라인의 실 데이터 구조**와 맞지 않는 부분들이 있습니다.

### 🔴 문제점 1: 기사가 수집된 "검색 키워드"와 "발행 시간" 누락
- **기존:** `raw_articles` 테이블에 `source`, `title`, `content`, `url`만 존재합니다.
- **실제 구현:** 우리 크롤러는 특정 키워드(`keyword`)를 기반으로 검색을 수행하며, 엄격한 시간 필터링(19:00~06:00)을 위해 기사의 `pubDate` 정보를 추적합니다.
- **수정:** `raw_articles` 테이블에 `keyword`와 `pub_date` 컬럼을 필수로 추가해야 합니다.

### 🔴 문제점 2: 클러스터링(군집화) 결과 맵핑 부재
- **기존:** `summaries` 테이블의 `reference_urls`에 단순히 원본 링크를 배열로 박아 넣는 형태입니다.
- **실제 구현:** 우리 코드는 기사들을 계층형 군집화(Agglomerative Clustering)하여 클러스터를 만들고, 그중 본문이 가장 긴 기사를 **"대표 기사"**로 뽑습니다.
- **수정:** 정규화(Normalization)를 위해 `clusters` 테이블을 신설하고, `raw_articles`에 `cluster_id` FK(외래키)를 두어, 어떤 원본 기사들이 같은 군집에 묶였는지 DB 레벨에서 명확히 추적해야 합니다.

### 🔴 문제점 3: AI 요약(Summaries) 테이블의 불일치
- **기존:** `summary_json` 컬럼에 3줄 요약이 무조건 들어간다고 가정되어 있습니다.
- **실제 구현:** 현재 파이프라인은 '본문이 가장 긴 기사'를 대표 기사로 추출(`clustered_result.json`)하는 단계까지 구현되어 있습니다. AI 3줄 요약은 별도의 LLM 프롬프트 파이프라인으로 처리해야 하므로, 테이블을 유연하게 설계해야 합니다.

---

## 2. 최종 데이터베이스 스키마 (Supabase)

우리의 Python 자동화 파이프라인과 완벽히 호환되도록 재설계한 스키마입니다.

### 2.1. 기사 원본 및 임베딩 (Raw Articles & Embeddings)
우리 통합 크롤러가 직접 데이터를 적재할 핵심 테이블입니다.

**[Table: `raw_articles`]**
| 컬럼명 | 타입 | 제약 조건 | 설명 |
|---|---|---|---|
| `id` | uuid | PK, Default: uuid_v4 | 기사 고유 식별자 |
| `keyword` | text | Not Null | 검색된 키워드 (예: "인공지능", "주요이슈") |
| `source_type` | text | Not Null | 크롤링 출처 ("Google_Top", "Naver_Sim" 등) |
| `title` | text | Not Null | 기사 제목 |
| `content` | text | Not Null | 스크래핑된 본문 추출 데이터 (`fullText`) |
| `url` | text | Unique, Not Null | 기사 원문 링크 (중복 제거용) |
| `pub_date` | timestamptz | Not Null | 실제 기사 발행 시간 (크롤러의 KST 파싱값) |
| `embedding` | vector(1536) | Nullable | OpenAI `text-embedding-3-small` 임베딩 벡터 |
| `cluster_id` | uuid | FK (`clusters.id`), Nullable | 소속된 클러스터 ID (수집 시 표기 불가, 클러스터링 후 업데이트) |
| `is_representative`| boolean | Default: false | 해당 클러스터의 대표 기사(본문 가장 김) 여부 (순환 참조 방지용) |
| `created_at` | timestamptz | Default: now() | DB 수집/저장 시간 |

- **PgVector 인덱스:** 임베딩이 완료된 기사들에 대한 빠른 군집화를 위해 HNSW 인덱스를 설정합니다.
  ```sql
  CREATE INDEX ON raw_articles USING hnsw (embedding vector_cosine_ops);
  ```

### 2.2. 클러스터링 및 대표 요약 (Clusters & Summaries)
AI가 묶어준 군집 결과와 모닝 브리핑용 요약을 담는 테이블입니다.

**[Table: `clusters`]**
| 컬럼명 | 타입 | 제약 조건 | 설명 |
|---|---|---|---|
| `id` | uuid | PK, Default: uuid_v4 | 클러스터 고유 식별자 |
| `keyword` | text | Not Null | 해당 클러스터의 주제/키워드 |
| `ai_summary` | jsonb | Nullable | LLM을 거친 최종 요약 (제목, 3줄 요약 등) |
| `created_at` | date | Default: current_date | 클러스터링 기반 날짜 (모닝 브리핑 발송 쿼리용) |

### 2.3. 유저 및 알림 발송 (Users & Delivery)
기존 팀원의 아이디어를 수용하되, 모닝 브리핑 구조에 맞게 최적화합니다.

**[Table: `profiles`]**
| 컬럼명 | 타입 | 제약 조건 | 설명 |
|---|---|---|---|
| `id` | uuid | PK, FK (auth.users) | Supabase Auth 유저 ID |
| `email` | text | Unique, Not Null | 사용자 이메일 |
| `keywords` | text[] | Default: '{}' | 사용자가 구독 신청한 키워드 목록 |
| `delivery_time`| time | Default: '08:00' | 알림 수신 시간 (KST 기준) |

**[Table: `delivery_logs`]**
| 컬럼명 | 타입 | 제약 조건 | 설명 |
|---|---|---|---|
| `id` | uuid | PK | 로그 고유 ID |
| `user_id` | uuid | FK (`profiles.id`) | 수신 유저 ID |
| `delivered_at` | timestamptz | Default: now() | 실제 테이블 저장/발송 시간 |

**[Table: `delivery_log_items`]** *(배열 대신 정규화 구현)*
| 컬럼명 | 타입 | 제약 조건 | 설명 |
|---|---|---|---|
| `id` | uuid | PK | 매핑 고유 ID |
| `delivery_log_id`| uuid | FK (`delivery_logs.id`) | 발송 로그 (ON DELETE CASCADE) |
| `cluster_id` | uuid | FK (`clusters.id`) | 실제 발송된 클러스터(브리핑) ID |

---

## 3. 파이프라인과 DB 연동 프로세스 제안

Supabase가 구축되면 현재 로컬 `.json` 캐시로 저장되는 데이터를 아래 순서로 연동해야 합니다.

1. **`unified_crawler.py` (매일 아침 06:05 실행)**
   - 3개 소스 크롤링 및 중복/시간 필터링, 본문 추출 수행.
   - 결과를 `raw_articles` 테이블에 INSERT (임베딩과 클러스터는 비워둠).
2. **`clustering.py` (매일 아침 06:10 실행)**
   - `raw_articles`에서 `embedding`이 없는 기사를 가져와 OpenAI 임베딩 수행 후 DB UPDATE.
   - 임베딩 값들을 이용해 클러스터링(Cosine Similarity) 수행.
   - 파생된 집단 개수만큼 `clusters` 테이블에 새 그룹을 INSERT.
   - 묶인 `raw_articles`들의 `cluster_id` FK를 업데이트하고, 이 중 가장 본문이 긴 기사의 `is_representative`를 `true`로 설정.
3. **요약 및 발송 (향후 구현 확장)**
   - `clusters` 테이블 정보를 읽어 LLM 요약 진행.
   - `profiles`의 `delivery_time`에 맞춰 매일 아침 유저별 키워드 리포트 발송 (`delivery_logs` 기록).

이 스키마와 자동화 흐름은 현재 우리가 작성한 코드의 성능과 기능을 극대화하고, 확장성 있는 모닝 브리핑 서비스를 완성하는 기반이 됩니다.

---

## 4. Supabase 연동 실행 방법 (현재 코드 반영)

`unified_crawler.py` 실행 시, 로컬 캐시 저장 후 `public.articles` 테이블로 upsert를 시도합니다.

### 4.1 필수 환경 변수

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

선택 변수:

- `SUPABASE_ARTICLES_TABLE` (기본값: `articles`)
- `SUPABASE_ARTICLES_CONFLICT_COL` (기본값: `url`)

샘플은 `.env.example` 파일을 참고하세요.

### 4.2 적재 컬럼 매핑

크롤러 기사 데이터는 아래 컬럼으로 upsert 됩니다.

- `keyword`
- `source_type`
- `title`
- `content` (`fullText` 매핑)
- `url`
- `pub_date`

중복 방지를 위해 `url`에 `UNIQUE` 인덱스를 권장합니다.

### 4.3 클러스터링 결과 자동 업로드

`clustering.py` 실행 후 생성되는 `cache/clustered_result.json`도 Supabase upsert를 시도합니다.

기본 테이블:

- `SUPABASE_CLUSTERED_TABLE` 미설정 시 `SUPABASE_ARTICLES_TABLE` 사용
- 기본값은 `articles`

선택 변수:

- `SUPABASE_CLUSTERED_TABLE`
- `SUPABASE_CLUSTERED_CONFLICT_COL` (기본값: `url`)

### 4.4 증분 수집 + 실행 이력 추적

`unified_crawler.py`는 `pipeline_runs` 테이블이 있을 경우 마지막 `success` 실행의 `window_end`를 기준으로
증분 시간창을 자동 계산합니다. (`PIPELINE_WINDOW_OVERLAP_MINUTES` 기본 10분)

필요 SQL:

- `sql/pipeline_runs.sql`

추가 환경 변수:

- `PIPELINE_NAME` (기본값: `unified_crawler`)
- `PIPELINE_WINDOW_OVERLAP_MINUTES` (기본값: `10`)
- `PIPELINE_LOCK_FILE` (기본값: `/tmp/news_pipeline.lock`)

---

## 5. 운영 실행 가이드라인 (야간 누적 수집 + 아침 일괄 처리)

### 5.1 파이프라인 모드

- `python main.py collect`
  - 수집만 수행
  - DB 즉시 적재 없이 `cache/staging/<briefing_date>.json`에 누적
- `python main.py finalize [--date YYYY-MM-DD]`
  - 누적(staging) 데이터를 한 번에 클러스터링
  - 그 이후 DB 적재 수행
- `python main.py full`
  - 기존 일괄 모드(수집 -> 클러스터링)

### 5.2 DB 초기화 (선택)

기존 적재 데이터를 비우고 처음부터 다시 시작하려면:

```sql
truncate table public.articles, public.pipeline_runs restart identity cascade;
```

### 5.3 필수 선행 작업

1. `pipeline_runs` 테이블 생성 SQL 실행
- 파일: `sql/pipeline_runs.sql`

2. `.env` 확인
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- (선택) `PIPELINE_NAME`, `PIPELINE_WINDOW_OVERLAP_MINUTES`, `PIPELINE_LOCK_FILE`
- (선택) `PIPELINE_COLLECTION_START_HOUR=20`, `PIPELINE_COLLECTION_END_HOUR=6`
- (선택) `COLLECTOR_PIPELINE_NAME`, `FINALIZER_PIPELINE_NAME`

### 5.4 수동 점검 실행 (권장)

수집 1회:

```bash
cd /Users/apple/Desktop/News
python3 main.py collect
```

최종 처리 1회:

```bash
cd /Users/apple/Desktop/News
python3 main.py finalize
```

### 5.5 수동 실행 결과 확인

로컬 아티팩트:

- `cache/staging/<briefing_date>.json` (누적 수집본)
- `cache/crawled_merged_news.json` (finalize 입력 병합본)
- `cache/clustered_result.json`
- `cache/similarity_debug_log.json`

DB 확인:

```sql
select count(*) as articles_total from public.articles;
select count(*) as runs_total from public.pipeline_runs;
select id, pipeline_name, status, window_start, window_end, started_at, finished_at
from public.pipeline_runs
order by id desc
limit 20;
```

### 5.6 자동 스케줄 등록 (KST 기준)

목표 스케줄:

- 수집(collect): `20:00, 22:00, 00:00, 02:00, 04:00, 06:00`
- 최종처리(finalize): `06:10`

로그 디렉터리 생성:

```bash
mkdir -p /Users/apple/Desktop/News/logs
```

`crontab -e`에 아래 추가:

```cron
SHELL=/bin/bash
PATH=/usr/local/bin:/usr/bin:/bin
CRON_TZ=Asia/Seoul

# 2시간 간격 누적 수집
0 20,22 * * * /usr/bin/flock -n /tmp/news_main_pipeline.lock /bin/bash -lc 'cd /Users/apple/Desktop/News && /usr/bin/python3 main.py collect >> /Users/apple/Desktop/News/logs/collect.log 2>&1'
0 0,2,4,6 * * * /usr/bin/flock -n /tmp/news_main_pipeline.lock /bin/bash -lc 'cd /Users/apple/Desktop/News && /usr/bin/python3 main.py collect >> /Users/apple/Desktop/News/logs/collect.log 2>&1'

# 06:10 최종 일괄 처리
10 6 * * * /usr/bin/flock -n /tmp/news_main_pipeline.lock /bin/bash -lc 'cd /Users/apple/Desktop/News && /usr/bin/python3 main.py finalize >> /Users/apple/Desktop/News/logs/finalize.log 2>&1'
```

적용 확인:

```bash
crontab -l
```

### 5.7 모니터링

실시간 로그 확인:

```bash
tail -f /Users/apple/Desktop/News/logs/collect.log
tail -f /Users/apple/Desktop/News/logs/finalize.log
```

운영 중 이슈 확인:

- 같은 시간대 잡 겹침 여부 (`flock` 경고)
- `pipeline_runs.status='failed'` 반복 여부
- `staging` 누적 건수와 최종 `articles` 적재 건수 차이
