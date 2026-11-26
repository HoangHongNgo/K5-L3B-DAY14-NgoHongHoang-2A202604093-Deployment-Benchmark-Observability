# Benchmark & Observability Report — Day 14

**Họ tên:** Ngô Hồng Hoàng (MSSV 2A202604093)
**Ngày chạy:** 26/11/2026
**Môi trường:** Windows 11 Home, Docker Desktop (Linux containers). Phần `develop/` chạy trực tiếp bằng Python 3.13 (uvicorn 1 process, mock LLM); phần `production/` chạy bằng Docker Compose (agent x2 + Nginx + Prometheus + Grafana + Jaeger + Locust). Tất cả trên cùng một máy nên số liệu chỉ có giá trị so sánh tương đối.

Bằng chứng: `reports/*.json`, `benchmark-results/*.csv`, `screenshots/*.png`. Mọi số dưới đây lấy từ các file đó hoặc từ output lệnh chạy thật.

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Latency nền của mock LLM ≈ 170–230 ms; 500 ms cho dư địa ~2x mà người dùng vẫn thấy "tức thì". Alert đặt lỏng hơn (p95 > 1 s trong 2 phút) để tránh báo giả |
| Error rate `/ask` | < 2 % | Mock LLM cố tình lỗi ~1 % (upstream 503); SLO 2 % chấp nhận mức lỗi nền đó nhưng bắt được sự cố thật. Alert lỏng hơn: > 5 % trong 1 phút |
| Accuracy trên golden dataset | ≥ 80 % (quality gate mặc định), mục tiêu sau khi sửa KB: 100 % | Gate 80 % chặn bản tệ; không cho phép regression so với baseline |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2, 300 request mỗi mức)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO (p95 ≤ 500 ms, lỗi ≤ 2 %) |
|---|---|---|---|---|---|---|
| 1 | 3.94 | 200.8 | 234.4 | 1715.6 | 1.33 % | ✅ PASS |
| 10 | 37.37 | 200.4 | 235.2 | 1703.7 | 0.33 % | ✅ PASS |
| 50 | 98.95 | 208.7 | 536.5 | 1715.6 | 1.00 % | ❌ FAIL (p95) |
| 100 | 50.09 | 712.4 | 3944.0 | 4268.3 | 0.67 % | ❌ FAIL (p95) |

(File: `reports/load_v2_c1.json`, `c10`, `c50`, `c100`.)

**Nhận xét:** RPS **không** tăng tuyến tính. Từ 1 → 10 gần như tuyến tính (3.94 → 37.37, ×9.5) vì mỗi request chủ yếu chờ I/O (mock LLM `sleep` ~200 ms) nên chạy song song tốt. Lên 50 thì RPS vẫn tăng (98.95) nhưng p95 vượt SLO (536 ms) — hàng đợi bắt đầu hình thành. Ở 100 thì RPS **giảm** (50.09) và p95 vọt lên 3.9 s: một process uvicorn duy nhất bão hòa (event loop, kết nối đồng thời), request xếp hàng chờ. Với 300 request, mức 50/100 chỉ chạy 3–6 giây nên số liệu có độ nhiễu cao hơn; kết luận định tính (bão hòa trước 100) vẫn rõ.

### 2.2 Tail latency (agent v2, concurrency 20, 500 request)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 210.8 | 234.2 | 499.9 |
| 0.03 (mặc định) | 266.9 | 483.4 | 1717.0 |
| 0.1 | 347.2 | 1698.4 | 1727.2 |

(File: `reports/load_v2_slow_0.json`, `slow_0.03`, `slow_0.1`.)

**Nhận xét:** Khi tăng tỉ lệ request chậm từ 0 → 10 %, **avg tăng ×1.6** (210 → 347 ms) nhưng **p95 tăng ×7** (234 → 1698 ms) và p99 ×3.5 (500 → 1727 ms). Percentile cao nhạy nhất với request chậm; p95 nhảy ngay khi tỉ lệ chậm vượt 5 % vì khi đó hơn 5 % request nằm ở "đuôi". Average che giấu chuyện này (347 ms trông vẫn "ổn" trong khi 1 trên 10 người chờ ~1.7 s), nên SLO phải đặt theo p95/p99, không theo average.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3 % (1/23) | 91.3 % (21/23) | **100 % (23/23)** |
| Avg tokens / câu | 58.0 | 109.0 | 115.6 |
| Tổng cost (USD) | 0.000417 | 0.000760 | 0.000807 |
| Cost / câu đúng (USD) | 0.000417 | 0.0000362 | 0.0000351 |
| Quality gate | FAIL (< 80 %) | PASS | PASS (`--min-accuracy 1.0`, 0 regression) |

(File: `reports/eval_v1.json`, `eval_v2.json`, `eval_v2_fixed.json`.)

**Những câu v2 trả lời sai ban đầu và cách sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` ("JWT khác gì API key…") | `token`, `hết hạn`, `chữ ký` — knowledge base không có tài liệu về JWT | Thêm entry KB `["jwt", "api key"]`: JWT là token tự chứa, có chữ ký số, có thời gian hết hạn; API key tĩnh, rotate thủ công |
| `scaling-03` ("Kubernetes HPA scale dựa trên…") | `cpu`, `memory`, `custom metrics` — KB không có tài liệu về HPA | Thêm entry KB `["hpa", "kubernetes"]`: HPA scale theo CPU, memory, và custom metrics (rps, độ dài queue) |

Sửa ở `develop/utils/mock_llm.py` (đồng bộ sang `production/utils/mock_llm.py`). Chạy lại với `--baseline reports/eval_v2.json`: 2 câu được cải thiện, **0 regression**.

**Kiểm tra quality gate cho v1:** `run_eval.py --url <v1> --baseline reports/eval_v2.json` báo 20 câu regression, gate ❌ FAIL, exit code **1** — đủ để chặn merge trong CI (một bước GitHub Actions chạy lệnh này sẽ fail job khi exit ≠ 0).

**Nhận xét về trade-off v1 / v2:** v2 tốn gần gấp đôi token (58 → 109, +88 %) và cost tổng tăng ~82 %, p95 latency tăng ~33 ms (201.7 → 234.6 ms) do thêm bước retrieval. Đổi lại accuracy từ 4.3 % lên 91.3 % (100 % sau khi sửa KB) nên **cost / câu đúng giảm ~11 lần** (0.000417 → 0.0000362). v1 rẻ nhưng gần như không trả lời đúng — "rẻ" vô nghĩa nếu đáp án sai.

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải: `screenshots/grafana-dashboard.png` (Traffic, Error rate 19.58 % trong thí nghiệm A, p95, in-flight, instances up, cost, 2 instance)
- [x] Trace chậm trong Jaeger: `screenshots/jaeger-slow-trace.png`
- [x] Trace lỗi trong Jaeger (có dấu lỗi ở span HTTP, `agent.run` và `chat mock-llm-small`): `screenshots/jaeger-error-trace.png`
- [x] Trang Alerts của Prometheus có alert đang **firing**: `screenshots/prometheus-alert-firing.png` (AgentHighErrorRate + LLMCostBurnRateHigh) và `screenshots/prometheus-alert-instance-down.png` (thí nghiệm D)

Unit test alert: `promtool test rules alert_rules_test.yml` → `SUCCESS`.

### 4.2 Thí nghiệm "phá hệ thống"

Tải nền: Locust headless 30 user (ramp 5/s). Thời gian đo từ lúc chạy `docker compose up -d` với cấu hình mới (giờ máy 15:xx) đến khi Prometheus chuyển alert sang `firing` (lấy từ `activeAt` + `for`).

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | ≈ 80 s (đổi 15:05:08 → pending 15:05:27 → firing ~15:06:27; `for: 1m`) | Error rate (19.58 %), Requests/s theo status (503) |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | ≈ 142–146 s (đổi 15:08:20 → pending 15:08:42 → firing ~15:10:42; `for: 2m`) | Latency p50/p95/p99 (p95/p99 vọt, p50 gần như không đổi) |
| C | `LLM_MODEL=mock-llm-large` | **Không chạy thí nghiệm này.** Tuy vậy `LLMCostBurnRateHigh` đã firing từ 15:01:17 (08:01:17 UTC) trong lúc chạy tải scaling 100 user: ~60 req/s × ~$4e-5 ≈ $8.6/giờ > ngưỡng $2/giờ | — | Cost burn rate (USD/giờ) |
| D | `docker pause production-agent-1` | `AgentInstanceDown` | ≈ 40 s (pause 15:11:43 → pending 15:11:52 → firing ~15:12:22; `for: 30s`) | Instances up (2 → 1), Requests/s theo instance |
| E | `AGENT_VERSION=v1` | **Không chạy thí nghiệm này** | — | Theo README: Retrieval hit ratio, tokens/s, bảng version |

**Thí nghiệm E không làm alert nào firing (theo thiết kế của lab; mình chưa chạy thực tế). Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**
Lỗi chất lượng (trả lời sai) không làm metric hạ tầng (latency, error, up) đổi màu — dashboard vẫn xanh. Phải có tín hiệu chất lượng riêng: (1) chạy eval trên golden dataset định kỳ / trong CI và chặn deploy khi accuracy giảm hoặc có regression; (2) lấy mẫu production request chạy LLM-as-judge/ chấm tự động rồi vẽ "accuracy theo thời gian" làm metric + alert; (3) thu thập phản hồi người dùng (thumbs up/down, tỉ lệ hỏi lại); (4) theo dõi metric gián tiếp như retrieval hit ratio, độ dài câu trả lời, tỉ lệ câu trả lời "mặc định/chung chung".

### 4.3 Debug bằng trace

Trace chậm lấy được khi bơm request qua Nginx:

- `trace_id`: `cac59cd0b71d1af84c4371b3239eb010`
- Tổng thời gian: **1710 ms** (log `http_request`: `"ms": 1710.0`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` — **1685.3 ms, ≈ 98.5 %** tổng; `agent.retrieve_context` chỉ 21.4 ms (≈ 1.3 %). Nghĩa là chậm do LLM upstream, không phải code của agent.
- Dòng log tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T08:08:00.530550+00:00", "level": "INFO", "service": "observable-agent", "instance": "29472c5882f2", "event": "llm_call", "trace_id": "cac59cd0b71d1af84c4371b3239eb010", "span_id": "3a466a6faf9c8f02", "request_id": "62794317ae9c", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 74, "output_tokens": 46, "cost_usd": 3.9e-05, "llm_ms": 1685.3}
{"ts": "2026-11-26T08:08:00.531391+00:00", "level": "INFO", "service": "observable-agent", "instance": "29472c5882f2", "event": "http_request", "trace_id": "cac59cd0b71d1af84c4371b3239eb010", "span_id": "3a466a6faf9c8f02", "request_id": "62794317ae9c", "method": "POST", "route": "/ask", "status": 200, "ms": 1710.0}
```

Trace lỗi: `trace_id` `0eb876d2115dcdfadfc238b581892b81` — `POST /ask` trả **503**, duration 101 ms, lỗi nằm ở span `chat mock-llm-small` (79.1 ms) và lan lên `agent.run` và span HTTP (`screenshots/jaeger-error-trace.png`).

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu dòng `/ask` trong `benchmark-results/scale_1_stats.csv` và `scale_3_stats.csv`:

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 59.97 | 190 | 230 | 1700 | 85 / 7135 (1.19 %) |
| 3 | 60.06 | 190 | 250 | 1700 | 82 / 7150 (1.15 %) |

**Giải thích kết quả:** Scale từ 1 lên 3 instance **không cải thiện** RPS (≈ 60) hay p95 (230 → 250 ms, thực tế nhiễu), p99 giữ nguyên 1700 ms. Có hai lý do:
1. **Tải không đủ để bão hòa 1 instance.** Locust là mô hình "closed loop": mỗi user chờ 0.5–2 s giữa hai request (`wait_time = between(0.5, 2)`), nên 100 user chỉ tạo ≈ 60 req/s bất kể server có bao nhiêu instance. 1 instance (RPS ≈ 98 ở concurrency 50 trong load test) vẫn gánh được mức này. Scale chỉ có ích khi offered load vượt khả năng của 1 instance.
2. **Nút thắt của p95/p99 không nằm ở năng lực xử lý mà ở LLM.** Request chậm là do mock LLM thêm ~1500 ms cho ~3 % request (`MOCK_SLOW_RATE`) — đó là độ trễ upstream mỗi request, thêm instance không làm nó nhanh hơn (panel "LLM latency" và trace cho thấy ~98 % thời gian nằm trong span `chat`). Tỉ lệ lỗi ~1.2 % cũng là lỗi upstream giả lập (`MOCK_ERROR_RATE=0.01`), không đổi theo số instance.

Để thấy lợi ích của scale cần tăng tải (nhiều user hơn / giảm wait time) tới khi 1 instance bão hòa — mình chưa chạy thêm mức đó.

---

## 6. Kết luận

- 3 điều học được về benchmark & observability:
  1. **Percentile, không phải average:** cùng một hệ thống, `MOCK_SLOW_RATE` 0 → 0.1 làm avg tăng ×1.6 nhưng p95 tăng ×7. SLO và alert phải đặt trên p95/p99.
  2. **Mỗi lớp công cụ trả lời một câu hỏi khác nhau:** dashboard báo "có vấn đề" (error 19.58 %, p95 vọt), Jaeger chỉ ra "chậm ở bước nào" (98.5 % ở span `chat`), log + `trace_id` cho "chuyện gì đã xảy ra". Eval mới bắt được lỗi chất lượng mà dashboard hạ tầng không thấy; benchmark scaling cho thấy thêm instance không giúp khi nút thắt là upstream/tải không đủ.
  3. **Alert phải thật sự được kiểm chứng:** đo được độ trễ phát hiện (≈ 40 s / 80 s / 142 s tùy `for`), và unit test bằng `promtool` giúp tin vào rule trước khi cần đến.
- Nếu đưa agent này lên production thật, mình sẽ thêm:
  - Metric/alert **chất lượng** (accuracy từ eval định kỳ hoặc LLM-as-judge trên mẫu production, tỉ lệ thumbs-down).
  - Giám sát **ở tầng load balancer / synthetic check từ bên ngoài** (lỗi 504 ở Nginx không xuất hiện ở metric của agent) và alert cho độ sâu hàng đợi / saturation (`agent_in_flight_requests`).
  - Alert cost theo ngày/tháng khớp với cost guard (ngưỡng $/giờ hiện tại đã bắn trong lúc chạy tải), alert tỉ lệ retrieval-hit thấp và cardinality của label.
  - Sampling trace (vd 10 % + luôn giữ trace lỗi/chậm) khi traffic lớn.

### Ghi chú trung thực / giới hạn

- Thí nghiệm C và E **chưa chạy**; kết quả cost alert ở dòng C là quan sát ngẫu nhiên từ tải scaling, không phải từ đổi model.
- Benchmark `develop/` chạy một process uvicorn trên Windows cùng lúc với Docker Desktop nên p95/RPS ở concurrency cao phụ thuộc máy; mức 50/100 chỉ 300 request (3–6 s).
- Sửa 1 lỗi trong `production/Dockerfile` của bài mẫu: thêm `ENV PYTHONUSERBASE=/home/agent/.local` — nếu không, user `agent` (home `/app`) không tìm thấy packages đã copy nên container crash vòng lặp với `ModuleNotFoundError: No module named 'uvicorn'`.
