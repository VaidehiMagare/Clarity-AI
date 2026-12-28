# Five-minute ClarityAI walkthrough

[Back to the README](../README.md) · [Detailed checks](ClarityAI-demo.md)

## Before the meeting

Use approved demo PDFs. Confirm the API and frontend are running, all example files are processed, the leave policies are linked in order, and the current date falls within the intended policy period. Prepare separate accounts for the policy and résumé examples. Keep credentials and personal details off the shared screen.

## Opening

“ClarityAI lets someone ask a question across their PDFs and check the answer on the original page. I’ll show how it handles a policy that changed twice and what happens when the documents don’t contain an answer.”

| Time | Action | What to point out |
| --- | --- | --- |
| 0:00–0:45 | Open Files and preview the latest leave policy. | The original page remains available for verification. |
| 0:45–1:30 | With All documents, ask “What is the current annual leave entitlement?” | The demo policy grants 24 days. Open its citation. |
| 1:30–2:30 | Ask “Explain how the leave policy has evolved over the years.” | The answer should cite 20 days in 2024, 22 in 2025 and 24 in 2026. |
| 2:30–3:00 | Select only the 2025 PDF and ask “How many paid leaves are provided?” | Explain the 22-day answer and the warning that an older document was selected. |
| 3:00–4:00 | Switch to the résumé account. Select one résumé. Ask about work at TechMahindra, then “What technologies did she use there?” | Show how the prior exchange resolves “there” and how to inspect the citation. |
| 4:00–4:30 | Ask “What was her salary at TechMahindra?” | The sample résumé lacks salary information. The expected response declines to guess. |
| 4:30–5:00 | Refresh and reopen a saved chat. | Show restored messages and citations. Mention the evaluation scope. |

## Likely questions

**How does the application know which PDF is newer?** A user links versions and assigns effective dates. Upload order alone has no authority.

**What leaves the machine?** Embeddings are generated locally. The configured Groq service receives questions, retrieved text and relevant context. Use approved data.

**Can someone edit a policy in PostgreSQL?** The database stores derived search data and metadata. To change a policy, upload the revised PDF and link it. Direct changes to chunk text can leave the original file, citations and vectors inconsistent.

**How reliable is it?** In the recorded 12-question retrieval experiment, all six answerable queries passed the gate and two unsupported queries also passed. Correctness still requires checking the final answer against its sources.

**What if the provider is busy?** Respect the displayed retry interval. Open a saved exchange to demonstrate citation navigation while waiting. Identify it as a saved result.

## Close

“The current build passed 744 backend tests and 21 frontend tests. The next evaluation should cover more document types and independently check answer and citation quality.”
