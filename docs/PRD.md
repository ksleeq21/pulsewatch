# Health Watcher PRD

## 1. 개요

Health Watcher는 Uptime Kuma처럼 대상 서비스의 REST API 또는 HTTP 엔드포인트를 주기적으로 호출하여 서비스 상태를 판정하고, 장애가 지속될 때 담당자에게 알림을 보내는 standalone 모니터링 시스템이다.

시스템은 Docker로 실행 가능해야 하며, REST API와 CLI를 통해 모니터링 대상의 추가, 삭제, 수정, on/off 제어, 상태 조회를 제공한다. 기본 설정은 즉시 사용할 수 있어야 하고, 주요 값은 서비스별 또는 전역 설정으로 수정 가능해야 한다.

## 2. 목표

- 사용자가 간단한 입력만으로 HTTP 기반 헬스체크를 등록할 수 있다.
- 모든 등록 서비스는 기본 1분 주기로 체크된다.
- 체크 결과는 서비스별로 지정된 개수만큼 보존된다.
- 연속 실패 횟수와 알림 backoff 정책을 통해 알림 노이즈를 줄인다.
- REST API와 CLI를 모두 제공하여 자동화와 수동 운영을 모두 지원한다.
- Docker 기반 standalone 배포가 가능하다.

## 3. 비목표

- 대규모 APM, tracing, metric 수집 시스템을 대체하지 않는다.
- Prometheus 수준의 time-series query 기능은 MVP 범위에 포함하지 않는다.
- 복잡한 인증 플로우, 브라우저 기반 synthetic test, multi-step scenario test는 초기 범위에서 제외한다.
- Slack, SMS, PagerDuty 등 다중 알림 채널은 확장 가능하게 설계하되 MVP에서는 실제 외부 발송 기능을 구현하지 않는다. 이메일 발송은 추후 구현을 위한 stub interface와 notification log 기록까지만 포함한다.

## 4. 대상 사용자

- 소규모 서비스 운영자
- 내부 API를 운영하는 개발팀
- Docker 기반으로 간단한 모니터링 서버를 배포하려는 DevOps 담당자
- cron, curl, 스크립트 기반 점검을 중앙화하려는 팀

## 5. 핵심 사용 시나리오

### 5.1 서비스 등록

사용자는 REST API 또는 CLI로 다음 중 하나의 방식으로 서비스를 등록한다.

- 단순 URL 등록
- HTTP 요청 구조를 JSON으로 등록
- 기존 curl 명령을 입력하여 등록

등록 후 시스템은 기본 설정에 따라 1분마다 해당 서비스를 호출한다.

### 5.2 상태 판정

시스템은 HTTP status code, 응답 시간, 응답 body의 JSON path 값, 문자열 포함 여부 등을 기준으로 성공/실패를 판단한다.

### 5.3 장애 알림

서비스가 연속 10회 실패하면 서비스에 지정된 모든 담당자에게 알림 리포트를 보낼 수 있도록 notification event를 생성한다. MVP에서는 실제 이메일을 발송하지 않고 email sender stub이 발송 예정 payload를 생성하고 notification log에 기록한다. 알림 생성 후에는 최근 10회 실패 기록을 리포트 payload에 첨부하고, 동일 incident의 다음 알림 시각을 backoff 정책으로 계산한다. 이 방식으로 매분 반복 알림이 발생하지 않도록 한다.

알림은 다음 backoff 정책을 따른다.

- 최초 알림: 연속 10회 실패 시
- 이후 알림: 10분 후
- 다음 알림: 20분 후
- 다음 알림: 1시간 후
- 다음 알림: 3시간 후
- 이후: 3시간마다 반복

### 5.4 복구 알림

장애 상태였던 서비스가 성공 판정을 받으면 incident를 종료하고, 설정에 따라 모든 담당자에게 복구 알림 event를 생성한다. MVP에서는 복구 이메일도 stub 처리한다.

## 6. 기능 요구사항

### 6.1 모니터링 대상 관리

시스템은 REST API와 CLI로 다음 기능을 제공해야 한다.

- 모니터링 대상 추가
- 모니터링 대상 삭제
- 모니터링 대상 수정
- 모니터링 on/off
- 전체 대상 목록 조회
- 단일 대상 상세 조회
- 최근 체크 결과 조회
- 현재 장애 상태 조회

필수 필드:

- `name`: 서비스 이름
- `request.url`: URL
- `request.method`: HTTP method, 기본값 `GET`
- `owners`: 담당자 목록. 서비스별로 여러 명을 지정할 수 있으며, 각 담당자는 최소 `email`을 가진다.
- `enabled`: 모니터링 활성화 여부, 기본값 `true`

선택 필드:

- `interval_seconds`: 체크 주기, 기본값 `60`
- `timeout_seconds`: 요청 timeout, 기본값 `10`
- `failure_threshold`: 연속 실패 알림 기준, 기본값 `10`
- `retention_count`: 서비스별 결과 보존 개수, 기본값 `1440`
- `headers`
- `query`
- `body`
- `expected_status`
- `expected_json`
- `expected_text`
- `max_response_time_ms`
- `tags`

### 6.2 입력 방식

입력 방식은 단순성과 자동화 가능성을 우선한다. MVP에서는 JSON을 canonical format으로 사용하고, curl과 CSV는 편의 입력 방식으로 지원한다.

### 6.2.1 권장 입력: JSON

JSON은 REST API, CLI, 파일 import/export에서 공통으로 사용하는 표준 형식이다.

```json
{
  "name": "billing-api",
  "enabled": true,
  "owners": [
    { "email": "primary@example.com", "name": "Primary Owner", "role": "primary" },
    { "email": "secondary@example.com", "name": "Secondary Owner", "role": "secondary" }
  ],
  "request": {
    "method": "GET",
    "url": "https://billing.example.com/health",
    "headers": {
      "Authorization": "Bearer ${BILLING_HEALTH_TOKEN}"
    },
    "timeout_seconds": 10
  },
  "checks": {
    "expected_status": [200],
    "expected_json": [
      {
        "path": "$.status",
        "operator": "equals",
        "value": "ok"
      }
    ],
    "max_response_time_ms": 3000
  },
  "schedule": {
    "interval_seconds": 60
  },
  "alerting": {
    "failure_threshold": 10,
    "backoff": ["10m", "20m", "1h", "3h"],
    "repeat_after": "3h",
    "notify_on_recovery": true
  },
  "retention": {
    "count": 1440
  },
  "tags": ["prod", "billing"]
}
```

### 6.2.2 편의 입력: curl

운영자가 기존에 쓰던 curl 명령을 그대로 붙여넣을 수 있어야 한다.

예시:

```bash
watcher monitors create-from-curl \
  --name billing-api \
  --owner primary@example.com \
  --owner secondary@example.com \
  -- 'curl -X GET https://billing.example.com/health -H "Authorization: Bearer ${BILLING_HEALTH_TOKEN}"'
```

curl 입력은 내부적으로 JSON request model로 변환한다. 지원 범위는 MVP에서 다음으로 제한한다.

- URL
- method
- headers
- basic body
- timeout

복잡한 shell script, pipe, command substitution, local file upload는 보안과 재현성을 위해 지원하지 않는다.

### 6.2.3 대량 입력: CSV

CSV는 단순 URL 기반 다량 등록용으로 사용한다.

```csv
name,url,method,owners,interval_seconds,failure_threshold,expected_status,tags
billing-api,https://billing.example.com/health,GET,"primary@example.com;secondary@example.com",60,10,200,"prod,billing"
search-api,https://search.example.com/health,GET,"search-primary@example.com;search-secondary@example.com",60,10,200,"prod,search"
```

CSV는 복잡한 JSON body나 JSON path 검증에는 적합하지 않으므로, 고급 체크는 JSON import를 사용한다.

### 6.3 체크 실행

시스템은 enabled 상태인 모든 모니터링 대상을 주기적으로 실행한다.

기본 동작:

- 기본 주기: 60초
- 대상별 주기 override 가능
- timeout 초과는 실패로 기록
- DNS 오류, connection refused, TLS 오류, 5xx, expected check 불일치는 실패로 기록
- 3xx redirect는 설정에 따라 follow 여부를 결정하며 기본값은 follow
- 요청 실행 결과는 성공/실패와 관계없이 저장

결과 필드:

- `monitor_id`
- `checked_at`
- `status`: `success`, `failure`, `timeout`
- `http_status`
- `response_time_ms`
- `error_type`
- `error_message`
- `response_excerpt`
- `check_summary`

### 6.4 상태 판정 방식

MVP에서 지원해야 하는 판정 조건:

- HTTP status code가 기대값에 포함되는지
- 응답 시간이 최대 허용 시간 이내인지
- JSON path 값이 기대 조건을 만족하는지
- 응답 body에 특정 문자열이 포함되는지 또는 포함되지 않는지

JSON path operator:

- `equals`
- `not_equals`
- `exists`
- `not_exists`
- `contains`
- `gt`
- `gte`
- `lt`
- `lte`

여러 조건이 있을 경우 기본값은 AND로 판정한다.

### 6.5 결과 저장

시스템은 서비스별 최근 결과를 지정된 개수만큼 저장한다.

기본 정책:

- `retention_count`: 1440개
- 1분 주기 기준 약 24시간 보존
- 서비스별 retention override 가능
- retention 초과 시 오래된 결과부터 삭제

MVP 저장소:

- standalone 실행을 위해 SQLite를 기본 저장소로 사용한다.
- Docker volume으로 DB 파일을 영속화할 수 있어야 한다.
- 향후 PostgreSQL로 확장 가능하도록 저장소 인터페이스를 분리한다.

### 6.6 알림 정책

알림은 incident 단위로 관리한다.

장애 발생 조건:

- 동일 서비스가 `failure_threshold`회 연속 실패하면 incident를 open한다.
- 기본 `failure_threshold`는 10이다.

알림 event 생성 조건:

- incident open 시 최초 알림 event를 생성한다.
- 최초 알림에는 직전 10회 실패 결과를 포함한다.
- 최초 알림 이후 동일 incident가 계속 open이면 backoff 정책에 따라 재알림 event를 생성한다.
- backoff 재알림에도 직전 10회 실패 결과를 포함한다.
- 성공 체크가 발생하면 incident를 resolved로 변경한다.
- 복구 알림이 활성화된 경우 resolved 알림 event를 생성한다.
- MVP에서는 email sender stub이 모든 담당자별 payload를 생성하고 `NotificationLog`에 `stubbed` 상태로 기록한다.
- 실제 SMTP 전송은 MVP 이후 구현한다.

기본 backoff:

```json
{
  "initial_after_failures": 10,
  "intervals": ["10m", "20m", "1h", "3h"],
  "repeat_after": "3h"
}
```

알림 리포트에 포함할 내용:

- 서비스 이름
- 현재 상태
- 장애 시작 시각
- 최근 10회 실패 내역
- 각 실패의 HTTP status, 오류 메시지, 응답 시간
- 마지막 성공 시각
- 대상 URL
- 담당자 목록
- 대시보드 또는 API 조회 링크

### 6.7 출력 방식

### 6.7.1 REST API 출력

REST API는 JSON을 반환한다.

서비스 목록 예시:

```json
{
  "items": [
    {
      "id": "mon_123",
      "name": "billing-api",
      "enabled": true,
      "current_status": "down",
      "owners": [
        { "email": "primary@example.com", "role": "primary" },
        { "email": "secondary@example.com", "role": "secondary" }
      ],
      "consecutive_failures": 12,
      "last_checked_at": "2026-06-01T10:00:00Z",
      "last_success_at": "2026-06-01T09:48:00Z",
      "open_incident_id": "inc_456"
    }
  ]
}
```

최근 결과 예시:

```json
{
  "monitor_id": "mon_123",
  "results": [
    {
      "checked_at": "2026-06-01T10:00:00Z",
      "status": "failure",
      "http_status": 500,
      "response_time_ms": 183,
      "error_type": "unexpected_status",
      "error_message": "Expected 200, got 500"
    }
  ]
}
```

### 6.7.2 CLI 출력

CLI는 사람이 읽기 쉬운 table 출력을 기본으로 하고, 자동화를 위해 `--json` 옵션을 제공한다.

예시:

```bash
watcher monitors list
watcher monitors get billing-api
watcher monitors results billing-api --limit 10
watcher monitors disable billing-api
watcher monitors enable billing-api
watcher monitors delete billing-api
watcher import monitors.json
watcher export --format json
```

Table 출력 예시:

```text
NAME         STATUS  FAILS  LAST CHECK           RESPONSE  OWNER
billing-api down    12     2026-06-01 10:00:00  183ms     primary@example.com,+1
search-api  up      0      2026-06-01 10:00:00  42ms      search-primary@example.com,+1
```

### 6.7.3 Email Stub 출력

MVP에서는 실제 이메일을 발송하지 않는다. 시스템은 추후 이메일 전송 구현에 사용할 수 있는 subject, recipients, text body, structured payload를 생성하고 notification log에 저장한다.

장애 알림 subject 예시:

```text
[Health Watcher] billing-api is DOWN after 10 consecutive failures
```

복구 알림 subject 예시:

```text
[Health Watcher] billing-api recovered
```

Stub payload 예시:

```json
{
  "channel": "email",
  "status": "stubbed",
  "recipients": ["primary@example.com", "secondary@example.com"],
  "subject": "[Health Watcher] billing-api is DOWN after 10 consecutive failures",
  "incident_id": "inc_456",
  "monitor_id": "mon_123"
}
```

### 6.8 REST API

MVP API:

```text
GET    /health
GET    /api/v1/config
PATCH  /api/v1/config

GET    /api/v1/monitors
POST   /api/v1/monitors
GET    /api/v1/monitors/{id}
PATCH  /api/v1/monitors/{id}
DELETE /api/v1/monitors/{id}

POST   /api/v1/monitors/{id}/enable
POST   /api/v1/monitors/{id}/disable
POST   /api/v1/monitors/{id}/run

GET    /api/v1/monitors/{id}/results
GET    /api/v1/incidents
GET    /api/v1/incidents/{id}

POST   /api/v1/import
GET    /api/v1/export
```

API는 기본적으로 localhost 또는 private network 배포를 전제로 하되, 운영 환경에서는 API token 인증을 제공해야 한다.

### 6.9 CLI

CLI는 REST API client로 동작한다. 동일 서버 컨테이너 내부 또는 외부에서 사용할 수 있어야 한다.

필수 명령:

```text
watcher server start
watcher monitors list
watcher monitors create --file monitor.json
watcher monitors create-from-curl --name NAME --owner EMAIL --owner EMAIL -- CURL
watcher monitors update ID --file monitor.json
watcher monitors delete ID
watcher monitors enable ID
watcher monitors disable ID
watcher monitors run ID
watcher monitors results ID --limit 10
watcher incidents list
watcher import FILE
watcher export --format json
```

CLI 공통 옵션:

- `--server-url`
- `--api-token`
- `--json`
- `--config`

### 6.10 Docker 및 배포

Docker 요구사항:

- 단일 컨테이너로 실행 가능
- SQLite DB를 volume으로 영속화
- 환경 변수로 API token, DB path 설정
- 이메일 전송은 MVP에서 stub 처리하므로 SMTP 환경 변수는 필수가 아니다.
- `/health` endpoint 제공
- graceful shutdown 지원

예시:

```bash
docker run -d \
  --name health-watcher \
  -p 8080:8080 \
  -v watcher-data:/data \
  -e WATCHER_API_TOKEN=change-me \
  health-watcher:latest
```

## 7. 설정

전역 기본값:

```json
{
  "default_interval_seconds": 60,
  "default_timeout_seconds": 10,
  "default_failure_threshold": 10,
  "default_retention_count": 1440,
  "default_backoff": ["10m", "20m", "1h", "3h"],
  "default_repeat_after": "3h",
  "notify_on_recovery": true
}
```

설정 우선순위:

1. 서비스별 설정
2. REST API로 수정된 전역 설정
3. 환경 변수
4. 시스템 기본값

## 8. 데이터 모델

### Monitor

- `id`
- `name`
- `enabled`
- `request`
- `checks`
- `schedule`
- `alerting`
- `owners`
- `retention`
- `tags`
- `created_at`
- `updated_at`

### Owner

- `id`
- `monitor_id`
- `email`
- `name`
- `role`: `primary`, `secondary`, `observer`
- `created_at`

### CheckResult

- `id`
- `monitor_id`
- `checked_at`
- `status`
- `http_status`
- `response_time_ms`
- `error_type`
- `error_message`
- `response_excerpt`
- `raw_summary`

### Incident

- `id`
- `monitor_id`
- `status`: `open`, `resolved`
- `opened_at`
- `resolved_at`
- `consecutive_failures_at_open`
- `last_notified_at`
- `notification_count`
- `next_notify_at`

### NotificationLog

- `id`
- `incident_id`
- `monitor_id`
- `channel`
- `recipient`
- `sent_at`
- `status`: `stubbed`, `sent`, `failed`
- `subject`
- `payload`
- `error_message`

## 9. 상태 전이

```text
healthy
  -> failure count 증가
  -> failure_threshold 도달
  -> incident open
  -> email notification event with last 10 failures
  -> degraded/down 상태 유지
  -> backoff에 따라 repeat notification
  -> 성공 체크 발생
  -> incident resolved
  -> failure count reset
  -> optional recovery notification
  -> healthy
```

성공 체크가 발생하면 연속 실패 카운터는 0으로 초기화한다. 알림 event 생성 직후에는 동일 incident의 다음 알림 시각만 backoff 정책으로 이동하며, 장애가 계속되는 동안 incident 자체는 open 상태를 유지한다.

## 10. 보안 요구사항

- API token 기반 인증을 제공한다.
- secret 값은 API 응답과 로그에서 masking한다.
- curl 입력에서 shell execution을 직접 수행하지 않는다. curl 문자열은 파싱만 하고 내부 HTTP client로 실행한다.
- request header와 body의 민감 값은 저장 시 masking 또는 암호화 옵션을 제공한다.
- SSRF 위험을 줄이기 위해 private network 허용 여부를 설정할 수 있게 한다. 기본 standalone 사용성을 위해 private target은 허용하되, denylist/allowlist 옵션을 제공한다.

## 11. 관측성

시스템 자체 상태 확인을 위해 다음을 제공한다.

- `/health`: 프로세스 상태
- `/api/v1/stats`: 등록 monitor 수, enabled 수, open incident 수, 최근 체크 실행 수
- structured log
- scheduler lag 로그
- notification event 생성 로그
- MVP 이후 실제 email 발송 실패 로그

## 12. 성공 지표

- JSON 또는 curl로 1분 안에 첫 모니터링 대상을 등록할 수 있다.
- 서비스별 담당자를 여러 명 지정할 수 있고, 알림 event는 모든 담당자를 recipients에 포함한다.
- 장애가 연속 10회 발생하면 email sender stub이 알림 payload를 1회 생성한다.
- 같은 장애가 지속되어도 매분 알림 payload가 생성되지 않는다.
- REST API로 모니터링 on/off가 가능하다.
- CLI로 등록, 조회, 비활성화, 결과 조회가 가능하다.
- Docker 컨테이너 재시작 후에도 등록된 모니터와 최근 결과가 유지된다.

## 13. MVP 범위

MVP에 포함:

- HTTP/REST health check
- JSON 기반 monitor 등록
- curl 입력 파싱
- CSV 대량 등록
- SQLite 저장
- REST API
- CLI
- 이메일 알림 stub
- backoff 기반 알림 억제
- Dockerfile 및 docker compose 예시

MVP 이후:

- Web UI
- 실제 SMTP 이메일 발송
- Slack, Teams, PagerDuty 알림
- Prometheus metrics export
- PostgreSQL 지원
- multi-tenant workspace
- role-based access control
- OpenAPI import
- 복합 시나리오 체크
- TLS 인증서 만료 체크
- TCP ping 체크

## 14. 구현 우선순위

1. 데이터 모델과 SQLite 저장소
2. HTTP check runner
3. scheduler
4. 상태 판정 엔진
5. incident 및 alert backoff 엔진
6. 이메일 알림 stub 및 notification log
7. REST API
8. CLI
9. JSON import/export
10. curl parser
11. CSV import
12. Docker packaging

## 15. 미해결 결정사항

- API 인증을 MVP에서 필수로 강제할지, 로컬 실행에서는 비활성 옵션을 둘지 결정해야 한다.
- response body 원문을 저장할지, excerpt만 저장할지 결정해야 한다.
- secret masking 규칙을 어느 수준까지 적용할지 결정해야 한다.
- 실제 이메일 발송 구현 시 email template을 HTML로 제공할지 plain text로 제한할지 결정해야 한다.
- Web UI를 MVP 이후로 둘지, 최소 read-only dashboard를 MVP에 포함할지 결정해야 한다.
