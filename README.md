# ClarityAI

Ask questions about uploaded PDFs, inspect the page behind each answer and compare revisions of a policy. ClarityAI combines local semantic search with Groq answer generation. Each signed-in user has a separate document library and saved conversations.

[Architecture and storage](docs/Architecture.md) · [Evaluation results](docs/Evaluation.md) · [Demo and acceptance guide](docs/ClarityAI-demo.md) · [Manager walkthrough](docs/Presentation.md)

## Try it with a leave policy

With three linked policies granting 20, 22 and 24 days respectively, **All documents** uses the applicable version for “How much annual leave do employees receive?” Ask “How has the leave policy evolved over the years?” to compare the linked versions. Select a particular older PDF to read what it says, with a warning when it is outdated or incomplete.

Uploading another file does not automatically make it a replacement. Register the original and link each revision. A replacement supersedes the earlier policy. An amendment changes specific provisions while the rest of the base policy remains applicable.

## Run locally

The tested development setup uses Ubuntu under WSL, Python 3.14, Node.js 24, Docker Desktop with Compose and PostgreSQL 17 with pgvector. The steps below use the repository root in Ubuntu with Docker integration enabled. Use separate terminals for the two servers. The existing Windows helper assumes a specific Ubuntu interpreter path, so use the direct commands on a new machine.

### 1. Prepare the environment

```bash
git clone https://github.com/VaidehiMagare/Clarity-AI.git
cd Clarity-AI
python3.14 -m venv ~/.venvs/clarityai
source ~/.venvs/clarityai/bin/activate
python -m pip install -r requirements.txt
python -m pip check
cp -n .env.example .env
```

In the local `.env`, replace both database password placeholders with distinct values. Set `GROQ_API_KEY` and a random `JWT_SECRET_KEY` of at least 64 characters. Generate the latter locally with `python -c "import secrets; print(secrets.token_hex(32))"`. Keep secrets out of commits and screenshots. Retain the example role names for the bundled database initialization.

### 2. Initialize a new development database

```bash
docker compose up -d --wait postgres
python -m scripts.configure_app_role
python -m alembic upgrade head
python -m alembic current
python -m uvicorn app.main:app --reload
```

The role configuration command sets the application role password. Run it on initial setup or when intentionally synchronizing that password. For subsequent starts, bring up PostgreSQL and start the API. Apply pending migrations when the schema changes. The database runs on loopback port 5433. The first embedding request may download model assets.

### 3. Start the web application

From the project root in a second terminal, run the following.

```bash
cd frontend
npm ci
npm run dev
```

Open [ClarityAI](http://127.0.0.1:3000), register, sign in and upload a text-based PDF. Wait for **PROCESSED** before asking a question. Use [health](http://127.0.0.1:8000/health) to check the API and [Swagger](http://127.0.0.1:8000/docs) for request schemas. For direct API testing, log in and authorize Swagger with the returned bearer token.

### Existing Windows workspace

For repeat starts, open Docker Desktop and run the [launcher](Launch-ClarityAI.ps1) from the repository root in Windows PowerShell 5.1 or PowerShell 7.

```powershell
.\Launch-ClarityAI.ps1
```

The launcher checks PostgreSQL and database connectivity, starts or reuses FastAPI on port 8000 and Next.js on port 3000, then opens [ClarityAI](http://127.0.0.1:3000). Use `.\Launch-ClarityAI.ps1 -NoBrowser` to skip opening the browser. Keep the server windows open while you work. Press Ctrl+C in each server window to stop it.

**First run on another Windows machine:** Complete the environment and database setup above. The [startup helper](Start-ClarityAI.ps1) assumes the `Ubuntu` WSL distribution and `/home/vaidehi/.venvs/clarityai/bin/python`. Check that `$distro` and `$python` match your setup. The launcher runs Next.js on Windows, so install Node.js on Windows and run `npm ci` in `frontend` from PowerShell.

To run only the backend from PowerShell, use the following commands. The leading dot and space load `ragpython` into the current shell.

```powershell
. .\Start-ClarityAI.ps1
ragpython -m uvicorn app.main:app --reload
```

## API overview

| Purpose | FastAPI endpoints |
| --- | --- |
| Account | POST `/auth/register`, POST `/auth/login`, GET `/auth/me` |
| Library | POST `/documents/upload`, GET `/documents`, GET or DELETE `/documents/{id}` |
| PDF viewer | GET `/documents/{id}/content` |
| Revisions | POST or GET `/documents/{id}/version`, GET `/documents/{id}/versions` |
| Ranked passages | POST `/search` |
| Cited answers | POST `/chat`, POST `/chat/stream` |
| Saved threads | GET or POST `/conversations`, GET, PATCH or DELETE `/conversations/{id}` |

The browser uses the Next.js proxy under `/api`. For a stateless request, submit the following body to authenticated `POST /chat`. Include a conversation ID to save a turn. To constrain the answer to specific PDFs, supply their UUIDs in `document_ids` with `read_selected` set to true.

```json
{"query":"How has the leave policy evolved over the years?"}
```

## Verify changes

Run backend tests from the root with the virtual environment active and a development database configured. Run the frontend tests and production build from the frontend directory.

```bash
python -m pytest -q --tb=short -x
cd frontend
node --test tests/*.test.mjs
npm run build
```

The recorded development run passed **744 backend tests and 21 frontend tests**. See the [retrieval evaluation](docs/Evaluation.md) for what the separate question benchmark measures.

## Data handling and limits

Original PDFs stay on the application filesystem. Groq receives questions, selected excerpts and relevant conversational context, which may include personal data. Use documents approved for this processing. Saved answers may retain excerpts after a PDF is deleted. Review retention before using real customer data.

The viewer needs the original files. Back up the PDF directory and PostgreSQL together. Scanned pages without extractable text need OCR upstream. The current development setup uses local storage, in-process background work and process-local rate limits. Review those choices before a multi-instance deployment.

## Project image

![ClarityAI project image](image.png)
