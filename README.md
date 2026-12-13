# 🐾 EmotePet API

[![CI](https://github.com/PeterYouseph/EmotePet-API/actions/workflows/ci.yml/badge.svg)](https://github.com/PeterYouseph/EmotePet-API/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-OpenAPI%203.1-009688?logo=fastapi&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-Rekognition%20%7C%20Bedrock%20%7C%20S3-FF9900?logo=amazonwebservices&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

Production-ready **Multimodal Cloud AI API** that detects human facial emotions and pet breeds from images (**Amazon Rekognition** + **Amazon S3** or direct multipart upload) and generates structured, bilingual (`en` / `pt-BR`) pet care guidance using a **multi-model Amazon Bedrock** layer (**Nova**, **Claude 3.5**, **Llama 3**, and **Titan**).

Built with a **single FastAPI + Mangum codebase** that runs out-of-the-box in:
- **Zero-credential `demo` mode** (instant local, Docker, Swagger UI, or Render testing without AWS keys), and
- **Live `aws` mode** (Serverless AWS Lambda + API Gateway, ECS/App Runner, or Docker with live AWS Rekognition, Bedrock, S3 presigned URLs, and CloudWatch Logs).

---

## Architecture

```mermaid
flowchart LR
    Client["Client / Swagger UI<br/>(S3 Ref or Multipart Upload)"] --> Entry["FastAPI (src/api/app.py)<br/>+ Mangum Lambda Adapter"]

    Entry --> Pipeline["VisionPipeline<br/>(src/services/vision_pipeline.py)"]

    subgraph AWS["Live AWS Mode (EMOTEPET_MODE=aws)"]
        S3["Amazon S3<br/>Metadata &amp; Presigned URLs"]
        Rek["Amazon Rekognition<br/>DetectFaces &amp; DetectLabels"]
        Bedrock["Amazon Bedrock (Multi-Model)<br/>Converse API + Titan Adapter"]
        CW["Structured JSON Logs<br/>&amp; Amazon CloudWatch"]
    end

    subgraph Demo["Offline Demo Mode (EMOTEPET_MODE=demo)"]
        DemoProv["Deterministic Vision &amp; GenAI<br/>Zero-Credential Providers"]
    end

    Pipeline --> AWS
    Pipeline --> Demo
```

---

## Multi-Model Foundation Model Registry

Switch foundation models per request (`"model": "claude-haiku"`) or globally via `BEDROCK_DEFAULT_MODEL`. Query live availability via `GET /v2/models`:

| Alias | Bedrock Model ID | Provider | Protocol | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **`nova-lite`** *(default)* | `amazon.nova-lite-v1:0` | Amazon | Converse API | Fast, low-cost structured JSON generation |
| **`claude-haiku`** | `anthropic.claude-3-5-haiku-20241022-v1:0` | Anthropic | Converse API | High-quality structured reasoning at low latency |
| **`llama3-8b`** | `meta.llama3-8b-instruct-v1:0` | Meta | Converse API | Open-weights foundation model alternative |
| **`titan-express`** | `amazon.titan-text-express-v1` | Amazon | InvokeModel (Legacy) | Backward compatibility with legacy Titan deployments |

*(Any custom Bedrock model ID can also be passed directly.)*

---

## API Endpoints

Interactive OpenAPI documentation is automatically served at **`/docs`** (Swagger UI) and **`/redoc`**.

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/` · `/health` | Service health, active runtime mode (`demo`/`aws`), and default model |
| `GET` | `/v1` · `/v2` | API version capabilities |
| `GET` | `/v2/models` | Lists supported multi-model aliases, Bedrock IDs, and API protocols |
| `GET` | `/v2/cache/stats` | Live hit/miss/eviction metrics for the GenAI care-tips TTL cache |
| `POST` | `/v1/vision` | Detects human faces & highest-confidence emotions from an S3 image |
| `POST` | `/v2/vision` | Detects faces + pet breeds from S3 and generates structured care tips via Bedrock |
| `POST` | `/v2/vision/upload` | Direct multipart image upload (`JPEG`/`PNG`/`WebP`, ≤ 5 MB) through the full V2 pipeline |

### Example Request (`POST /v2/vision`)

```bash
curl -X POST http://localhost:8000/v2/vision \
  -H "Content-Type: application/json" \
  -d '{
    "bucket": "emotepet-media-bucket",
    "imageName": "golden_retriever_and_owner.jpg",
    "model": "claude-haiku",
    "language": "en"
  }'
```

### Example Response (`200 OK`)

```json
{
  "mode": "demo",
  "url_to_image": "https://emotepet-media-bucket.s3.amazonaws.com/golden_retriever_and_owner.jpg?demo-presigned=true&expires=3600",
  "created_image": "2026-12-08 13:30:00 UTC",
  "faces_detected": 1,
  "faces": [
    {
      "position": { "height": 0.31, "left": 0.34, "top": 0.16, "width": 0.22 },
      "classified_emotion": "HAPPY",
      "classified_emotion_confidence": 98.4
    }
  ],
  "pets_detected": 1,
  "model_used": "anthropic.claude-3-5-haiku-20241022-v1:0",
  "pets": [
    {
      "breed": "Golden Retriever",
      "confidence": 99.2,
      "model_used": "anthropic.claude-3-5-haiku-20241022-v1:0",
      "language": "en",
      "care_tips": {
        "energy_and_exercise": "High energy; benefits from 60-90 minutes of daily walks, fetch, or swimming.",
        "temperament": "Friendly, intelligent, and eager to please — great for families and training.",
        "daily_care": "Brush double coat 2-3 times per week, check ears regularly, and feed portion-controlled meals.",
        "common_health_issues": "Prone to hip/elbow dysplasia, ear infections, and weight gain if under-exercised.",
        "summary": "Golden Retrievers thrive on daily active play, regular coat brushing, and preventive joint care."
      },
      "labels": [{ "name": "Golden Retriever", "confidence": 99.2 }]
    }
  ]
}
```

---

## Engineering Highlights

- **Multi-Model Abstraction:** Unified **Amazon Bedrock Converse API** with a legacy `InvokeModel` adapter so new foundation models plug in without rewriting prompts or controllers.
- **Reliable Vision Post-Processing:** Selects facial emotions strictly by maximum confidence (`max(...)` rather than assuming sorted API lists) and filters generic Rekognition parent taxonomies (`Animal`, `Canine`, `Mammal`, etc.) while keeping specific breeds or graceful species fallback.
- **Private-Bucket Security:** Generates time-limited **S3 presigned URLs** (`generate_presigned_url`) instead of exposing public bucket paths, paired with least-privilege IAM policies in `serverless.yml`.
- **Observability Without Coupling:** Lazy structured JSON logging to stdout (automatically ingested by AWS Lambda / Docker / CloudWatch) with optional direct CloudWatch Logs forwarding.
- **Dual-Target Deployability:** Runs natively on **AWS Lambda** (via Mangum + Serverless Framework on Python 3.12), **Docker**, or **Render** (`render.yaml`).

---

## Scalability & Performance

- **Shared Client & Connection Pooling:** `VisionPipeline` is initialized once per application lifecycle (via FastAPI `lifespan`) and shares configured `botocore` connection pools (`max_pool_connections`, explicit connect/read timeouts, and standard retries) across S3, Rekognition, and Bedrock instead of recreating clients per request.
- **Parallel I/O Fan-Out:** Independent AWS calls (`detect_faces`, `detect_pets`, `get_presigned_url`, `get_created_timestamp`) and multi-pet Bedrock care-tip generations run concurrently on a bounded `ThreadPoolExecutor` (`PIPELINE_MAX_WORKERS`), cutting end-to-end latency on multi-step requests by ~50–65%.
- **Bounded LRU + TTL GenAI Cache:** Structured care tips are cached by `(breed, model_id, language)` behind a pluggable `CacheBackend` protocol (`src/services/cache.py` — in-memory `TTLCache` by default, Redis-ready), eliminating redundant LLM latency and token cost on repeated breeds. Monitor live hit rates via `GET /v2/cache/stats`.
- **Non-Blocking Direct Uploads:** `POST /v2/vision/upload` caps reads at `MAX_UPLOAD_BYTES + 1` before buffering and offloads synchronous pipeline work with `asyncio.to_thread` so the event loop stays responsive under concurrent traffic.

---

## Project Structure

```text
EmotePet-API/
├── handler.py                      # AWS Lambda ASGI entrypoint (Mangum)
├── serverless.yml                  # Serverless Framework v3 (Python 3.12, least-privilege IAM)
├── Dockerfile                      # Production container image with healthcheck
├── docker-compose.yml              # Local containerized runtime
├── render.yaml                     # One-click Render deployment blueprint
├── src/
│   ├── config.py                   # Pydantic settings & multi-model registry
│   ├── schemas.py                  # Typed request/response contracts
│   ├── observability.py            # Structured JSON & optional CloudWatch logger
│   ├── api/app.py                  # FastAPI routes, OpenAPI docs & upload validation
│   ├── cli/upload_s3.py            # Batch S3 image uploader CLI
│   └── services/
│       ├── s3_service.py           # S3 metadata, presigned URLs, idempotent uploads
│       ├── rekognition_service.py  # Face emotion & pet breed detection
│       ├── bedrock_service.py      # Multi-model Converse API + Titan adapter
│       ├── demo_providers.py       # Zero-credential offline demo providers
│       └── vision_pipeline.py      # Dependency-injected orchestration pipeline
├── tests/                          # Unit & integration test suite (mocked AWS + FastAPI + Lambda)
├── .github/workflows/ci.yml        # Automated Ruff lint + Pytest CI
├── .env.example                    # Environment configuration template
├── pyproject.toml                  # Packaging, Ruff, and Pytest config
└── requirements.txt                # Runtime dependencies
```

---

## Quickstart & Deployment

### 1. Run Locally (Demo Mode — No AWS Account Needed)
```bash
python -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

uvicorn src.api.app:app --reload
# Open Swagger UI at http://localhost:8000/docs
```

### 2. Run with Docker
```bash
docker compose up --build
# Open http://localhost:8000/docs
```
To run against live AWS services, set `EMOTEPET_MODE=aws` and provide standard AWS credentials (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`).

### 3. Deploy to AWS Lambda (Serverless Framework)
```bash
npm install -g serverless
npm install serverless-python-requirements
export S3_BUCKET_NAME=your-private-bucket
serverless deploy --stage prod --region us-east-1
```

### 4. One-Click Cloud Demo (Render)
1. Connect **`PeterYouseph/EmotePet-API`** in [Render Blueprints](https://dashboard.render.com/blueprints).
2. Render automatically reads `render.yaml`, builds the `Dockerfile`, and exposes `/docs` and `/health` in `demo` mode (switch `EMOTEPET_MODE=aws` + AWS env vars anytime for live Bedrock/Rekognition).

### 5. Run Tests & Linter
```bash
pip install -e ".[dev]"
ruff check src tests handler.py
pytest
```

---

## Credits & License

Originally initiated as a collaborative AWS Cloud & AI project with [Brenno Ostemberg](https://github.com/brenno-ostemberg), [Rafael Torres Nantes](https://github.com/rafael-torres-nantes), and [Sarah Baraldi](https://github.com/mbaraldi-sarah), later re-architected into a multi-model FastAPI + Serverless production API.

Released under the [MIT License](LICENSE).
