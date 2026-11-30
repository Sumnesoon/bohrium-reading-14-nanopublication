# Demo run outputs (non-case paper)

Real run of `nanopublication-claims` v1.0.0 on arXiv:2411.05787v2
(*RefreshKV: Updating Small KV Cache During Long-form Generation*), a paper that is
**not** one of the platform's fixed cases. Included only as evidence that the command
chain produces the documented artifacts on real prose — not a platform case result and
not a prepared answer.

| File | Content |
|---|---|
| `case.example.json` | the self-authored demo case + output_contract used for this run |
| `claims_draft.example.jsonl` | the 7 assertions authored by the reading agent |
| `result.json` | exported result: contract fields + claims + evidence index + uncertainty |
| `claims.jsonl` | bound records with evidence offsets, provenance, confidence, flags |
| `evidence_table.md` | assertion → quote → page [start,end) table |
| `validation_report.json` | 0 errors / 1 warning (`no_evidence` for the deliberately bundled assertion) |
| `nanopublications.trig` / `.jsonld` | TriG and JSON-LD nanopublications |
| `doc_meta.json` | extraction backend (pypdf), title, identifier, `pdf_sha256`, page count |

Summary: 16 pages / 59,723 characters extracted, 7 assertions, 6 bound as `direct`
(numbers verbatim in the quote), 1 deliberately compound assertion rejected by the
atomicity checks and kept as `unsupported`; run status `partial` for that reason.

The extracted page text (`pages.jsonl`) is **not** redistributed here: the paper text is
not ours to republish. Re-run `extract` on the same PDF to reproduce the offsets.
