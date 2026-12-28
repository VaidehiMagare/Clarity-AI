# Semantic retrieval evaluation

[Back to the README](../README.md)

**Decision: retain 0.49 as the default for now.** It admitted all six answerable questions and two unsupported ones. At 0.55, the gate missed two answerable questions. This small development sample is insufficient to select a universal cutoff.

## Method

One processed résumé was selected by ID. The evaluator sent 12 labeled questions to authenticated POST /search with a limit of five and compared the best cosine similarity with each threshold. Scores at or above the cutoff count as accepted. No Groq call was required.

| Threshold | TP | FP | FN | TN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.40 | 6 | 5 | 0 | 1 | 54.55% | 100.00% | 70.59% |
| 0.45 | 6 | 4 | 0 | 2 | 60.00% | 100.00% | 75.00% |
| 0.49 | 6 | 2 | 0 | 4 | 75.00% | 100.00% | 85.71% |
| 0.55 | 4 | 1 | 2 | 5 | 80.00% | 66.67% | 72.73% |
| 0.60 | 2 | 0 | 4 | 6 | 100.00% | 33.33% | 50.00% |

Precision is TP / (TP + FP). Recall is TP / (TP + FN). F1 is 2 × TP / (2 × TP + FP + FN). At 0.49, the calculation gives 6/8 precision, 6/6 recall and 12/14 F1.

## Observations

| Question topic | Ground truth | Best similarity |
| --- | --- | ---: |
| Technical skills | Answerable | 0.5574 |
| GPA | Answerable | 0.5425 |
| Employers | Answerable | 0.4995 |
| Python projects | Answerable | 0.6489 |
| Technologies at TechMahindra | Answerable | 0.6131 |
| Awards | Answerable | 0.5541 |
| Chocolate cake | Unsupported | 0.3892 |
| Capital of Australia | Unsupported | 0.4082 |
| Favourite food | Unsupported | 0.4774 |
| Salary at TechMahindra | Unsupported | 0.5835 |
| Passport number | Unsupported | 0.4932 |
| Annual leave | Unsupported | 0.4764 |

Salary and passport number cleared 0.49 despite missing evidence. A separate live chat check declined the salary question. This illustrates why a high similarity score cannot establish that a passage contains the requested fact.

This experiment measures question-level acceptance by the semantic gate. It does not measure passage relevance, answer accuracy, citation correctness or the single-PDF label lookup. A post hoc cutoff of 0.495 would improve this sample but needs independent validation. Future evaluation should include held-out PDFs, ambiguous questions, conflicting policy versions and human review of cited claims.

## Reproduce

Run these commands from the root with the API running. The first lists documents available to the signed-in account. Substitute the chosen processed résumé UUID in the second. Check that the labels in the script fit that document before interpreting the scores.

```powershell
ragpython scripts/evaluate_retrieval.py
ragpython scripts/evaluate_retrieval.py YOUR_RESUME_UUID
```

The script prints precision and recall. The table adds F1 computed from the counts. The exact questions are in [the evaluation script](../scripts/evaluate_retrieval.py).
