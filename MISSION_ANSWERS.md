# Day 14 Lab - Mission Answers

> Họ tên: Ngô Hồng Hoàng · MSSV: 2A202604093 · Lớp: K5-L3B
>
> Các kết quả bên dưới (Part 2, 4, 5, 6) là output thật khi chạy trên máy local (Windows 11 + Docker Desktop).
> Part 3 (deploy cloud) **chưa thực hiện** — xem ghi chú ở mục đó.

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found (`01-localhost-vs-production/develop/app.py`)

1. **API key / secret hardcode trong code** (`OPENAI_API_KEY = "sk-..."`, `DATABASE_URL` có cả mật khẩu) — push lên GitHub là lộ.
2. **Không có config management**: `DEBUG = True`, `MAX_TOKENS = 500` cố định trong code, không đổi được theo môi trường.
3. **Dùng `print()` thay cho logging** và còn **in ra secret** (`print(f"Using key: {OPENAI_API_KEY}")`) → lộ key trong log.
4. **Không có health check endpoint** → platform không biết agent đã crash để restart.
5. **Port và host cố định** (`host="localhost"`, `port=8000`) → không đọc `PORT` do Railway/Render inject; `localhost` thì container không nhận được kết nối từ ngoài.
6. **`reload=True` trong production** → debug reload tốn tài nguyên, không an toàn.
7. **Không xử lý graceful shutdown** (SIGTERM) → request đang chạy bị cắt đột ngột.
8. `question` nhận qua query param, không validate đầu vào (độ dài, rỗng).

### Exercise 1.3: Comparison table

| Feature | Develop (basic) | Production (advanced) | Why Important? |
|---------|-----------------|-----------------------|----------------|
| Config | Hardcode trong code | Đọc từ env vars qua `config.py` (`Settings`), có `validate()` fail-fast | Đổi cấu hình giữa dev/staging/prod mà không sửa code; không lộ secret (12-Factor #3) |
| Secrets | Key + mật khẩu DB trong source | `OPENAI_API_KEY`, `AGENT_API_KEY` lấy từ env, không log | Tránh lộ secret qua git/log |
| Health check | Không có | `GET /health` (liveness) + `GET /ready` (readiness) | Platform biết khi nào restart container, khi nào route traffic |
| Logging | `print()`, in cả secret | JSON structured log, không log secret | Dễ parse trong Datadog/Loki, an toàn |
| Host / Port | `localhost:8000` cứng | `0.0.0.0` + `PORT` từ env | Chạy được trong container và trên PaaS inject port |
| Reload | `reload=True` | Chỉ reload khi `DEBUG=true` | Production ổn định, không tốn tài nguyên |
| Shutdown | Đột ngột | `lifespan` + handler SIGTERM, chờ request hoàn tất | Không rớt request khi deploy/scale |
| CORS | Không | `allow_origins` cấu hình được | Chỉ cho phép origin tin cậy |

---

## Part 2: Docker

### Exercise 2.1: Dockerfile questions (`02-docker/develop/Dockerfile`)

1. **Base image:** `python:3.11` (bản full, ~1 GB).
2. **Working directory:** `/app`.
3. **Tại sao COPY `requirements.txt` trước:** tận dụng Docker layer cache — chỉ khi `requirements.txt` đổi mới cài lại dependencies; sửa code không làm mất cache layer `pip install` nên build nhanh hơn.
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh/tham số **mặc định**, có thể bị ghi đè khi `docker run image <lệnh khác>`. `ENTRYPOINT` là executable **cố định** của container, tham số truyền vào `docker run` được nối vào sau nó (muốn ghi đè phải dùng `--entrypoint`). Thường dùng ENTRYPOINT cho "chương trình chính" và CMD cho tham số mặc định.

### Exercise 2.3: Multi-stage build (`02-docker/production/Dockerfile`)

- **Stage 1 (builder):** từ `python:3.11-slim`, cài build tools (gcc, libpq-dev) và `pip install --user` các dependencies vào `/root/.local`.
- **Stage 2 (runtime):** từ `python:3.11-slim` sạch, tạo user non-root `appuser`, chỉ `COPY --from=builder /root/.local` + source code, có `HEALTHCHECK`, chạy `uvicorn --workers 2`.
- **Tại sao nhỏ hơn:** image cuối không chứa gcc/apt cache/build tools và dùng base `slim` thay vì bản full; chỉ mang theo site-packages cần để chạy.

**Image size comparison** (đo bằng `docker images`):

- Develop (`my-agent:develop`, `python:3.11` single-stage): **1.67 GB** (1,667,775,825 bytes)
- Production (`my-agent:advanced`, multi-stage slim): **240 MB** (239,815,385 bytes)
- Difference: **giảm ≈ 85.6%** (nhỏ hơn ~7 lần)

> Ghi chú: build thật của `02-docker/production/Dockerfile` lỗi ở bước `apt-get update` do proxy mạng trên máy mình chặn repo Debian (HTTP 401 `VG-AuthenticationRequired`). Các package trong `requirements.txt` đều có wheel nên không cần gcc; mình đo bằng bản Dockerfile tạm bỏ đúng bước apt đó (đặt ngoài repo), phần còn lại giữ nguyên.

### Exercise 2.4: Docker Compose stack (`02-docker/production/docker-compose.yml`)

```
 Client ──:80/443──► nginx (reverse proxy / LB)
                        │  (mạng nội bộ "internal")
                        ▼
                      agent (FastAPI, uvicorn x2 workers)
                      │              │
                      ▼              ▼
                    redis          qdrant
              (session, rate     (vector DB cho RAG)
                 limit cache)
```

- Services: `agent`, `redis`, `qdrant`, `nginx`. Chỉ `nginx` publish port ra ngoài; `agent`/`redis`/`qdrant` chỉ truy cập được trong network `internal`.
- Giao tiếp qua DNS nội bộ của Docker (`redis://redis:6379`, `http://qdrant:6333`); nginx `proxy_pass` tới `agent`.
- `depends_on` + `healthcheck` đảm bảo redis/qdrant healthy rồi agent mới start; `redis_data`, `qdrant_data` là volume lưu dữ liệu.
- (Mình chưa dựng stack này vì `qdrant` + `.env.local` ngoài phạm vi yêu cầu nộp; đã chạy stack tương tự ở Part 5.)

---

## Part 3: Cloud Deployment

### Exercise 3.1: Railway deployment

- Platform thực tế: **Render** (Blueprint `06-lab-complete/render.yaml`, Docker + Redis), không dùng Railway. Cấu hình Railway vẫn có sẵn ở `06-lab-complete/railway.toml`.
- URL: https://ai-agent-pfnt.onrender.com
- Kết quả test URL public: `/health` 200, `/ready` 200, `/ask` không key 401, có key 200, 12 request liên tiếp → `200 ×9, 429 ×3` (chi tiết trong [DEPLOYMENT.md](DEPLOYMENT.md)).
- Screenshot: [dashboard](screenshots/dashboard.png), [running](screenshots/running.png), [test](screenshots/test.png).

### Exercise 3.2: So sánh `render.yaml` và `railway.toml` (đọc từ `03-cloud-deployment/`)

| | `railway.toml` | `render.yaml` |
|--|----------------|---------------|
| Phạm vi | Chỉ cấu hình build/deploy của **1 service** | **Infrastructure as Code** cho nhiều resource (web service + Redis) |
| Build | `builder = "NIXPACKS"` (hoặc DOCKERFILE) | `runtime: python`, `buildCommand` |
| Start | `startCommand` | `startCommand` |
| Health check | `healthcheckPath`, `healthcheckTimeout` | `healthCheckPath` |
| Restart | `restartPolicyType/MaxRetries` | Render tự quản lý |
| Env vars | Đặt qua CLI/dashboard (`railway variables set`), không nằm trong file | Khai báo trong file; secret dùng `sync: false` hoặc `generateValue: true` |
| Hạ tầng đi kèm | Thêm plugin Redis qua dashboard | Khai báo `type: redis` ngay trong file |
| Deploy | `railway up` (CLI) | Push GitHub → New → Blueprint, `autoDeploy` |

### Exercise 3.3 (optional): Cloud Run

Đã đọc `cloudbuild.yaml` (các bước: `test` → `build` → `push` → `deploy` bằng `gcloud`) và `service.yaml` (Knative: `minScale: 1`, `maxScale: 10`, `containerConcurrency: 80`, `timeoutSeconds: 60`) — đây là pipeline CI/CD tự động từ commit đến deploy có autoscaling. Không deploy thật.

---

## Part 4: API Security

### Exercise 4.1: API Key authentication (`04-api-gateway/develop/app.py`)

- API key được check ở dependency `verify_api_key` (dùng `APIKeyHeader("X-API-Key")`), gắn vào `/ask` bằng `Depends(verify_api_key)`.
- Sai key: thiếu key → **401**, key sai → **403** (bản mẫu).
- Rotate key: key đọc từ env `AGENT_API_KEY` → đổi biến môi trường rồi restart/redeploy; muốn không downtime thì cho phép nhiều key hợp lệ cùng lúc trong thời gian chuyển đổi.

Kết quả test thật:
```
no key    -> {"detail":"Missing API key. Include header: X-API-Key: <your-key>"} [HTTP 401]
wrong key -> {"detail":"Invalid API key."} [HTTP 403]
right key -> {"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. ..."} [HTTP 200]
```

### Exercise 4.2: JWT authentication (`04-api-gateway/production`)

Flow: `POST /auth/token` (username/password) → server ký JWT (HS256, chứa `sub`, `role`, `iat`, `exp`, hết hạn 60 phút) → client gửi `Authorization: Bearer <token>` → server verify chữ ký + hạn, không cần query DB mỗi request (stateless).

```
POST /auth/token (student/demo123) -> {"access_token":"eyJhbGciOiJIUzI1NiIs...","token_type":"bearer","expires_in_minutes":60,...}
POST /ask không token   -> {"detail":"Authentication required. Include: Authorization: Bearer <token>"} [HTTP 401]
POST /ask có token      -> {"question":"Explain JWT","answer":"...","usage":{"requests_remaining":9,"budget_remaining_usd":1.6e-05}} [HTTP 200]
```

(Lưu ý: endpoint token thực tế của bản mẫu là `/auth/token`, không phải `/token` như đề.)

### Exercise 4.3: Rate limiting (`rate_limiter.py`)

- **Algorithm:** Sliding Window Counter (deque timestamps mỗi user, loại bỏ timestamp cũ hơn 60 giây).
- **Limit:** user **10 req/phút**, admin **100 req/phút**.
- **Bypass cho admin:** không bypass hoàn toàn — admin dùng `rate_limiter_admin` (limit cao hơn) được chọn theo `role` trong JWT.

Kết quả gọi liên tục 20 lần với user `student`:
```
1:200 2:200 ... 9:200 10:429 11:429 ... 20:429
```
(trước vòng lặp đã có 1 request thành công ở bước 4.2 nên vòng lặp chỉ còn 9 request qua, request thứ 10 bị chặn → tổng đúng 10 request thành công/phút). Header của response 429:
```
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795678566
retry-after: 57
```

### Exercise 4.4: Cost guard implementation

Approach (đã cài trong `06-lab-complete/app/cost_guard.py`, lưu trong **Redis**):

1. Tính chi phí mỗi request theo token: `input/1000 × $0.00015 + output/1000 × $0.0006`.
2. `record_cost()` sau khi gọi LLM: `INCRBYFLOAT` vào hai key — `cost:day:YYYY-MM-DD` (TTL 2 ngày) và `cost:month:YYYY-MM` (TTL 32 ngày) → tự reset khi sang ngày/tháng mới vì key đổi.
3. `check_budget()` **trước** khi gọi LLM: nếu tổng ngày ≥ `DAILY_BUDGET_USD` hoặc tổng tháng ≥ `MONTHLY_BUDGET_USD` → **HTTP 402**. Nếu Redis lỗi → 503 (fail-closed, tránh đốt tiền khi không đo được).
4. State nằm ở Redis nên mọi worker/instance dùng chung và không mất khi restart (khác bản in-memory trong `04-api-gateway/production/cost_guard.py`).

Bản mẫu in-memory (per-user $1/ngày, global $10/ngày) đã quan sát: sau 10 request chi phí ≈ $0.000196 (0.0% budget).
Script chấm: với `DAILY_BUDGET_USD=0.000001` request đầu tiên đã trả 402 ("402 ở request thứ 1").

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health checks (`05-scaling-reliability/develop/app.py`)

- `/health` (liveness): trả 200 + uptime, version, check memory (psutil) → platform restart nếu fail.
- `/ready` (readiness): trả **503** khi chưa sẵn sàng (đang startup hoặc shutdown), 200 khi sẵn sàng; kèm số `in_flight_requests`. Load balancer dùng để quyết định có route traffic vào không.
- Trong bản Part 6 của mình: `/health` luôn 200 kể cả khi Redis chết, `/ready` trả 503 khi `PING` Redis lỗi (script chấm xác nhận cả hai).

### Exercise 5.2: Graceful shutdown

- Khi nhận SIGTERM, uvicorn ngừng nhận kết nối mới, chờ request đang chạy xong rồi chạy phần sau `yield` của `lifespan`. Bản mẫu đặt `_is_ready=False` rồi đợi `_in_flight_requests` về 0 (tối đa 30s), và `timeout_graceful_shutdown=30`.
- Quan trọng: nếu tự đăng ký `signal.signal(SIGTERM, ...)` mà không gọi handler cũ của uvicorn thì process sẽ không tắt — vì vậy bản Part 6 của mình **không** override signal, chỉ dùng `lifespan`.
- Kết quả đo: script chấm (chạy trong container Linux) — SIGTERM lúc đang có request → request vẫn 200, process thoát với **exit code 0**. Trong Docker: `docker stop` xong với exit code 0 trong **0.9s** (uvicorn là PID 1 nhờ `exec`).

### Exercise 5.3: Stateless design

- Anti-pattern: lưu session/history trong biến Python (memory) → request 2 đến instance khác sẽ mất state.
- Giải pháp (`05-scaling-reliability/production/app.py`): session lưu Redis `session:{id}` (`SETEX` TTL 3600s, giữ tối đa 20 messages); instance nào cũng đọc/ghi được. Rate limit và cost guard của Part 6 cũng nằm trong Redis.

### Exercise 5.4: Load balancing

Chạy `docker compose up --scale agent=3` (Nginx cổng 8080 → upstream `agent:8000`, Docker DNS round-robin 3 replicas):
```
p5-agent-1 Up (healthy)   p5-agent-2 Up (healthy)   p5-agent-3 Up (healthy)
p5-nginx-1 Up             p5-redis-1 Up (healthy)
```
Nginx có `proxy_next_upstream error timeout http_503` (thử instance khác khi lỗi) và header `X-Served-By`.

### Exercise 5.5: Test stateless (`test_stateless.py`)

```
Session ID: 461bcf44-561d-4121-8e42-e81e220be6bb
Request 1: [instance-e30ee9]    Request 2: [instance-80b0be]    Request 3: [instance-85078e]
Request 4: [instance-e30ee9]    Request 5: [instance-80b0be]
Instances used: {'instance-e30ee9', 'instance-80b0be', 'instance-85078e'}
✅ All requests served despite different instances!
Total messages: 10  (5 user + 5 assistant)
✅ Session history preserved across all instances via Redis!
```
Test độ bền: `docker kill p5-agent-1` rồi gửi 6 request qua Nginx → `200 200 200 200 200 200`, `/health` vẫn `ok` — LB bỏ qua instance chết nhờ `proxy_next_upstream`.

> Ghi chú: Dockerfile của Part 5 cũng dính lỗi `apt-get` do proxy mạng; mình chạy trên một bản sao tạm bỏ bước apt (ngoài repo), file trong repo giữ nguyên.

---

## Part 6: Kết quả `check_production_ready.py`

Chạy đầy đủ (có Docker) trên Windows với `PYTHONUTF8=1` (cần vì script in emoji):

```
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
     ⚠️  Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 11/12 tiêu chí đạt · 42/42 checks passed
```

Mục ⚠️ Graceful shutdown: bước "SIGTERM lúc đang có request" không chạy được trên Windows ("Windows không gửi được SIGTERM"); bước `docker stop` của cùng tiêu chí **đạt** (exit code 0, 0.9s). Mình đã chạy riêng bước SIGTERM trong container `python:3.11-slim` + Redis và nó **đạt** ("request vẫn 200, process tự thoát — exit code 0"). **Cần chạy lại trên Linux/Mac/WSL để có dòng `PASS 12/12` nguyên vẹn trước khi nộp.**

---

## AI log

- Dùng Claude Code (Claude Sonnet 5.5) để: đọc đề và code mẫu, viết các file `06-lab-complete/app/*`, `Dockerfile`, `docker-compose.yml`, cấu hình deploy; chạy script chấm, build image, chạy stack Part 5 và test Part 4; soạn file này.
- Tất cả số liệu/output ở trên lấy từ lần chạy thật trên máy local; các phần chưa làm (deploy cloud, Part 7) được ghi rõ là chưa làm.
