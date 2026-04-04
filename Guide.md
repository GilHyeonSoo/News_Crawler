# 뉴스 수집/클러스터링 운영 가이드 (중복 방지 + 2시간 배치)

## 1) 목표

- 매일 `20:00 ~ 다음날 06:00` 구간에서 `2시간 간격`으로 뉴스 수집 및 저장
- 실행 시각 예시(KST): `20:00, 22:00, 00:00, 02:00, 04:00, 06:00`
- DB에 같은 기사가 반복 저장되는 문제를 최소화
- 실패/재실행이 있어도 데이터 정합성이 깨지지 않는 구조(idempotent) 확보

---

## 2) 왜 중복이 많이 생기는가

현재 구조에서 중복이 생기는 핵심 원인:

1. 시간 범위 겹침
- 지금 필터는 `어제 20:00 ~ 오늘 06:00` 고정 범위라, 2시간마다 실행하면 같은 기사를 계속 다시 읽게 됨.

2. 멀티 소스 중복
- Google RSS, Naver API에서 동일 기사가 서로 다른 URL/제목 형태로 중복 유입됨.

3. URL 변형
- 추적 파라미터(`utm_*`), 리다이렉트, 모바일/PC URL 차이로 사실상 같은 기사인데 다른 URL로 저장될 수 있음.

4. 재시도/재실행
- 배치 실패 후 재실행 시 같은 배치 데이터가 다시 insert될 수 있음.

---

## 3) 중복 방지 전략 (권장: 3단계)

## 3.1 런타임(코드) 중복 제거

- 이미 있는 `link + title` 중복 제거는 유지
- 추가 권장:
- URL 정규화 후 비교
- 제목 정규화 후 비교

정규화 예시:

1. URL 정규화
- 스킴/호스트 소문자
- `utm_*`, `fbclid` 같은 추적 파라미터 제거
- 끝 `/` 통일
- Google 뉴스 중간 URL은 실제 원문 URL로 디코딩 후 비교

2. 제목 정규화
- HTML 태그 제거
- 연속 공백 축소
- 따옴표/특수문자 통일

---

## 3.2 DB 레벨 idempotent upsert

핵심은 "같은 데이터가 다시 들어와도 update만 되고 row가 늘지 않게" 만드는 것.

권장 인덱스:

```sql
create unique index if not exists ux_articles_url on public.articles (url);
```

현재 코드처럼:

```python
upsert(..., on_conflict="url")
```

을 유지하면 재실행 중복은 크게 줄어듦.

추가 권장(강력):

- `canonical_url` 컬럼 추가 후 unique
- `content_hash`(예: sha256) 컬럼 추가 후 unique 또는 보조 인덱스

```sql
alter table public.articles add column if not exists canonical_url text;
alter table public.articles add column if not exists content_hash text;
create unique index if not exists ux_articles_canonical_url on public.articles (canonical_url);
create index if not exists idx_articles_content_hash on public.articles (content_hash);
```

---

## 3.3 후처리 중복 통합(선택, 고급)

URL이 달라도 사실상 같은 기사인 경우를 위한 단계:

1. 같은 시간대(예: 6시간) 기사끼리 제목/본문 유사도 계산
2. 유사도 임계값 이상이면 중복 플래그 지정
3. 대표기사 1건만 `is_representative=true`로 유지

권장 기준:
- 제목 유사도 높고
- 본문 임베딩 코사인 유사도 `>= 0.95`이면 동일 기사 후보

---

## 4) 배치 스케줄 구조 (20:00~06:00, 2시간)

## 4.1 가장 중요한 변경

현재처럼 "고정 시간 창(어제 20:00~오늘 06:00)"이 아니라,  
"마지막 성공 실행 시각 이후" 기준으로 증분 수집해야 함.

권장 윈도우:
- `window_start = last_success_at - 10분`
- `window_end = now`

10분 오버랩을 두는 이유:
- 공급자 지연 반영
- 지연 발행 기사 누락 방지

중복은 DB upsert로 흡수.

## 4.2 실행 상태 테이블 추가

```sql
create table if not exists public.pipeline_runs (
  id bigserial primary key,
  pipeline_name text not null,
  window_start timestamptz not null,
  window_end timestamptz not null,
  status text not null, -- running/success/failed
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  error_message text
);

create index if not exists idx_pipeline_runs_name_started
on public.pipeline_runs (pipeline_name, started_at desc);
```

이 테이블로 `last_success_at` 조회해서 다음 윈도우 계산.

## 4.3 동시 실행 방지

배치가 겹치면 중복/경합이 커짐. 잠금이 필요함.

옵션:
- OS lock file(`flock`)
- DB advisory lock

`cron` 예시:

```cron
# 2시간 간격 수집
0 20,22 * * * /usr/bin/flock -n /tmp/news_pipeline.lock /usr/bin/python3 /path/main.py collect >> /path/logs/collect.log 2>&1
0 0,2,4,6 * * * /usr/bin/flock -n /tmp/news_pipeline.lock /usr/bin/python3 /path/main.py collect >> /path/logs/collect.log 2>&1

# 06:10 최종 처리
10 6 * * * /usr/bin/flock -n /tmp/news_pipeline.lock /usr/bin/python3 /path/main.py finalize >> /path/logs/finalize.log 2>&1
```

주의:
- 서버 timezone을 KST로 맞추거나
- UTC 서버면 cron 시간을 UTC로 변환해서 등록

---

## 5) DB 저장 모델 권장

현재 `articles` 단일 테이블로도 운영 가능.  
확장 시 아래 분리를 권장:

1. `articles`
- 원문 단위 저장(중복 최소화)

2. `cluster_snapshots` (신규 권장)
- 실행 시점별 클러스터 결과 스냅샷 저장
- 같은 기사가 시간대마다 다른 클러스터 결과로 나올 수 있으므로 이력 보관 가능

예시:

```sql
create table if not exists public.cluster_snapshots (
  id bigserial primary key,
  run_id bigint references public.pipeline_runs(id),
  keyword text not null,
  representative_url text not null,
  cluster_size integer,
  created_at timestamptz not null default now()
);

create index if not exists idx_cluster_snapshots_run_keyword
on public.cluster_snapshots (run_id, keyword);
```

---

## 6) 운영 체크리스트

매 실행마다 확인:

1. 수집 수
- 원본 수집 건수
- 중복 제거 후 건수
- 빈 본문 제거 후 건수

2. DB 저장 수
- upsert 시도 건수
- 실제 신규/갱신 건수

3. 실패 건
- 본문 추출 실패 건수
- API 호출 실패 건수

4. 클러스터 결과
- 생성된 클러스터 개수
- 키워드별 대표기사 수

---

## 7) 바로 적용할 최소 변경 순서

1. `articles.url UNIQUE` 확인
2. 파이프라인 시간 필터를 증분 윈도우 기반으로 변경
3. 실행 상태 테이블(`pipeline_runs`) 추가
4. 배치 잠금(`flock` 또는 advisory lock) 적용
5. 로그/알림(실패 시) 추가

---

## 8) 현실적인 운영 권장안

- 1주차: 현재 구조 + URL unique upsert + 증분 윈도우로 전환
- 2주차: canonical_url/content_hash 추가
- 3주차: near-duplicate(유사도 기반) 후처리 도입

이 순서가 리스크가 가장 낮고, 빠르게 안정화됨.
