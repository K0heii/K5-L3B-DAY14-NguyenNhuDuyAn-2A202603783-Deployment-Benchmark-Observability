# Deployment Information

## Public URL
https://day14-production-agent-ljao.onrender.com

## Platform
Render (Web Service — Docker runtime + Render Key Value / Redis, region Singapore)

## Test Commands

### 1. Health Check (Liveness — không phụ thuộc Redis)
```bash
curl -sS https://day14-production-agent-ljao.onrender.com/health
# Expected (200 OK):
# {"status":"ok","environment":"production","uptime_seconds":...}
```

### 2. Readiness Check (kiểm tra kết nối Redis trên cloud)
```bash
curl -sS https://day14-production-agent-ljao.onrender.com/ready
# Expected (200 OK):
# {"ready":true}
```

### 3. Authentication Required (không có X-API-Key)
```bash
curl -sS -i -X POST https://day14-production-agent-ljao.onrender.com/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Hello"}'
# Expected (401 Unauthorized):
# {"detail":"Invalid or missing X-API-Key"}
```

### 4. API Test (với X-API-Key hợp lệ)
```bash
curl -sS -X POST https://day14-production-agent-ljao.onrender.com/ask \
  -H "X-API-Key: YOUR_AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# Expected (200 OK):
# {"question":"Hello","answer":"...","usage":{"input_tokens":...,"output_tokens":...,"cost_usd":...}}
```

### 5. Self-Check 4 lệnh theo CP6 (chỉ in mã HTTP, không lộ key)
```bash
BASE="https://day14-production-agent-ljao.onrender.com"
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"                                                                    # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"                                                                     # 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}' # 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}' # 200
```

## Environment Variables Set (trên Render Dashboard — không commit giá trị thật)
- `ENVIRONMENT` (`production`)
- `REDIS_URL` *(Internal Key Value URL từ Render Key Value `day14-agent-redis`)*
- `AGENT_API_KEY` *(tự sinh bảo mật trên Render Dashboard)*
- `RATE_LIMIT_PER_MINUTE` (`10`)
- `DAILY_BUDGET_USD` (`1.0`)
- `PORT` *(Render tự động inject cho Web Service)*

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
