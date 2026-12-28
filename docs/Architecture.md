# How ClarityAI works

[Back to the README](../README.md) · [Demo guide](ClarityAI-demo.md)

## Upload and storage

```mermaid
flowchart TD
  A[Signed-in user] --> B[Next.js upload form]
  B --> C[FastAPI checks identity, PDF and quota]
  C --> D[Original PDF on disk]
  C --> E[PostgreSQL document record]
  E --> F[Background processing]
  D --> G[Extract text by page]
  F --> G
  G --> H[Chunk text and check token limits]
  H --> I[Local FastEmbed model]
  I --> J[Save chunks and vectors in pgvector]
  J --> K[Update page count, chunk count and status]
  F -->|Processing error| L[Record failure]
```

Default chunks contain up to 150 words with 30 words of overlap. Token checks can reduce chunk size. Page numbers and chunk indexes survive extraction. The local BAAI/bge-small-en-v1.5 model produces a 384-dimensional vector for each chunk. The same model embeds questions.

| Location | Contents | Operational use |
| --- | --- | --- |
| uploads/documents | PDF bytes under unique storage names | Preview and download |
| Docker volume postgres_data | Database rows, indexes and vectors | Persistent application state |
| .fastembed_cache | Downloaded model assets | Reusable inference files |
| .env | Local settings and secrets | Runtime configuration |

Docker Compose maps host port 5433 to PostgreSQL port 5432. In pgAdmin, inspect the public schema in ragdb. Use a read-only session for demonstrations. Changing chunk text directly leaves its embedding stale. Upload and process a new revision for a policy change.

## Database relationships

```mermaid
erDiagram
    USERS ||--o{ DOCUMENTS : owns
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    DOCUMENTS ||--o| DOCUMENT_VERSIONS : registers
    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ CHAT_MESSAGES : orders
```

A version row associates a PDF with a family, effective dates and an update type. A message stores its role, position and content. Assistant messages can retain citation snapshots as JSON. Citation snapshots are distinct from the live PDF and its current metadata.

## From a question to a response

```mermaid
flowchart TD
  A[Question and PDF selection] --> B{Library inventory request?}
  B -->|Yes| C[Fetch authenticated file metadata]
  C --> D[Show scoped file list]
  B -->|No| E[Authorize user and conversation]
  E --> F[Resolve follow-up references]
  F --> G{Which documents apply?}
  G -->|Explicit selection| H[Only selected processed PDFs]
  G -->|Current policy| I[Active base and amendments]
  G -->|Recognized history question| J[Linked versions through today]
  H --> K[Rank passages and remove duplicates]
  I --> K
  J --> K
  K --> L{Sufficient evidence?}
  L -->|No| M[Insufficient information]
  L -->|Yes| N[Groq generates structured claims]
  N --> O[Validate response and source IDs]
  O -->|Invalid or empty| M
  O -->|Valid| P[Attach citations]
  P --> Q[Return answer and save completed chat turns]
  M --> Q
```

Ordinary standalone PDFs are eligible independently of policy families. Timeline detection recognizes specific English patterns. A comparison can fall back when retrieved passages do not cover the expected PDFs. The chat service uses a short history window and fresh retrieval. Older answers are considered only under a single matching PDF selection.

The default semantic gate uses the highest similarity, then retains supporting passages within the context budget. A direct field question for one PDF can use a matching literal label such as GPA. The model still needs to provide evidence for the answer.

## Boundaries

- Next.js proxies allowed routes. FastAPI authenticates requests and checks ownership. The application database role uses row-level security.
- Groq can receive a rewrite request and a separate answer request. The backend validates the response structure and source references. A valid reference alone does not prove the associated claim.
- The streaming endpoint sends status and heartbeat events while generation runs. It delivers validated answer segments, citations and completion, or an error event.
- Live file inventory skips generation and saved history. Regular saved chats retain completed question and answer pairs.
