"""Measure the best-score semantic gate on a known résumé. No Groq calls."""
import argparse
from getpass import getpass
from uuid import UUID

import httpx


def scores(rows, threshold):
    tp = sum(label and score >= threshold for label, score in rows)
    fp = sum(not label and score >= threshold for label, score in rows)
    fn = sum(label and score < threshold for label, score in rows)
    tn = len(rows) - tp - fp - fn
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    return tp, fp, fn, tn, precision, recall


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document_id", type=UUID, nargs="?")
    args = parser.parse_args()
    # Review labels before using this set with a different résumé.
    cases = [
        (True, "What are the candidate's technical skills?"),
        (True, "What is the candidate's GPA?"),
        (True, "Where has the candidate worked?"),
        (True, "Which projects used Python?"),
        (True, "Which technologies were used at TechMahindra?"),
        (True, "What awards did the candidate win?"),
        (False, "How do I bake chocolate cake?"),
        (False, "What is the capital of Australia?"),
        (False, "What is the candidate's favourite food?"),
        (False, "What was the salary at TechMahindra?"),
        (False, "What is the candidate's passport number?"),
        (False, "How many annual leave days does the candidate receive?"),
    ]
    rows = []
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60, trust_env=False) as client:
        auth = client.post("/auth/login", json={"email": input("Email: ").strip(),
                                                "password": getpass("Password: ")})
        auth.raise_for_status()
        client.headers["Authorization"] = "Bearer " + auth.json()["access_token"]
        library = client.get("/documents")
        library.raise_for_status()
        docs = library.json()
        selected = next((row for row in docs if UUID(row["id"]) == args.document_id), None)
        if selected is None or selected["status"] != "PROCESSED":
            print("PDFs visible to this login:")
            for row in docs:
                print(row["id"], row["status"], ascii(row["original_filename"]))
            if args.document_id is None:
                return
            raise SystemExit("Choose a processed PDF from this account or sign in as its owner.")
        for index, (label, question) in enumerate(cases, 1):
            response = client.post("/search", json={"query": question, "limit": 5,
                                    "document_ids": [str(args.document_id)]})
            response.raise_for_status()
            hits = response.json()["results"]
            if not hits:
                raise SystemExit(f"Search {index} returned no chunks for the visible PDF. Check its chunk count.")
            if any(UUID(h["document_id"]) != args.document_id for h in hits):
                raise SystemExit("Search returned a different document. Evaluation stopped.")
            best = max(h["similarity"] for h in hits)
            rows.append((label, best))
            print(index, "answerable" if label else "unsupported", round(best, 4))
    print("Threshold   TP   FP   FN   TN  Precision  Recall")
    for cutoff in (.40, .45, .49, .55, .60):
        tp, fp, fn, tn, precision, recall = scores(rows, cutoff)
        print(f"{cutoff:9.2f} {tp:4} {fp:4} {fn:4} {tn:4} {precision:10.2f} {recall:7.2f}")


if __name__ == "__main__":
    main()
