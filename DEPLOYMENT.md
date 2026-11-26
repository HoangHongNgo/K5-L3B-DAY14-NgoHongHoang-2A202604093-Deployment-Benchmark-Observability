# Deployment Information

## Public URL
https://ai-agent-pfnt.onrender.com

## Platform
Render (Blueprint từ `06-lab-complete/render.yaml`: web service Docker `ai-agent` + Key Value/Redis `agent-redis`, region Singapore, plan free)

> Lưu ý: gói free của Render "ngủ" khi không có traffic, request đầu tiên có thể mất ~30–60 giây.

## Test Commands

### Health Check
```bash
curl https://ai-agent-pfnt.onrender.com/health
# {"status":"ok"}   (HTTP 200)
```

### Readiness (kết nối Redis)
```bash
curl https://ai-agent-pfnt.onrender.com/ready
# {"status":"ready"}   (HTTP 200)
```

### Không có API key → 401
```bash
curl -X POST https://ai-agent-pfnt.onrender.com/ask \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# {"detail":"Invalid or missing API key"}   (HTTP 401)
```

### Có API key → 200
```bash
curl -X POST https://ai-agent-pfnt.onrender.com/ask \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "What is deployment?"}'
# {"question":"What is deployment?","answer":"Deployment là quá trình đưa code từ máy bạn lên server để người khác dùng được.","cost_usd":2.01e-05}   (HTTP 200)
```

### Rate limiting (10 req/phút) → 429
12 request liên tiếp (sau 1 request trước đó trong cùng phút) cho kết quả thật:
```
200 200 200 200 200 200 200 200 200 429 429 429
```

## Environment Variables Set
- `PORT` (Render tự cấp)
- `REDIS_URL` (nối tự động từ service `agent-redis`)
- `AGENT_API_KEY` (Render tự sinh bằng `generateValue: true`, không ghi vào repo)
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`, `MONTHLY_BUDGET_USD=10.0`
- `ENVIRONMENT=production`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png) — trang dịch vụ `ai-agent` trên Render: trạng thái Live, 3 lần deploy thành công
- [Service running](screenshots/running.png) — trang `/docs` của service public (`/health`, `/ready`, `/ask`)
- [Test results](screenshots/test.png) — output các lệnh curl thật (key đã ẩn); ảnh được dựng lại từ output, không phải chụp cửa sổ terminal
