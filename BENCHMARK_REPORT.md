# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây đều lấy trực tiếp từ file report JSON (`reports/`), CSV (`benchmark-results/`) và ảnh chụp màn hình (`screenshots/`) thực tế.

**Họ tên:** Nguyễn Như Duy An (MSSV: 2A202603783 — Lớp K5-L3B)  
**Ngày chạy:** 2026-11-26  
**Môi trường:** Windows + WSL2 Ubuntu (Python 3.14.4 `posix`), Docker Desktop 29.9.3 / Docker Compose v5.7.0  

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | `< 500 ms` | Với mock LLM cơ bản ~120–180ms + bước retrieval ~20ms, 95% request thông thường phải phản hồi dưới 500ms để giữ trải nghiệm tương tác mượt; ngưỡng 500ms phát hiện sớm tình trạng nghẽn/tail latency tăng cao (`MOCK_SLOW_RATE >= 0.05` hoặc bão hòa concurrency). |
| Error rate `/ask` | `< 2.0 %` | Mock LLM có tỉ lệ lỗi upstream ngẫu nhiên ~1% (`MOCK_ERROR_RATE=0.01`); error budget 2% cho phép dung sai dao động nhỏ nhưng vẫn cảnh báo ngay khi hệ thống hoặc upstream bất ổn (lưu ý: alert Prometheus đặt ở ngưỡng lỏng hơn `> 5%` trong `1m` để tránh alert fatigue). |
| Accuracy trên golden dataset | `≥ 85 %` (mục tiêu `100%`, 0 regression) | Chất lượng trả lời là yêu cầu cốt lõi của AI agent; đặt quality gate `≥ 85%` trong CI (`.github/workflows/eval.yml`) và `100%` với 0 regression khi so với baseline trước đó giúp chặn mọi bản cập nhật làm giảm chất lượng. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

> **Bổ sung Exercise 7.1 (Metrics):** Đã thêm Histogram `agent_question_length_chars` (buckets: `20, 50, 100, 200, 500, 1000, 2000`) vào `06-lab-complete/benchmark-observability/develop/app.py`. Lý do `observe_requests` dùng `route.path` (thay vì `request.url.path`) và dùng Histogram (thay vì label độ dài): tránh **high cardinality** khi bot quét hàng nghìn URL lạ (`/wp-admin`, `/.env`...) làm bùng nổ số time series và tràn RAM Prometheus.

### 2.1 Concurrency vs latency (agent v2, 300 requests/mức — `reports/load_v2_c*.json`)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.08 | 190.9 | 222.8 | 1708.9 | 1.00% | PASS |
| 10 | 45.2 | 191.7 | 218.4 | 1689.6 | 2.00% | PASS |
| 50 | 104.16 | 194.4 | 278.1 | 1731.8 | 3.00% | FAIL |
| 100 | 75.5 | 313.1 | 2161.6 | 2364.4 | 0.33% | FAIL |

**Nhận xét:** RPS **không tăng tuyến tính** theo concurrency.
- Từ `c=1` → `c=10`, RPS tăng gần tuyến tính (`4.08` → `45.2 req/s`, gấp ~11 lần) trong khi p50 và p95 gần như không đổi (~191ms và ~220ms) vì agent là async I/O-bound (`asyncio.sleep`).
- Lên `c=50`, RPS chỉ tăng thêm ~2.3 lần (`104.16 req/s`) dù concurrency tăng 5 lần, p95 bắt đầu tăng lên `278.1ms` và lần chạy này có error rate `3.00%` vượt SLO `2.0%`.
- Tới `c=100`, hệ thống vượt ngưỡng bão hòa của 1 process uvicorn + các request chậm (~1.7s) chiếm giữ concurrency slot gây xếp hàng (queueing): **RPS tụt ngược xuống `75.5 req/s`**, p50 tăng lên `313.1ms` và **p95 tăng vọt lên `2161.6ms`** (vi phạm mạnh SLO p95 ≤ 500ms).

### 2.2 Tail latency (agent v2, 300 requests, concurrency=20 — `reports/load_v2_slow_*.json`)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 190.0 | 219.3 | 240.0 |
| 0.03 (mặc định) | 235.5 | 224.5 | 1706.3 |
| 0.1 | 341.8 | 1676.9 | 1712.9 |

**Nhận xét:**
- **p99** là chỉ số nhạy nhất với request chậm (ngay khi chỉ có 3% request chậm, `p99` nhảy gấp **7.1 lần** từ `240.0ms` lên `1706.3ms` trong khi `avg` chỉ nhích nhẹ `+45.5ms` từ `190.0ms` lên `235.5ms`).
- Khi `MOCK_SLOW_RATE=0.1` (10% request chậm > 5%), cả **`p95` cũng vọt lên `1676.9ms`** (vi phạm SLO ≤ 500ms), nhưng **`avg` chỉ là `341.8ms`** — vẫn trông có vẻ "dưới 500ms".
- Vì vậy **SLO không nên đặt theo average**: trung bình cộng bị pha loãng bởi số đông request nhanh nên che giấu hoàn toàn trải nghiệm tệ của 1%–5% người dùng ở phần đuôi (tail latency).

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 (`eval_v1.json`) | Agent v2 (`eval_v2.json`) | Agent v2 sau sửa KB (`eval_v2_fixed.json`) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 57.3 | 109.0 | 113.7 |
| Tổng cost (USD) | $0.000406 | $0.000759 | $0.000790 |
| Cost / câu đúng (USD) | $0.00040635 | $0.00003616 | $0.00003436 |
| Quality gate | FAIL | PASS (so với v1, 0 regression) | PASS (≥ 100% so với v2, 0 regression) |

**Những câu v2 trả lời sai ban đầu và cách sửa (không sửa `golden_dataset.jsonl`):**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry với từ khóa `["jwt"]` vào `KNOWLEDGE_BASE` trong `develop/utils/mock_llm.py` (và đồng bộ sang `production/utils/mock_llm.py`) giải thích sự khác biệt giữa API key và JWT (token có chữ ký số, thời điểm hết hạn). |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry với từ khóa `["hpa", "kubernetes", "autoscal"]` vào `KNOWLEDGE_BASE` giải thích Kubernetes HPA scale pod dựa trên CPU, memory hoặc custom metrics. |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**
- **Chất lượng:** v2 bổ sung bước retrieval (RAG) giúp accuracy tăng vọt từ **`4.3%` → `91.3%`** (và **`100.0%`** sau khi bổ sung 2 tài liệu thiếu vào `KNOWLEDGE_BASE`, cải thiện 2 câu, **0 regression**).
- **Chi phí:** v2 tiêu tốn gần gấp đôi số token mỗi câu (`109.0–113.7` so với `57.3` của v1) do chèn thêm ngữ cảnh vào prompt, làm tổng chi phí tăng gần gấp đôi (`$0.000790` vs `$0.000406`). Tuy nhiên, xét trên **cost / câu trả lời đúng**, v2 (`$0.00003436`) **rẻ hơn ~11.8 lần** so với v1 (`$0.00040635`) vì gần như mọi đồng chi ra ở v1 đều trả về câu trả lời sai.
- **Latency:** v2 chậm hơn một chút ở p95 (`214.8–217.6ms` vs `184.2ms`, tăng ~30ms) do thêm bước tìm kiếm knowledge base (~20ms) và prompt dài hơn — đây là sự đánh đổi hoàn toàn xứng đáng để đổi lấy độ chính xác 100%.

**Quality gate trong CI/CD (Exercise 7.3):**
- Đã cấu hình GitHub Actions tại [`.github/workflows/eval.yml`](.github/workflows/eval.yml) chạy tự động trên mỗi `pull_request`: khởi động agent v2 và chạy `python eval/run_eval.py --url http://localhost:8000 --min-accuracy 0.85`.
- `run_eval.py` trả **exit code `0`** khi đạt `accuracy >= --min-accuracy` và không có câu nào regression so với `--baseline`; ngược lại trả **exit code `1`**, khiến job CI fail và chặn merge PR tự động.

---

## 4. Observability stack (production)

### 4.1 Screenshot & trả lời Exercise 7.4

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals): [`screenshots/grafana-dashboard.png`](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian): [`screenshots/jaeger-slow-trace.png`](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger (có event `exception`): [`screenshots/jaeger-error-trace.png`](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với ≥ 2 alert đang **firing**: [`screenshots/prometheus-alert-firing.png`](screenshots/prometheus-alert-firing.png)

**Trả lời câu hỏi Exercise 7.4 (quan sát từ Grafana & Prometheus khi có tải thật):**
1. **p95 và avg đang là bao nhiêu? Khoảng cách nói lên điều gì?**
   - Trên snapshot Prometheus cửa sổ 5m có tải thật: `avg = 238.2 ms`, `p95 = 296.1 ms` (trên Grafana lúc tải 30 users: `p95 = 293.99 ms`, `p99 ≈ 1.7–1.8s`, `Error rate = 1.20%`, `Traffic = 15.1 req/s`).
   - Khoảng cách lớn giữa `avg` (~238ms) / `p95` (~296ms) với `p99` (~1.7s) cho thấy phân phối latency **lệch phải (long tail)** do ~3% request chậm bất thường từ LLM upstream (`MOCK_SLOW_RATE=0.03`).
2. **Panel "Requests/s theo instance" — Nginx có chia đều traffic không?**
   - Có. Prometheus ghi nhận lưu lượng trên 2 instance gần như bằng nhau: `172.19.0.7:8000` đạt **`23.63 req/s`** và `172.19.0.8:8000` đạt **`23.20 req/s`** nhờ cơ chế round-robin + `resolve` DNS của Nginx.
3. **Vì sao `input tokens/s` lớn hơn `output tokens/s`?**
   - Prometheus đo được `input ≈ 3594.0 tokens/s` so với `output ≈ 1878.0 tokens/s` (gần gấp đôi). Lý do là agent `v2` (RAG) ghép `SYSTEM_PROMPT` + đoạn tài liệu `context` lấy từ Knowledge Base + câu hỏi người dùng thành input prompt gửi cho LLM, nên số input token luôn lớn hơn nhiều so với câu trả lời ngắn gọn ở output.
4. **`curl -i http://localhost:8080/metrics` trả về gì? Vì sao?**
   - Trả về **`HTTP/1.1 404 Not Found`** từ Nginx (`location = /metrics { return 404; }` trong `nginx/nginx.conf`). Endpoint `/metrics` chỉ dành cho Prometheus scrape nội bộ trong Docker network (`obs_net`), tuyệt đối không public ra ngoài Internet để tránh lộ thông tin nội bộ hệ thống (route, lưu lượng, chi phí, phiên bản) và tránh bị tấn công DoS vào endpoint scrape.

### 4.2 Thí nghiệm "phá hệ thống" (Exercise 7.6)

> Unit test alert rules bằng `promtool test rules /p/alert_rules_test.yml` đạt **`SUCCESS`** trước khi chạy thí nghiệm.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` (chạy cùng tải 30 users) | `AgentHighErrorRate` (`severity=critical`, value đo được `19.2%–19.8%` > 5%) | `~62s` kể từ khi nhận tải lỗi (`+92s` từ mốc bắt đầu thí nghiệm, khớp ngưỡng `for: 1m`) | Golden Signals — **Error rate** chuyển đỏ (~20%) & **Requests/s theo status code** (`503` tăng mạnh) |
| B | `MOCK_SLOW_RATE=0.3` (chạy cùng tải 30 users) | `AgentHighLatencyP95` (đạt `pending` với p95 = `1.95s` > 1s; ngưỡng `for: 2m`) | `pending` ngay sau ~15s có tải, chuyển `firing` sau `~2m15s` | **Latency p95** & biểu đồ **Latency /ask — p50 / p95 / p99** |
| C | `LLM_MODEL=mock-llm-large` (chạy cùng tải 30 users) | `LLMCostBurnRateHigh` (đạt `pending` với burn rate = `$7.25/giờ` > `$2/giờ`; ngưỡng `for: 2m`) | `pending` sau ~30s có tải, chuyển `firing` sau `~2m30s` | **Cost burn rate (USD/giờ)** & **LLM cost (1h)** |
| D | `docker pause k5-day14-observability-agent-1` | `AgentInstanceDown` (`severity=critical`, `up == 0` trên `172.19.0.7:8000`) | **`32s`** (khớp ngưỡng `for: 30s`) | **Instances up** giảm từ 2 → 1 & **Requests/s theo instance** mất 1 đường |
| E | `AGENT_VERSION=v1` (phân tích) | **Không có alert nào firing** | Không firing | **Retrieval hit ratio** mất dữ liệu, **Tokens/s** giảm, bảng **Agent version** đổi sang `v1` |

**Phân tích thí nghiệm D (lỗi 504 ở Nginx & vì sao dùng `docker pause`):**
- Dùng `docker pause` khiến container bị đóng băng nhưng vẫn còn tồn tại trong Docker DNS nên Prometheus vẫn scrape và thấy `up == 0` → kích hoạt `AgentInstanceDown` sau 30s (nếu dùng `docker stop`, container biến mất khỏi DNS nên Prometheus không còn target để báo down).
- Khi instance bị treo, Nginx chờ quá `proxy_read_timeout` và trả lỗi **`504 Gateway Timeout`** về client (Locust ghi nhận lỗi), nhưng panel Error rate của agent vẫn xanh vì request chưa bao giờ được agent xử lý xong để ghi nhận vào metric nội bộ. Trong production cần giám sát thêm tầng Load Balancer/Nginx hoặc dùng synthetic monitoring từ bên ngoài.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**
- Các alert hạ tầng (4 Golden Signals: traffic, error rate, p95 latency, instance up) đều hoàn toàn xanh khi đổi về `v1` — thậm chí latency còn nhanh hơn và cost giảm xuống!
- Để phát hiện suy giảm chất lượng trả lời trong production, cần kết hợp:
  1. **Eval quality gate tự động trong CI/CD** (`.github/workflows/eval.yml`) chạy `run_eval.py` trên golden dataset + `--baseline` trước khi merge/deploy để chặn regression.
  2. **Online evaluation & giám sát tín hiệu đặc thù AI:** theo dõi `retrieval_hit_ratio` (tụt về 0 khi RAG hỏng/chuyển về v1), chạy LLM-as-a-judge lấy mẫu trên traffic thật, và thu thập phản hồi người dùng (thumbs up/down, tỉ lệ hỏi lại).

### 4.3 Debug bằng trace (Exercise 7.5)

**1. Trace chậm nhất tìm được (`screenshots/jaeger-slow-trace.png`):**

- `trace_id`: `f0ae97bdb81e5acaa45c5f8f5b0f5f93`
- Tổng thời gian (`POST /ask`): **`1722.6 ms`** (trên Jaeger hiển thị `1.7s`)
- Span chiếm nhiều thời gian nhất: **`chat mock-llm-small`** (**`1697.8 ms`**, chiếm **`98.6%`** tổng thời gian; bước `agent.retrieve_context` chỉ mất `22.5 ms` ≈ `1.3%`) → khẳng định nút thắt nằm ở lời gọi LLM upstream, không phải code retrieval hay FastAPI.
- Dòng log JSON tương ứng (`docker compose -p k5-day14-observability logs agent | grep f0ae97bdb81e5acaa45c5f8f5b0f5f93`):

```json
{"ts": "2026-11-26T09:32:20.452357+00:00", "level": "INFO", "service": "observable-agent", "instance": "2bef150c49bb", "event": "llm_call", "trace_id": "f0ae97bdb81e5acaa45c5f8f5b0f5f93", "span_id": "c16c99ce4ae2cca9", "request_id": "b70b2aece6b4", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 95, "output_tokens": 55, "cost_usd": 4.7e-05, "llm_ms": 1697.8}
{"ts": "2026-11-26T09:32:20.453056+00:00", "level": "INFO", "service": "observable-agent", "instance": "2bef150c49bb", "event": "http_request", "trace_id": "f0ae97bdb81e5acaa45c5f8f5b0f5f93", "span_id": "c16c99ce4ae2cca9", "request_id": "b70b2aece6b4", "method": "POST", "route": "/ask", "status": 200, "ms": 1722.6}
```

**2. Trace lỗi tìm được (`screenshots/jaeger-error-trace.png`):**

- `trace_id`: `a6337250f0201a36b6e5e58b0ca6a640`
- Span lỗi: `chat mock-llm-small` (`85.9 ms`, `error.type = upstream_unavailable`), có event `exception` với `exception.type = utils.mock_llm.LLMError` và `exception.message = Upstream LLM error: 503 Service Unavailable (mock)`.
- Dòng log JSON tương ứng:

```json
{"ts": "2026-11-26T09:30:48.882227+00:00", "level": "INFO", "service": "observable-agent", "instance": "2bef150c49bb", "event": "llm_error", "trace_id": "a6337250f0201a36b6e5e58b0ca6a640", "span_id": "321ab10ebb7d36a7", "request_id": "6bfa4a0017b4", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu lấy trực tiếp từ [`benchmark-results/scale_1_stats.csv`](benchmark-results/scale_1_stats.csv) và [`benchmark-results/scale_3_stats.csv`](benchmark-results/scale_3_stats.csv) (dòng `POST /ask` và `Aggregated`):

| Số instance | Endpoint | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|---|
| 1 (`scale_1_stats.csv`) | `POST /ask` | 59.62 | 200 | 270 | 1700 | 65 / 7102 (0.92%) |
| 1 (`scale_1_stats.csv`) | `Aggregated` | 65.63 | 190 | 260 | 1700 | 65 / 7818 (0.83%) |
| 3 (`scale_3_stats.csv`) | `POST /ask` | 59.74 | 200 | 270 | 1700 | 67 / 7120 (0.94%) |
| 3 (`scale_3_stats.csv`) | `Aggregated` | 65.45 | 190 | 260 | 1700 | 67 / 7801 (0.86%) |

**Giải thích kết quả:**
- Scale từ **1 lên 3 instance không cải thiện p95** (`270 ms` giữ nguyên ở cả hai lần chạy) và RPS cũng tương đương (`~59.7 req/s` cho `/ask`, `~65.5 req/s` tổng).
- **Nút thắt nằm ở thời gian chờ upstream LLM** (`mock_llm.generate` chiếm ~120–180ms mỗi call và ~1700ms cho 3% slow request) kết hợp với `wait_time` của 100 Locust user giả lập — tức hệ thống đang là **I/O-bound** chờ LLM chứ chưa chạm giới hạn CPU của 1 container async FastAPI/uvicorn.
- Do đó, tăng số replica vẫn rất quan trọng cho **High Availability (chịu lỗi khi 1 instance chết)** và mở rộng dung lượng khi traffic vượt ngưỡng CPU/RAM của 1 node, nhưng muốn hạ p95 latency của AI agent phải tối ưu ở tầng LLM (semantic caching, rút gọn prompt, dùng streaming TTFT, hoặc chọn model nhanh hơn).

---

## 6. Kết luận

- **3 điều học được về benchmark & observability:**
  1. **Đừng tin latency trung bình (average):** Chỉ 3%–10% request chậm đủ đẩy `p95`/`p99` lên `~1.7s` trong khi `avg` chỉ quanh `235–342ms`; SLO và alert phải đặt theo `p95`/`p99`.
  2. **Chất lượng AI cần benchmark riêng (Eval + Quality Gate):** Observability hạ tầng (Grafana/Prometheus) toàn màu xanh kể cả khi agent bị hạ xuống `v1` (accuracy tụt từ 100% xuống 4.3%). Chỉ có golden dataset eval trong CI và chỉ số `cost / câu đúng` mới bảo vệ được chất lượng thực sự.
  3. **Sức mạnh của 3 trụ cột liên kết (Metrics → Traces → Logs):** Metrics trên Grafana phát hiện bất thường và bắn Alert, Jaeger Trace chỉ đích danh span gây chậm (`chat mock-llm-small` chiếm `98.6%`), và `trace_id` trong JSON logs cho phép truy ngược chính xác sự kiện/lỗi chi tiết trong vài giây.
- **Nếu đưa agent này lên production thật, tôi sẽ thêm các metric / alert sau:**
  - **TTFT (Time To First Token)** và **tokens/giây** cho streaming response (trải nghiệm người dùng AI phụ thuộc lớn vào TTFT).
  - **Nginx / Load Balancer 5xx & 504 rate** + **Synthetic health probe** từ bên ngoài (để bắt các lỗi như `504` mà metric bên trong agent không nhìn thấy).
  - **Alert suy giảm Retrieval Hit Ratio** (`retrieval_hit_ratio < 0.7` trong 5 phút) và **online eval score** định kỳ để phát hiện sớm lỗi suy giảm chất lượng RAG/prompt.
  - **Rate limit & Cost guard rejection counter** (`http_requests_total{status=~"429|402"}`) kết hợp **Alertmanager** định tuyến cảnh báo tới Slack/PagerDuty.
