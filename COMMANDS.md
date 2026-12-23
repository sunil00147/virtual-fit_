# Commands

## Local project setup

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
```

Create `.env` from the example and keep credentials only in `.env`:

```dotenv
QWEN_API_URL=http://192.168.0.56:8888/v1/chat/completions
QWEN_MODEL=qwen3.5-4b

MONGODB_URI=
MONGODB_DATABASE=ecomm
MONGODB_ITEMS_COLLECTION=items
MONGODB_VTON_COLLECTION=vton_item
MONGODB_FAILED_COLLECTION=vton_item_failed
MONGODB_DRY_RUN=true

SCHEDULE_INTERVAL_MINUTES=60
SCHEDULED_CSV_PATH=
```

`SCHEDULED_CSV_PATH=` uses `ecomm.items.csv` in the project directory.

## Local API/dashboard

Start without reload during batch processing:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python -m uvicorn pilot:app --host 127.0.0.1 --port 8000
```

Health and dashboard:

```bash
curl -fsS http://127.0.0.1:8000/health
open http://127.0.0.1:8000/
```

## Local scheduled batch

Start the Python scheduler:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python scheduler.py
```

Scheduler settings are read from `.env`:

```dotenv
SCHEDULE_INTERVAL_MINUTES=60
SCHEDULED_CSV_PATH=
```

An overlap lock prevents concurrent scheduled runs. Log:

```text
batch_work/scheduler.log
```

Stop:

```text
Ctrl+C
```

Celery/Redis are deferred: the current scheduled local batch uses Python `schedule`, SQLite/MongoDB, and overlap locking.

## MongoDB

Run one MongoDB scheduler pass:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python mongo_cron.py
```

Limit items for a test:

```bash
python mongo_cron.py 10
```

The runner queries MongoDB `items` for records that are not deleted and do not have a terminal VTON result, processes up to `MONGO_SCHEDULER_LIMIT`, updates SQLite/MongoDB, and exits.

Example macOS cron entry every 15 minutes:

```cron
*/15 * * * * cd "/Users/sunil/Desktop/image preprocessing" && /Users/sunil/Desktop/image preprocessing/.venv/bin/python mongo_cron.py >> batch_work/mongo_cron.log 2>&1
```

Test connection:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python - <<'PY'
from dotenv import dotenv_values
from pymongo import MongoClient

values = dotenv_values(".env")
client = MongoClient(values["MONGODB_URI"], serverSelectionTimeoutMS=5000)
db = client[values["MONGODB_DATABASE"]]
print(db.command("ping"))
client.close()
PY
```

Keep `MONGODB_DRY_RUN=true` for previews.

Live task sync script:

```bash
MONGODB_DRY_RUN=false python sync_mongo_task.py TASK_ID
```

Collections:

- `items`
- `vton_item`
- `vton_item_failed`

Do not commit `.env` or credentials.

## Connect to Qwen on Linux RTX server from macOS

Tested server:

```text
http://192.168.0.56:8888
```

Port 8888 is reachable from the Mac and serves an OpenAI-compatible vLLM/FastAPI API. Root `/` may return 404; use `/docs`, `/openapi.json`, `/v1/models`, or `/v1/chat/completions`.

List models:

```bash
curl -sS http://192.168.0.56:8888/v1/models | python3 -m json.tool
```

The currently served model reported by the server is `qwen3.5-4b`, not necessarily `Qwen/Qwen3.5-2B`. Use the exact `id` returned by `/v1/models`.

Health:

```bash
curl -i --max-time 10 http://192.168.0.56:8888/health
```

API documentation:

```text
http://192.168.0.56:8888/docs
```

Simple text test:

```bash
curl -sS --max-time 30 \
  http://192.168.0.56:8888/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3.5-4b",
    "messages": [{"role": "user", "content": "Reply with OK only."}],
    "max_tokens": 16
  }'
```

The model may use a hidden reasoning phase; use `/no_think` or set a system prompt only if the server/model supports it and test the returned format.

Vision request with a public image URL:

```bash
curl -sS --max-time 60 \
  http://192.168.0.56:8888/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3.5-4b",
    "messages": [{
      "role": "user",
      "content": [
        {"type": "image_url", "image_url": {"url": "https://example.com/image.jpg"}},
        {"type": "text", "text": "Analyze this garment image and return only valid JSON."}
      ]
    }],
    "max_tokens": 500
  }'
```

Vision request with a local Mac image (base64):

```bash
export IMAGE="/absolute/path/to/image.jpg"

python3 - <<'PY'
import base64, json, os, urllib.request

image_path = os.environ["IMAGE"]
model = "qwen3.5-4b"
with open(image_path, "rb") as f:
    encoded = base64.b64encode(f.read()).decode()

payload = {
    "model": model,
    "messages": [{
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
            {"type": "text", "text": "Analyze this garment image and return only valid JSON."},
        ],
    }],
    "max_tokens": 500,
}

request = urllib.request.Request(
    "http://192.168.0.56:8888/v1/chat/completions",
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(request, timeout=60) as response:
    print(response.read().decode())
PY
```

## Qwen/Qwen3.5-2B local Hugging Face model

Model page:

```text
https://huggingface.co/Qwen/Qwen3.5-2B
```

The model is approximately 4.57 GB for the primary safetensors file and requires an image-text-to-text model runtime.

Install PyTorch using the CUDA build appropriate for the NVIDIA driver/CUDA environment:

```bash
python -m pip install --upgrade pip
python -m pip install torch torchvision torchaudio
python -m pip install transformers accelerate huggingface_hub pillow safetensors sentencepiece
```

Verify NVIDIA and PyTorch:

```bash
nvidia-smi
python -c "import torch; print('torch', torch.__version__); print('cuda', torch.cuda.is_available()); print('gpu', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none')"
```

Hugging Face login:

```bash
huggingface-cli login
```

Or use an environment variable:

```bash
export HF_TOKEN="replace_with_your_token"
```

Download/cache the model:

```bash
huggingface-cli download Qwen/Qwen3.5-2B --local-dir ./models/Qwen3.5-2B
```

Modern Transformers loading example:

```bash
python - <<'PY'
from PIL import Image
import torch
from transformers import AutoProcessor, AutoModelForImageTextToText

model_id = "Qwen/Qwen3.5-2B"
device = "cuda" if torch.cuda.is_available() else "cpu"

processor = AutoProcessor.from_pretrained(model_id)
model = AutoModelForImageTextToText.from_pretrained(
    model_id,
    torch_dtype=torch.float16 if device == "cuda" else torch.float32,
    device_map="auto",
)

image = Image.open("example.jpg").convert("RGB")
messages = [{
    "role": "user",
    "content": [
        {"type": "image", "image": image},
        {"type": "text", "text": "Analyze this garment image and return only JSON."},
    ],
}]

inputs = processor.apply_chat_template(
    messages,
    add_generation_prompt=True,
    tokenize=True,
    return_dict=True,
    return_tensors="pt",
).to(device)

generated_ids = model.generate(**inputs, max_new_tokens=300)
prompt_len = inputs["input_ids"].shape[1]
print(processor.batch_decode(generated_ids[:, prompt_len:], skip_special_tokens=True)[0])
PY
```

If `AutoModelForImageTextToText` is unavailable or the installed Transformers version lacks the model architecture, upgrade Transformers first:

```bash
python -m pip install --upgrade transformers
python -c "import transformers; print(transformers.__version__)"
```

If the model requires a Transformers version/new architecture from a custom source, prefer the model card and repository’s official `trust_remote_code`/requirements instructions rather than guessing. Public model downloads and private/local execution are separate; confirm licensing and access requirements.

VRAM guidance:

- Start with one worker and `device_map="auto"`.
- Use FP16/BF16 only if supported and tested.
- `4.57 GB` safetensors may use more runtime memory due to weights, activations, processor state, and CUDA overhead.
- RTX GPU memory should be tested; do not assume the safetensors size equals maximum VRAM usage.
- Run with `CUDA_VISIBLE_DEVICES=0` for one GPU.

```bash
CUDA_VISIBLE_DEVICES=0 python your_inference_script.py
```

Before production, test:

- Technical rejection before model load/call.
- JSON-only response parsing.
- 500x500 lower bound.
- GPU worker concurrency.
- VRAM/OOM behavior.
- Power-loss/restart behavior.

Run commands from macOS Terminal unless a section says otherwise.

## 1. Project directory

```bash
cd "/Users/sunil/Desktop/image preprocessing"
```

## 2. Python environment

Create or activate the project virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python --version
```

If the environment already exists:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
```

Do not activate `/Users/sunil/Desktop/.venv` for this project unless it contains the project dependencies.

## 3. Install Python dependencies

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

For local SQLite-only operation, also verify the required packages:

```bash
python -m pip show fastapi uvicorn pillow numpy opencv-python-headless httpx python-dotenv pydantic
```

## 4. Environment variables

Copy the example file:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
cp .env.example .env
```

Edit it:

```bash
nano .env
```

Example:

```dotenv
GEMINI_API_KEY=replace_me
GEMINI_MODEL=replace_or_leave_default
MONGODB_URI=
MONGODB_DATABASE=ecomm
MONGODB_ITEMS_COLLECTION=items
MONGODB_VTON_COLLECTION=vton_item
```

Never commit `.env`.

## 5. Initialize local SQLite

SQLite is created automatically by the application/store module, but can be initialized explicitly:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python -c "import sqlite_store; sqlite_store.initialize(); print(sqlite_store.get_db_path())"
```

Inspect SQLite:

```bash
sqlite3 batch_work/vton.db ".tables"
sqlite3 batch_work/vton.db "PRAGMA table_info(vton_item);"
```

Count status rows:

```bash
sqlite3 -header -column batch_work/vton.db \
  "SELECT vton_status, COUNT(*) AS count FROM vton_item GROUP BY vton_status;"
```

## 6. Start the local API/dashboard

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python -m uvicorn pilot:app --host 127.0.0.1 --port 8001 --reload
```

Open:

```text
http://127.0.0.1:8001
```

Health check:

```bash
curl -fsS http://127.0.0.1:8001/health
```

Dashboard API data:

```bash
curl -fsS http://127.0.0.1:8001/dashboard/data
```

Stop the server:

```text
Press Ctrl+C in the terminal running Uvicorn.
```

If port 8001 is busy:

```bash
python -m uvicorn pilot:app --host 127.0.0.1 --port 8002 --reload
```

Open `http://127.0.0.1:8002`.

## 7. Upload a local CSV batch

Ensure the CSV contains `_id`, `app_user_id`, `store_id`, and `item_image`.

```bash
cd "/Users/sunil/Desktop/image preprocessing"
curl --fail-with-body \
  -X POST "http://127.0.0.1:8001/batch/csv/local" \
  -F "csv_file=@ecomm.items.csv"
```

The response contains `task_id`.

Check status:

```bash
curl "http://127.0.0.1:8001/batch/csv/local/TASK_ID"
```

Check SQLite-backed task results:

```bash
curl "http://127.0.0.1:8001/batch/csv/local/TASK_ID/results?offset=0&limit=100"
```

## 8. Technical validation checks

Before model/LLM execution, validate:

- File is not empty.
- Image opens successfully.
- Image is not corrupt.
- Format is supported.
- Width is at least 500.
- Height is at least 500.

Technical failure should set:

```text
technical_status=rejected
vton_status=rejected
analysis_status=skipped
```

Do not call the model for a technical rejection.

Example technical JSON:

```json
{
  "corrupt": false,
  "format": "JPEG",
  "width": 960,
  "height": 1280,
  "aspect_ratio": 0.75,
  "sharpness_laplacian_variance": 123.2819,
  "mean_brightness": 132.9703
}
```

Expected for this example:

- Corrupt: pass.
- Format: pass.
- 960x1280: pass.
- Model can be called.

## 9. Docker Redis/Celery option

Use Docker Compose only if the queued worker architecture is needed.

Validate Compose:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
docker compose config
```

Build/start:

```bash
docker compose up -d --build
```

Status:

```bash
docker compose ps
```

Logs:

```bash
docker compose logs -f api worker redis
```

Stop but keep volumes:

```bash
docker compose down
```

Stop and remove volumes:

```bash
docker compose down -v
```

Redis health:

```bash
docker compose exec redis redis-cli ping
```

Expected:

```text
PONG
```

Worker task registration:

```bash
docker compose exec worker celery -A tasks inspect registered
```

Worker active tasks:

```bash
docker compose exec worker celery -A tasks inspect active
```

Worker status:

```bash
docker compose exec worker celery -A tasks inspect ping
```

## 10. Local Redis/Celery option

Start Redis:

```bash
redis-server
```

In another terminal, start a Celery worker:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
celery -A tasks worker --loglevel=info --concurrency=1
```

For GPU processing, start with concurrency 1 and increase only after VRAM testing.

Start FastAPI in another terminal:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python -m uvicorn pilot:app --host 127.0.0.1 --port 8000
```

Stop workers/API:

```text
Ctrl+C in each terminal.
```

Stop Redis:

```bash
redis-cli shutdown
```

## 11. Celery resume/recovery commands

Inspect registered tasks:

```bash
celery -A tasks inspect registered
```

Inspect active tasks:

```bash
celery -A tasks inspect active
```

Inspect worker ping:

```bash
celery -A tasks inspect ping
```

Revoke a task:

```bash
celery -A tasks control revoke TASK_ID
```

Terminate a task requires worker remote-control support and a running worker:

```bash
celery -A tasks control revoke --terminate TASK_ID
```

Use with care. The application should rely on durable MongoDB/SQLite checkpoints rather than Redis task state.

## 12. Redis persistence

Use Redis persistence appropriate to the environment:

- AOF or snapshots.
- Back up Redis data directory.
- Test restart recovery.

Redis is a broker/cache, not the authoritative result store.

## 13. MongoDB configuration

Rotate the MongoDB password if it was exposed.

Set environment variables in `.env`:

```dotenv
MONGODB_URI=mongodb://replace_me
MONGODB_DATABASE=ecomm
MONGODB_ITEMS_COLLECTION=items
MONGODB_VTON_COLLECTION=vton_item
```

Do not commit `.env`.

Test MongoDB shell connection if `mongosh` is installed:

```bash
mongosh "$MONGODB_URI"
```

Inside MongoDB shell:

```javascript
db.getSiblingDB("ecomm").getCollectionNames()
```

## 14. MongoDB dry-run

Before live writes:

1. Connect.
2. Validate database/collections.
3. Validate `items._id`/item key.
4. Read a 10-item sample.
5. Create indexes.
6. Run dry-run upsert logic.
7. Compare intended `items` fields with `vton_item`.

No application command can be guaranteed until the MongoDB integration code exists.

## 15. MongoDB indexes

Example MongoDB shell commands:

```javascript
use ecomm

db.vton_item.createIndex({ item_id: 1 }, { unique: true })
db.vton_item.createIndex({ store_id: 1 })
db.vton_item.createIndex({ app_user_id: 1 })
db.vton_item.createIndex({ vton_status: 1 })
db.vton_item.createIndex({ technical_status: 1 })
db.vton_item.createIndex({ batch_id: 1 })
```

## 16. MongoDB fields

Add to `items` and `vton_item`:

```text
category
product_type
vton_status
technical_status
analysis_status
vton_rejection_reason
vton_processed_at
vton_updated_at
```

Lifecycle `items.status` should remain unchanged.

## 17. MongoDB live update

Only after dry-run validation:

1. Upsert `vton_item`.
2. Update VTON fields on `items`.
3. Do not delete items.
4. Preserve lifecycle `status`.
5. Process deleted items if policy says so.
6. Log failed MongoDB item synchronizations.

## 18. Power-loss/restart recovery

On API/worker restart:

1. Load incomplete records from SQLite/MongoDB.
2. Reconcile `analysis_running`.
3. Reconcile `sync_pending`.
4. Requeue only incomplete records.
5. Skip terminal records.
6. Verify Redis task state versus durable item state.
7. Use idempotent upserts.

Do not trust Redis task state as the source of truth.

## 19. GPU/RTX local worker

Check NVIDIA GPU:

```bash
nvidia-smi
```

Start with one GPU and one worker:

```bash
celery -A tasks worker --loglevel=info --concurrency=1
```

GPU health should be checked before accepting jobs:

- GPU visible.
- Model loads successfully.
- Enough VRAM.
- Worker restarts cleanly.
- GPU OOM is logged separately.

## 20. Git status

```bash
cd "/Users/sunil/Desktop/image preprocessing"
git status
git branch --show-current
git remote -v
```

Safe ignore check:

```bash
git check-ignore -v .env batch_work/vton.db ecomm.items.csv
```

## 21. Stage and commit code

Review:

```bash
git diff
git diff --check
```

Stage source:

```bash
git add .gitignore .env.example Dockerfile PROGRESS.md COMMANDS.md STEP1_PLAN.md
git add pilot.py dashboard.py local_batch.py sqlite_store.py requirements.txt
git add celery_app.py tasks.py compose.yaml
```

Commit:

```bash
git commit -m "Update image preprocessing pipeline"
```

Push:

```bash
git push origin main
```

Force push only after deliberately replacing repository history:

```bash
git push --force-with-lease origin main
```

## 22. Large repository/push troubleshooting

Check repository size:

```bash
du -sh .git
git count-objects -vH
```

Check HTTPS timeout:

```bash
git config --global http.postBuffer 524288000
git push origin main
```

Use only if appropriate.

## 23. Before every run

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python --version
python -m pip show fastapi celery redis pymongo
docker compose ps
curl -fsS http://127.0.0.1:8001/health
```

## 24. Stop everything

Local Uvicorn/Celery:

```text
Ctrl+C
```

Docker:

```bash
docker compose down
```

Redis:

```bash
redis-cli shutdown
```

## Scheduler

Install schedule:

```bash
python -m pip install 'schedule>=1.2,<2'
```

Configure `.env`:

```dotenv
SCHEDULE_INTERVAL_MINUTES=60
SCHEDULED_CSV_PATH=/absolute/path/to/ecomm.items.csv
```

If `SCHEDULED_CSV_PATH` is empty or unset, the scheduler uses `ecomm.items.csv` in the project directory.

Start the scheduler:

```bash
cd "/Users/sunil/Desktop/image preprocessing"
source .venv/bin/activate
python scheduler.py
```

Logs:

```text
batch_work/scheduler.log
```

Stop:

```text
Ctrl+C
```
