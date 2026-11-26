# Day 14 Lab — Mission Answers

> **Họ tên:** Nguyễn Như Duy An  
> **MSSV:** 2A202603783  
> **Lớp:** K5-L3B  

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns phát hiện trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secrets trong mã nguồn (dòng 17–18):** `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`. Nếu push lên GitHub (đặc biệt repo public), key và mật khẩu database bị lộ ngay lập tức.
2. **Log trực tiếp secret ra stdout (dòng 34):** `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` làm rò rỉ API key vào hệ thống log.
3. **Không có config management tập trung, bật `DEBUG = True` cứng trong code (dòng 21–22):** Không phân tách được cấu hình giữa môi trường `development`, `staging`, `production` theo chuẩn 12-Factor App.
4. **Dùng `print()` thay vì structured logging (dòng 33, 34, 38, 48):** Log dạng text thuần thiếu timestamp, log level và cấu trúc JSON, rất khó lọc, truy vấn hoặc đẩy vào hệ thống log aggregator (Loki, Datadog, Cloud Logging).
5. **Không có health check / readiness endpoint (dòng 42–43):** Thiếu `GET /health` và `GET /ready` nên nền tảng cloud/load balancer không biết khi nào container treo để restart hay khi nào instance sẵn sàng nhận traffic.
6. **Hardcode `host="localhost"`, `port=8000` và bật `reload=True` (dòng 49–54):**
   - `host="localhost"` chỉ nhận kết nối nội bộ, không thể nhận traffic từ bên ngoài container/cloud (cần `0.0.0.0`).
   - `port=8000` cố định, không đọc từ biến môi trường `PORT` do Railway/Render cấp.
   - `reload=True` tốn tài nguyên, không an toàn và gây gián đoạn trên production.
7. **Không xử lý Graceful Shutdown:** Khi container nhận `SIGTERM`, process dừng đột ngột và cắt ngang các request đang xử lý (in-flight requests).

### Exercise 1.2: Kết quả chạy bản `develop`

Chạy trong WSL2 (`os.name == "posix"`) tại `01-localhost-vs-production/develop/` và gọi `POST /ask?question=Hello` (lưu ý: bản `develop` nhận `question` qua query param, không nhận JSON body):

```http
$ curl -sS -i -X POST "http://localhost:8000/ask?question=Hello"
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 07:50:14 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

Log console của bản `develop` cho thấy rõ anti-pattern in trực tiếp API key ra stdout:
```text
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.
```

Kiểm chứng nhanh bản `production` (`01-localhost-vs-production/production/app.py`):
- `GET /health` → `200 OK`: `{"status":"ok","uptime_seconds":1.8,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:50:17.123869+00:00"}`
- `GET /ready` → `200 OK`: `{"ready":true}`
- `POST /ask` (JSON `{"question":"Hello"}`) → `200 OK`: `{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","model":"gpt-4o-mini"}`
- Gửi `SIGTERM` → server thực hiện `Shutting down` → `Waiting for application shutdown` → `Application shutdown complete` an toàn.

### Exercise 1.3: So sánh `develop` vs `production`

| Feature | Develop (`develop/app.py`) | Production (`production/app.py` & `config.py`) | Tại sao quan trọng? |
|---|---|---|---|
| **Config & Secrets** | Hardcode trực tiếp trong code (`OPENAI_API_KEY`, `DATABASE_URL`, `PORT=8000`, `DEBUG=True`) | Đọc tập trung từ biến môi trường qua `Settings` (`os.getenv(...)`) trong `config.py`, có `validate()` fail-fast khi thiếu `AGENT_API_KEY` ở production, không commit `.env` | Tuân thủ 12-Factor App: cùng một artifact chạy được ở dev/staging/prod, tránh lộ secret lên Git và dễ xoay vòng (rotate) key mà không cần sửa code. |
| **Health & Readiness** | Không có endpoint `/health` hay `/ready` | Có `GET /health` (liveness probe kèm uptime/version) và `GET /ready` (readiness probe trả `503` khi `is_ready=False`) | Nền tảng cloud biết khi nào container chết để tự restart (`/health`) và load balancer chỉ route traffic khi app đã khởi tạo xong (`/ready`). |
| **Logging** | Dùng `print("[DEBUG] ...")`, còn in cả `OPENAI_API_KEY` ra màn hình | Dùng `logging` chuẩn với format JSON (`time`, `level`, `msg`), log event cấu trúc (`agent_request`, `agent_response`), tuyệt đối không log secret | Log JSON dễ parse, tìm kiếm, tạo cảnh báo trong log aggregator và đảm bảo bảo mật thông tin nhạy cảm. |
| **Shutdown** | Dừng đột ngột, không bắt `SIGTERM`, không có `lifespan` | Dùng FastAPI `lifespan` (`is_ready = False`, chờ hoàn thành request đang chạy) và đăng ký `signal.signal(signal.SIGTERM, handle_sigterm)` | Đảm bảo zero-downtime khi deploy/scale down, không cắt ngang request của người dùng và đóng kết nối tài nguyên sạch sẽ. |
| **Network & Server** | `host="localhost"`, `port=8000`, `reload=True`, `/ask` nhận query param, không có CORS | `host="0.0.0.0"`, `port` đọc từ `PORT` env var, `reload=settings.debug`, cấu hình `CORSMiddleware`, `/ask` nhận JSON body và validate trả `422` | Chạy được bên trong Docker/Cloud (Railway/Render inject `PORT`), an toàn hơn về bảo mật trình duyệt và tránh lỗi hiệu năng do auto-reload. |

**Ví dụ cụ thể 1 anti-pattern đã được sửa (kèm dòng code):**
- Anti-pattern trong `01-localhost-vs-production/develop/app.py` (dòng 17 & 51–53): hardcode `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `host="localhost"`, `port=8000`, `reload=True`.
- Đã sửa trong `01-localhost-vs-production/production/config.py` (dòng 17–19, 27, 32) và `production/app.py` (dòng 194–199): đọc toàn bộ từ `os.getenv("HOST", "0.0.0.0")`, `int(os.getenv("PORT", "8000"))`, `os.getenv("AGENT_API_KEY", "")` và truyền `host=settings.host, port=settings.port, reload=settings.debug` vào `uvicorn.run(...)`.

---

## Part 2: Docker

### Exercise 2.1: Phân tích `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (bản Debian đầy đủ đi kèm Python 3.11 và nhiều công cụ build hệ thống nên dung lượng lớn, ~1 GB+).
2. **Working directory:** `/app` (`WORKDIR /app` — mọi lệnh `COPY`, `RUN`, `CMD` phía sau đều chạy trong thư mục này).
3. **Tại sao `COPY requirements.txt` trước `COPY app.py`:** Tận dụng cơ chế **Docker layer cache**. Docker cache từng layer theo thứ tự lệnh; mã nguồn (`app.py`) thay đổi thường xuyên hơn nhiều so với danh sách thư viện (`requirements.txt`). Nếu copy và `pip install` trước, khi sửa code chỉ cần build lại layer copy code mà không phải cài lại toàn bộ dependencies.
4. **Khác nhau giữa `CMD` và `ENTRYPOINT`:**
   - `CMD` cung cấp lệnh hoặc tham số mặc định khi chạy container và có thể bị **ghi đè hoàn toàn** nếu truyền lệnh mới lúc `docker run <image> <new_cmd>`.
   - `ENTRYPOINT` cố định tiến trình chính của container; tham số truyền thêm lúc `docker run` sẽ được nối vào làm đối số cho `ENTRYPOINT` (chỉ ghi đè được khi dùng cờ `--entrypoint`).

### Exercise 2.2: Build và chạy `my-agent:develop`

Build từ gốc repo (`docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .`), chạy container map cổng `8000:8000` và gọi thử:

```http
$ curl -sS -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
HTTP/1.1 200 OK
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.3: Multi-stage build & so sánh kích thước image

Phân tích `02-docker/production/Dockerfile`:
- **Stage 1 (`builder`):** Dùng `python:3.11-slim`, cài công cụ biên dịch (`gcc`, `libpq-dev`), cài toàn bộ thư viện Python bằng `pip install --no-cache-dir --user -r requirements.txt` vào `/root/.local`.
- **Stage 2 (`runtime`):** Bắt đầu mới từ `python:3.11-slim`, tạo non-root user `appuser`, chỉ `COPY --from=builder /root/.local /home/appuser/.local` cùng mã nguồn (`main.py`, `utils/mock_llm.py`), thêm `HEALTHCHECK` và chạy `uvicorn` với 2 workers.
- **Tại sao image nhỏ hơn:** Toàn bộ compiler (`gcc`), header C (`libpq-dev`), cache apt và công cụ build chỉ tồn tại ở stage `builder` và bị loại bỏ hoàn toàn khỏi image cuối cùng; ngoài ra base image dùng `python:3.11-slim` thay vì `python:3.11` đầy đủ.

**Kích thước đo thực tế bằng `docker images` / `docker image inspect`:**
- **Develop (`my-agent:develop`):** `1.67 GB` (`1,667,780,682` bytes ≈ `1,590.5 MiB`)
- **Production (`my-agent:advanced`):** `240 MB` (`239,815,360` bytes ≈ `228.7 MiB`)
- **Chênh lệch:** Giảm **`85.62%`** (nhỏ hơn rất nhiều so với ngưỡng production `< 500 MB`).

### Exercise 2.4: Docker Compose stack (`02-docker/production/`)

**Các services được khởi chạy (`docker compose -p k5-day14-docker up -d --build`):**
1. `nginx` (`nginx:alpine`) — Reverse proxy & Load balancer, mở cổng `80`/`443` ra ngoài, áp dụng rate limit (`10r/s`) và security headers (`X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`).
2. `agent` (build từ `02-docker/production/Dockerfile`, target `runtime`) — FastAPI agent chạy nội bộ cổng `8000` (không expose ra host), chỉ khởi động sau khi `redis` và `qdrant` đạt trạng thái `service_healthy`.
3. `redis` (`redis:7-alpine`) — Lưu session cache & rate limiting, có volume `redis_data` và healthcheck `redis-cli ping`.
4. `qdrant` (`qdrant/qdrant:v1.9.0`) — Vector database cho RAG, có volume `qdrant_data` và healthcheck cổng `6333`.

Tất cả giao tiếp nội bộ qua bridge network `internal` bằng tên service (Docker DNS: `agent:8000`, `redis:6379`, `qdrant:6333`).

**Sơ đồ kiến trúc:**
```text
Client
  │  HTTP :80
  ▼
┌──────────────────────────────┐
│  Nginx (Reverse Proxy / LB)  │  (ports 80/443, rate limit, security headers)
└──────────────┬───────────────┘
               │  Docker internal network (http://agent:8000)
               ▼
┌──────────────────────────────┐
│     Agent (FastAPI :8000)    │
└──────┬───────────────┬───────┘
       │               │
       ▼               ▼
┌─────────────┐  ┌──────────────────┐
│ Redis :6379 │  │  Qdrant :6333    │
│ (redis_data)│  │  (qdrant_data)   │
└─────────────┘  └──────────────────┘
```

**Kết quả test thực tế qua Nginx (`http://localhost`):**

```http
$ curl -sS -i http://localhost/health
HTTP/1.1 200 OK
Server: nginx
Date: Thu, 26 Nov 2026 07:59:04 GMT
Content-Type: application/json
Content-Length: 95
Connection: keep-alive
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":0.4,"version":"2.0.0","timestamp":"2026-11-26T07:59:04.863072"}
```

```http
$ curl -sS -i -X POST http://localhost/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Explain microservices"}'
HTTP/1.1 200 OK
Server: nginx
Date: Thu, 26 Nov 2026 07:59:04 GMT
Content-Type: application/json
Content-Length: 126
Connection: keep-alive
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Sau khi test xong đã dọn stack bằng `docker compose -p k5-day14-docker down`.

---

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy Agent Part 6 lên Render

- **Platform:** Render (Web Service Docker + Render Key Value / Redis, region Singapore)
- **Public URL:** https://day14-production-agent-ljao.onrender.com
- **Chi tiết & lệnh kiểm thử:** Xem [DEPLOYMENT.md](DEPLOYMENT.md)
- **Screenshots:** `screenshots/dashboard.png`, `screenshots/running.png`, `screenshots/test.png`

**Kết quả kiểm chứng trực tiếp Public URL:**
- `GET /health` → `200 OK`: `{"status":"ok","environment":"production","uptime_seconds":580.2}`
- `GET /ready` → `200 OK`: `{"ready":true}` (đã kết nối thành công tới Render Key Value / Redis)
- `POST /ask` (không có `X-API-Key`) → `401 Unauthorized`: `{"detail":"Invalid or missing X-API-Key"}`
- `POST /ask` (có `X-API-Key`) → `200 OK` (xem ảnh `screenshots/test.png`)

### So sánh `railway.toml` vs `render.yaml` (Exercise 3.2)

| Tiêu chí | `railway.toml` (Railway) | `render.yaml` (Render Blueprint) |
|---|---|---|
| **Định dạng & phạm vi** | TOML, cấu hình cho **1 service** riêng lẻ (build + deploy). Các add-on như Redis thường thêm qua Dashboard/CLI. | YAML (Infrastructure as Code), mô tả được **nhiều service/resource cùng lúc** trong danh sách `services:` (Web Service, Redis/Key Value, database...). |
| **Cách build** | Khai báo `[build] builder = "DOCKERFILE"` (hoặc `NIXPACKS`/`RAILPACK`) kèm `dockerfilePath`. | Khai báo `runtime: docker` (hoặc `python`) + `dockerfilePath` hoặc `buildCommand` & `startCommand`. |
| **Health check & restart** | `[deploy]` có `healthcheckPath = "/health"`, `healthcheckTimeout`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries`. | Khai báo trực tiếp `healthCheckPath: /health`, `autoDeploy: true`, `plan`, `region` ngay trong định nghĩa service. |
| **Quản lý biến môi trường & secret** | Biến môi trường và secret thường thiết lập riêng ngoài file qua Railway Dashboard hoặc CLI (`railway variables set ...`). | Hỗ trợ khai báo schema `envVars` ngay trong YAML với `value:` (biến thường), `generateValue: true` (Render tự sinh secret ngẫu nhiên) hoặc `sync: false` (nhập tay trên Dashboard, tránh lộ secret trong Git). |
| **Khi nào dùng** | Nhanh gọn cho prototype/service đơn lẻ, CLI mượt (`railway up`). | Phù hợp khi muốn quản lý hạ tầng đồng bộ qua Git (Blueprint IaC), có free tier rõ ràng không cần cấu hình CLI. |

### Exercise 3.3: Phân tích CI/CD Pipeline Google Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Đọc `cloudbuild.yaml` và `service.yaml`, pipeline CI/CD tự động hóa 4 giai đoạn nối tiếp (mỗi bước chờ bước trước qua `waitFor`) khi có commit mới lên nhánh `main`:
1. **Test (`test`):** Dùng container `python:3.11-slim` cài dependencies và chạy `pytest tests/` để đảm bảo code không lỗi trước khi đóng gói.
2. **Build (`build`):** Dùng `gcr.io/cloud-builders/docker` build Docker image với layer cache (`--cache-from`) và gắn 2 tag (`$COMMIT_SHA` để truy vết phiên bản và `latest`).
3. **Push (`push`):** Đẩy tất cả tag image lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **Deploy (`deploy`):** Dùng `gcloud run deploy` triển khai image gắn `$COMMIT_SHA` lên Cloud Run (`asia-southeast1`), cấu hình public (`--allow-unauthenticated`), autoscale `min-instances=1` (tránh cold start) đến `max-instances=10`, giới hạn CPU/RAM (`1 vCPU / 512Mi`) và nạp secret an toàn từ **Google Secret Manager** (đồng bộ với `service.yaml` gồm `containerConcurrency: 80`, `livenessProbe` tại `/health`, `startupProbe` tại `/ready`).

---

## Part 4: API Security

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

- **Vị trí kiểm tra API key:** Dependency `verify_api_key(api_key: str = Security(api_key_header))` đọc header `X-API-Key` (với `auto_error=False`) và được gắn vào endpoint `POST /ask` bằng `Depends(verify_api_key)`.
- **Khi thiếu / sai key:** Thiếu header trả `401 Unauthorized`; gửi sai key trả `403 Forbidden` (ở Part 6 Production Agent sẽ chuẩn hóa cả thiếu và sai key về `401 Unauthorized`).
- **Cách xoay vòng (rotate) key:** Vì `AGENT_API_KEY` đọc từ biến môi trường, ta có thể hỗ trợ đồng thời danh sách key (key cũ + key mới) trong giai đoạn chuyển đổi trên dashboard cloud → cập nhật client sang key mới → gỡ key cũ mà không cần sửa code hay gây downtime.

**Kết quả test thực tế (`AGENT_API_KEY=secret-key-123`):**

```http
# 1. Không có X-API-Key → 401
$ curl -sS -i -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}
```

```http
# 2. Sai X-API-Key → 403
$ curl -sS -i -X POST http://localhost:8000/ask \
  -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 403 Forbidden
content-type: application/json

{"detail":"Invalid API key."}
```

```http
# 3. Đúng X-API-Key → 200
$ curl -sS -i -X POST http://localhost:8000/ask \
  -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

- **JWT flow (`auth.py`):** Client gửi `username`/`password` tới `POST /auth/token` → server xác thực và ký JWT (thuật toán `HS256`, chứa `sub`, `role`, `iat`, `exp = 60 phút`). Khi gọi `POST /ask`, client gửi `Authorization: Bearer <token>`, `verify_token` kiểm tra chữ ký và hạn dùng không cần truy vấn database.
- **Thuật toán Rate Limiting (`rate_limiter.py`):** **Sliding Window Counter** (lưu `deque` các timestamp request trong cửa sổ `window_seconds = 60`, loại bỏ các timestamp cũ hơn `now - 60`).
- **Giới hạn & phân quyền theo role:** `student` (`role="user"`) giới hạn **10 requests/phút** (`rate_limiter_user`); `teacher` (`role="admin"`) giới hạn **100 requests/phút** (`rate_limiter_admin`). Để bypass/nới lỏng cho admin, endpoint kiểm tra `user["role"]` trong JWT để chọn limiter riêng hoặc bỏ qua kiểm tra.

**Kết quả test thực tế (tài khoản `student` / `demo123`, token đã được che):**

```http
# Gọi /ask không có JWT token → 401
$ curl -sS -i -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" -d '{"question": "Explain JWT"}'
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}
```

```http
# Lấy token tại POST /auth/token → Token: eyJhbGciOiJIUzI1Ni...[REDACTED]
# Vòng lặp 12 requests liên tiếp với Authorization: Bearer <REDACTED_TOKEN>:

# Request #1 → 200 OK
HTTP/1.1 200 OK
content-type: application/json

{"question":"Test 1","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.9e-05}}

# Request #2..#9 → HTTP 200

# Request #10 → 200 OK (requests_remaining = 0)
HTTP/1.1 200 OK
content-type: application/json

{"question":"Test 10","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":0,"budget_remaining_usd":0.000186}}

# Request #11 → 429 Too Many Requests
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795680508
retry-after: 59
content-type: application/json

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}

# Request #12 → HTTP 429
```

### Exercise 4.4: Thiết kế Cost Guard với Redis

- **Vì sao cần cả Rate Limit và Cost Guard:** Rate Limit bảo vệ **tốc độ gọi** (chống spam/DDoS, giới hạn số request/phút), trong khi Cost Guard bảo vệ **chi phí tiền thật** (vì một câu hỏi rất dài hoặc dùng model đắt có thể tiêu tốn lượng token lớn dù số request ít).
- **Cách thiết kế với Redis (stateless, dùng chung giữa nhiều worker/instance):**
  1. Đặt key theo chu kỳ ngày hoặc tháng, ví dụ `cost:daily:{YYYY-MM-DD}` hoặc `budget:{user_id}:{YYYY-MM}`.
  2. **Trước khi gọi LLM (`check_budget`):** Đọc tổng chi phí hiện tại từ Redis (`GET key`). Nếu `current >= budget_limit`, chặn ngay bằng **`HTTP 402 Payment Required`** (không gọi LLM).
  3. **Sau khi gọi LLM (`record_cost`):** Tính chi phí thực tế `cost = (input_tokens / 1000) * PRICE_INPUT + (output_tokens / 1000) * PRICE_OUTPUT`, cộng dồn nguyên tử bằng `INCRBYFLOAT key cost` và đặt TTL bằng `EXPIRE` (ví dụ 2 ngày cho daily budget hoặc 32 ngày cho monthly budget) để tự động reset sang chu kỳ mới.

---

## Part 5: Scaling & Reliability

### Exercise 5.1 & 5.2: Health Checks & Graceful Shutdown (`05-scaling-reliability/develop/app.py`)

- **Phân biệt Liveness (`/health`) vs Readiness (`/ready`):**
  - **Liveness (`GET /health`):** Kiểm tra tiến trình app còn sống hay bị treo. Nếu fail, nền tảng sẽ **restart container**. Không nên phụ thuộc vào Redis/DB bên ngoài (vì nếu Redis tạm mất kết nối mà restart liên tục tất cả agent sẽ làm sự cố trầm trọng thêm).
  - **Readiness (`GET /ready`):** Kiểm tra instance đã sẵn sàng nhận traffic chưa (đã khởi tạo xong, không đang shutdown, kết nối được Redis/DB). Nếu fail (`503`), load balancer **ngừng chuyển traffic mới** tới instance đó nhưng **không restart** container.
- **Graceful Shutdown:** Khi nhận `SIGTERM`, server đặt trạng thái không sẵn sàng (`_is_ready = False`), ngừng nhận kết nối mới, chờ các request đang chạy (`in-flight`) hoàn thành rồi mới đóng kết nối và thoát với exit code `0`.

**Kết quả test thực tế:**
- `GET /health` → `200 OK`: `{"status":"ok","uptime_seconds":0.3,"version":"1.0.0","environment":"development","checks":{"memory":{"status":"ok","used_percent":12.2}}}`
- `GET /ready` → `200 OK`: `{"ready":true,"in_flight_requests":1}`
- Gửi `POST /ask?question=Long%20task` và gửi ngay `kill -TERM $PID` sau 50ms:
  - Request đang chạy vẫn hoàn thành và trả **`HTTP/1.1 200 OK`** (`connection: close`): `{"answer":"Đây là câu trả lời từ AI agent (mock)..."}`.
  - Log server ghi nhận: `INFO: Shutting down` → `Application shutdown complete` → `Received signal 15 — uvicorn will handle graceful shutdown`.

### Exercise 5.3, 5.4 & 5.5: Stateless Design, Load Balancing & Test (`05-scaling-reliability/production/`)

- **Vì sao state trong RAM hỏng khi scale nhiều instance:** Mỗi container có bộ nhớ RAM độc lập. Nếu lưu `conversation_history` trong dict bộ nhớ, request 1 đi vào `agent-1` nhưng request 2 được Nginx chuyển sang `agent-2` sẽ không thấy lịch sử hội thoại trước đó; hơn nữa restart container sẽ mất sạch dữ liệu.
- **Giải pháp Stateless:** Lưu toàn bộ session và conversation history vào **Redis** (`session:{session_id}` kèm TTL `setex`), mọi instance đều đọc/ghi chung một nguồn sự thật.

**Kết quả chạy thực tế (`docker compose -p k5-day14-scaling up -d --build --scale agent=3` + `python test_stateless.py` trên cổng `8080`, endpoint `POST /chat`):**

```text
============================================================
Stateless Scaling Demo
============================================================

Session ID: 336db1c2-a237-40f9-827e-9d1100605a77

Request 1: [instance-42ea27]  Q: What is Docker?
Request 2: [instance-a235aa]  Q: Why do we need containers?
Request 3: [instance-11557c]  Q: What is Kubernetes?
Request 4: [instance-42ea27]  Q: How does load balancing work?
Request 5: [instance-a235aa]  Q: What is Redis used for?
------------------------------------------------------------
Total requests: 5
Instances used: {'instance-11557c', 'instance-a235aa', 'instance-42ea27'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

- **Giải thích kết quả:** Nginx phân phối round-robin 5 request của cùng `session_id` đều qua cả **3 container agent khác nhau** (`instance-42ea27`, `instance-a235aa`, `instance-11557c`). Khi gọi `GET /chat/{session_id}/history`, toàn bộ 10 messages (5 câu hỏi + 5 câu trả lời) vẫn còn nguyên vẹn nhờ lưu trữ tập trung trong Redis. Sau khi kiểm chứng đã dọn stack bằng `docker compose -p k5-day14-scaling down`.

---

## Part 6: Final Project — Kết quả `check_production_ready.py`

Chạy kiểm tra đầy đủ trong WSL2 (`os.name == "posix"`) có Docker đang hoạt động tại `06-lab-complete/`:

```text
$ python check_production_ready.py
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

**Một số thông số đo thực tế:**
- Kích thước Docker image: **`297 MB`** (< 500 MB, multi-stage `python:3.11-slim`, chạy user non-root `appuser`, build trong 35s).
- Graceful shutdown: `SIGTERM` khi đang xử lý request → request hoàn thành `200 OK`, exit code `0`; `docker stop` tắt êm với `exit code 0` trong **`0.8s`** (< 10s).
- Structured logging: `17` dòng log JSON hợp lệ.
- Rate limit & Stateless: trả `429` sau đúng 5 request (`RATE_LIMIT_PER_MINUTE=5`), sau khi restart agent vẫn trả `429` nhờ lưu sliding window Sorted Set trong Redis.
- Readiness: `/health` luôn `200`, `/ready` trả `503` khi Redis mất kết nối.

---

## AI Log

1. **Thiết lập môi trường WSL2 & Part 1–2–4–5:**
   - **Đã hỏi AI:** Lập kế hoạch từng giai đoạn theo rubric K5, hướng dẫn thiết lập WSL2 Ubuntu + venv POSIX cho Windows, và hỗ trợ tổng hợp kết quả thực nghiệm Part 1, 2, 4, 5 vào `MISSION_ANSWERS.md`.
   - **Nhận được:** Lộ trình 8 giai đoạn, hướng dẫn cài WSL2 + cài wheel tương thích Python 3.14, script kiểm thử thực tế cho các ví dụ `develop`/`production`.
   - **Tự kiểm tra & xác nhận:** Đã tự cài WSL2 Ubuntu, kiểm chứng `os.name == "posix"`, chạy thật toàn bộ server/container Docker và đối chiếu trực tiếp các kết quả đo (dung lượng `1.67 GB` → `240 MB`, mã lỗi `401`/`403`/`200`/`429`, `SIGTERM` graceful shutdown, và 3 instance stateless trên Redis).
2. **Part 6 — Final Project (`06-lab-complete/`):**
   - **Đã hỏi AI:** Hỗ trợ hoàn thiện các file TODO (`config.py`, `redis_client.py`, `auth.py`, `rate_limiter.py`, `cost_guard.py`, `main.py`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml`) theo đúng hợp đồng 12 tiêu chí.
   - **Nhận được:** Kiến trúc tách module rõ ràng, sliding window Redis sorted set, cost guard dùng `INCRBYFLOAT`, JSON logger, lifespan shutdown và multi-stage Dockerfile non-root.
   - **Tự kiểm tra & xác nhận:** Chạy trực tiếp `python check_production_ready.py` chế độ đầy đủ trong WSL2 + Docker (không sửa script chấm), đạt **`PASS 12/12` (`43/43 checks passed`)**, image `297 MB`, `docker stop` exit code `0` trong `0.8s`.
3. **Part 3 (Render Deployment) & Part 7 (Benchmark & Observability):**
   - **Đã hỏi AI:** Hướng dẫn cấu hình Render (Key Value Redis + Docker Web Service), hỗ trợ viết script chạy đủ các bài load test/eval/Locust scale 1 vs 3, gỡ lỗi thiếu `ENV PYTHONUSERBASE` trong `benchmark-observability/production/Dockerfile`, chạy thí nghiệm chaos và hoàn thiện `DEPLOYMENT.md` + `BENCHMARK_REPORT.md`.
   - **Nhận được:** Các bước cấu hình Render chi tiết, bổ sung metric `agent_question_length_chars`, cập nhật 2 entry `KNOWLEDGE_BASE` (giữ nguyên `golden_dataset.jsonl`), workflow CI `.github/workflows/eval.yml` và tổng hợp báo cáo khớp 100% dữ liệu đo thật.
   - **Tự kiểm tra & xác nhận:** Tự deploy lên Render (`https://day14-production-agent-ljao.onrender.com`), tự kiểm 4 lệnh CP6 (`200/200/401/200`), xác nhận eval đạt `23/23 (100%)` 0 regression, `promtool test rules` `SUCCESS`, đối chiếu toàn bộ 10 file JSON, 2 file CSV và 7 ảnh trong `screenshots/`.
