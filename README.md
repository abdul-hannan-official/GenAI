# Generative AI Studio — How AI Creates Text, Images and Other Content

A complete, full-stack Generative AI web application built for a university Artificial Intelligence course project. It demonstrates how real Large Language Models (LLMs) and AI image-generation models synthesize brand-new text and visuals, persist generation history in SQLite, and surface real-time usage analytics in a clean, minimalist SaaS workspace.

---

## Features

- **AI Text Generator** (`POST /api/text/generate`):
  - 8 generation categories: Story Writing, Email Writing, Paragraph Generation, Question Answering, Text Summarization, Blog Writing, Creative Writing, and General AI Assistant.
  - Configurable **temperature (creativity)**, **maximum output length**, **writing tone** (Professional, Friendly, Academic, Creative, Simple), and **10 output languages**.
  - Copy to clipboard, Regenerate, Clear, live loading indicator, and clear error reporting.
- **AI Image Generator** (`POST /api/image/generate`):
  - Real AI image synthesis with **aspect ratio**, **dimensions**, **quality** (`standard` / `hd`), and **number of images** (1–4).
  - Pillow-based image validation, secure UUID file storage in `generated_images/`, one-click PNG download, regeneration, and an inline recent-images strip.
  - Never uses stock or placeholder images — if an image API key is not configured, the UI displays a clear configuration notice.
- **Persistent Generation History** (`/api/history`):
  - Real SQLite database via SQLAlchemy ORM persisting prompts, outputs, image paths, provider/model metadata, parameters, and UTC timestamps across restarts.
  - Filter by **All / Text / Images**, search prompts/content, inspect full details in a modal, copy text, download images, delete individual records (with automatic disk cleanup), or clear all history with confirmation.
- **Live Analytics Dashboard** (`GET /api/dashboard/stats`):
  - Real database counts for total, text, and image generations, 7-day stacked activity bar chart, text/image split bar, recent activity list, and one-click quick-start prompt examples.
- **About Generative AI**:
  - University presentation–ready educational module covering the generation workflow (`User Prompt → AI Model → Processing → Generated Content`), LLMs, diffusion models, real-world applications, advantages/limitations, and Traditional AI vs. Generative AI comparison.
- **Settings & Light/Dark Mode**:
  - Read-only backend health & masked provider configuration telemetry (API keys never leave the server), plus locally saved workspace preferences and full responsive support for desktop, tablet, and mobile.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.10+, FastAPI, Uvicorn, Pydantic v2, httpx (async REST client), Pillow, python-dotenv |
| **Database** | SQLite + SQLAlchemy 2.x ORM |
| **Frontend** | HTML5, Modern CSS3 (light/dark tokens), Vanilla JavaScript, Fetch API |
| **AI Providers (Modular)** | **Text:** Google Gemini, OpenAI (or OpenAI-compatible) · **Images:** Google Imagen / Gemini Image, OpenAI Images (DALL-E 3 / GPT-Image-1), Hugging Face Inference API, Stability AI |

---

## Project Architecture

```text
generative-ai-studio/
├── app/
│   ├── main.py                  # FastAPI entry point, lifespan DB init, routers, static serving
│   ├── config.py                # Environment variable loader (.env) & safe provider status
│   ├── database.py              # SQLAlchemy engine, SessionLocal, get_db, init_db
│   ├── models/
│   │   └── generation.py        # Generation ORM table definition
│   ├── schemas/
│   │   └── generation.py        # Pydantic request/response validation schemas
│   ├── services/
│   │   ├── ai_providers.py      # Modular real AI provider implementations & typed exceptions
│   │   ├── text_service.py      # Category/tone prompt framing & SQLite text persistence
│   │   └── image_service.py     # Image validation (Pillow), UUID file storage & DB persistence
│   └── routes/
│       ├── text.py              # POST /api/text/generate
│       ├── image.py             # POST /api/image/generate, GET /api/images/{filename}
│       ├── history.py           # GET/DELETE /api/history & /api/history/{id}
│       ├── dashboard.py         # GET /api/dashboard/stats
│       └── system.py            # GET /api/health, GET /api/settings/status
├── frontend/
│   ├── index.html               # Single-page workspace shell (6 views + modals)
│   ├── css/style.css            # Minimalist responsive stylesheet (light & dark modes)
│   ├── js/
│   │   ├── app.js               # Router, Fetch API helper, Dashboard, Settings, Modals
│   │   ├── text.js              # Text Generator module
│   │   ├── image.js             # Image Generator module
│   │   └── history.js           # History management module
│   └── assets/favicon.svg
├── generated_images/            # Stored AI-generated PNG images
├── tests/test_api.py            # Automated API & persistence test suite
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Prerequisites

- **Python 3.10 or higher** (recommended: Python 3.11 or 3.12)
- **VS Code** (optional, recommended for running and presenting)
- A real AI API key:
  - **Recommended:** A **Google Gemini API Key** from [Google AI Studio](https://aistudio.google.com/apikey) (supports both `gemini-2.5-flash` for text and `imagen-3.0-generate-002` / `gemini-2.5-flash-image` for images).
  - Alternatively, you can configure **OpenAI**, **Hugging Face**, or **Stability AI** in `.env`.

---

## Setup & Running on Windows + VS Code

### 1. Open the project in VS Code

1. Open **VS Code**.
2. Go to **File → Open Folder…** and select the `generative-ai-studio` folder.
3. Open the integrated terminal with `` Ctrl + ` `` (PowerShell is the default in VS Code on Windows).

### 2. Create and activate a Python virtual environment

**Windows PowerShell:**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> If PowerShell blocks script execution, run once:
> `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`
> Or use Command Prompt (`cmd`):
> ```cmd
> python -m venv .venv
> .venv\Scripts\activate.bat
> ```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```powershell
pip install -r requirements.txt
```

### 4. Configure your API keys (`.env`)

Copy `.env.example` to `.env`:

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

Open `.env` in VS Code and add your real API key(s):

```env
TEXT_PROVIDER=gemini
GEMINI_API_KEY=your_real_google_gemini_api_key
GEMINI_TEXT_MODEL=gemini-2.5-flash

IMAGE_PROVIDER=gemini_imagen
GEMINI_IMAGE_MODEL=imagen-3.0-generate-002
```

#### Switching Image Providers (Optional)
If your Google AI Studio key does not have Imagen billing enabled, you can switch `IMAGE_PROVIDER` cleanly without touching Python code:
- **Gemini native image generation:** `IMAGE_PROVIDER=gemini_imagen` and `GEMINI_IMAGE_MODEL=gemini-2.5-flash-image`
- **Hugging Face Inference API:** `IMAGE_PROVIDER=huggingface`, `HUGGINGFACE_API_KEY=hf_...`, `HUGGINGFACE_IMAGE_MODEL=black-forest-labs/FLUX.1-schnell`
- **OpenAI Images:** `IMAGE_PROVIDER=openai`, `OPENAI_API_KEY=sk-...`, `OPENAI_IMAGE_MODEL=dall-e-3`
- **Stability AI:** `IMAGE_PROVIDER=stability`, `STABILITY_API_KEY=sk-...`, `STABILITY_IMAGE_MODEL=core`

### 5. Run the Backend Server

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 6. Open the Application

Open your web browser and navigate to:

- **Application UI:** `http://127.0.0.1:8000`
- **Interactive FastAPI Docs (Swagger UI):** `http://127.0.0.1:8000/docs`
- **Health Check Endpoint:** `http://127.0.0.1:8000/api/health`

---

## REST API Reference

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/text/generate` | Generate AI text with category, tone, language, temperature, and max tokens; persists to SQLite |
| `POST` | `/api/image/generate` | Generate 1–4 AI images with aspect ratio, dimensions, and quality; saves PNGs & DB records |
| `GET` | `/api/images/{filename}` | Securely serve or download (`?download=1`) a generated image |
| `GET` | `/api/history` | List persisted generations (`?type=text\|image&search=...&limit=50&offset=0`) |
| `GET` | `/api/history/{id}` | Retrieve a single generation record by ID |
| `DELETE` | `/api/history/{id}` | Delete an individual record (and its image file if applicable) |
| `DELETE` | `/api/history` | Clear all history records and stored images |
| `GET` | `/api/dashboard/stats` | Live counts, text/image split, 7-day daily activity, and recent generations |
| `GET` | `/api/health` | Backend liveness, SQLite connectivity, and provider readiness |
| `GET` | `/api/settings/status` | Secret-free configuration metadata for the Settings UI |

---

## Running Automated Tests

```powershell
pytest -v
```

---

## Troubleshooting

- **`python` is not recognized on Windows:** Reinstall Python from [python.org](https://www.python.org/downloads/) and check **"Add Python to PATH"**, or try `py -m venv .venv`.
- **`503 Service Unavailable — API key not configured`:** Ensure `.env` exists in the `generative-ai-studio/` folder (not `.env.example`), has a valid key without placeholder text, and restart Uvicorn after editing `.env`.
- **Imagen returns HTTP 403 / 404 on a free Gemini key:** Switch `GEMINI_IMAGE_MODEL=gemini-2.5-flash-image` or set `IMAGE_PROVIDER=huggingface` with a free Hugging Face token (`HUGGINGFACE_API_KEY`).
- **Port 8000 already in use:** Run with `--port 8001` and open `http://127.0.0.1:8001`.
- **Rate limit (HTTP 429):** Free API tiers enforce requests-per-minute limits; wait 30–60 seconds and click **Regenerate**.
