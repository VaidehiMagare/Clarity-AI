# ClarityAI | Demo and acceptance guide

## How a question gets answered

```mermaid
flowchart TD
  A[Signed-in user] --> B[Next.js workspace]
  B --> C{File list request?}
  C -->|Yes| D[Authenticated document metadata]
  D --> E[Live file list]
  C -->|No| F[FastAPI chat with selected IDs]
  F --> G[Resolve references and version eligibility]
  G --> H[Local embeddings and scoped pgvector search]
  H --> I{Relevant evidence?}
  I -->|No| J[Insufficient evidence]
  I -->|Yes| K[Groq structured answer]
  K --> L[Validate claims and citation references]
  L --> M[Save completed turn and deliver via SSE]
  J --> M
  M --> N[Answer with PDF page links when available]
```

SSE delivers pieces of the validated answer. The application waits for a complete provider response before it emits answer text. Citation validation checks structure and reference bounds. Verify factual support during review.

## Storage and data flow

| Data | Location | Use |
| --- | --- | --- |
| Uploaded PDF | uploads/documents under the project root | Original bytes, preview and download |
| Users and document ownership | PostgreSQL users and documents | Authentication and file access |
| Extracted content | PostgreSQL document_chunks | Page, index, text and 384-dimensional pgvector embedding |
| Policy relationships | PostgreSQL document_versions | Explicit originals, replacements and amendments |
| Saved chats | PostgreSQL conversations and chat_messages | Ordered questions, answers and citation snapshots |
| Local embedding model | .fastembed_cache | Reusable inference assets |

An upload schedules PDF extraction, page-aware chunking and local embedding. Back up both PostgreSQL and the original PDFs. Editing chunk text directly leaves the vector stale. Use the ingestion workflow when replacing PDF content. Only explicitly linked uploads participate in version families.

The browser uses the authenticated Next.js proxy. FastAPI restricts access by user and database row-level security. Groq receives questions and relevant excerpts, which may contain personal data. Follow-up rewriting can also send the last exchange and up to three older answers cited exclusively to the single selected PDF. Use demo data approved for external inference.

## Local startup

From PowerShell in the repository root, run `. .\Start-ClarityAI.ps1`. Check `docker compose ps` and `ragpython -m alembic current`. Start one backend with `ragpython -m uvicorn app.main:app --reload` and one frontend from the frontend directory with `npm run dev`. Reuse running servers. Open http://127.0.0.1:3000 and sign in.

## Acceptance walkthrough

1. Select a single résumé with known answers. Ask for technical skills, previous employers and responsibilities at one named company. Inspect the cited page and the actual excerpts.
2. Ask “What is her GPA?” and then “What technologies did she use there?” Check the exact scale and the employer reference. An ambiguous reference may need clarification.
3. Ask about a favourite food absent from the PDF. Expect no invented answer. Ask an unrelated cooking question and check the same behaviour.
4. Ask “List my files” with one PDF, two PDFs, then all documents. Check counts and names against Files. This live browser lookup uses /documents, skips Groq and is excluded from saved history. It requires a usable chat selection.
5. Open a saved answer after refresh. Click different citation numbers on the same page. Check that excerpts remain individually accessible and each uploaded document has its own page link.
6. With the demo policy family, verify 24 days under All documents while the 2026 replacement applies. Explicitly select the 2025 PDF and verify 22 days and the historical warning. Select both years and request a comparison.
7. Switch accounts. The second account should have its own files, chats and previews. Check logout and session expiry.
8. If Groq returns a numeric Retry-After, check the retry message. The shared provider waits out the indicated period in that process. Retry manually after it expires. No automatic resubmission occurs.

## Evaluation

Run `ragpython scripts/evaluate_retrieval.py YOUR_RESUME_UUID` from the root using the résumé account. Check the expected labels in the script first. It calls local login and runs 12 authenticated searches against that single file. It prints best scores and aggregate counts only.

TP means an answerable question cleared the cutoff. FP means an unsupported question cleared it. FN means a missed answerable question. TN means a rejected unsupported question. This measures the semantic gate only. It cannot score chat correctness, literal-field routing or citations. Evaluate those separately using the walkthrough. Use additional documents and held-out questions before changing the 0.49 default.

The single-PDF chat path prioritizes exact GPA, CGPA, ISBN, SKU, GSTIN, IFSC and DOI labels. A direct field lookup with a matching label may bypass the semantic cutoff. A label alone cannot establish the correct value. Check the returned citation. Public /search remains semantic.
