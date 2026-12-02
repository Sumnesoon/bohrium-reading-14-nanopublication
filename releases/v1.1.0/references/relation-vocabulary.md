# Relation vocabulary and mapping rules

`assets/relations.json` is the allowed set: 30 relations, each with
`id`, `uri`, `label_en`, `label_zh`, `direction`, `inverse` and a `notes` field
explaining when it is correct. The binder flags any other id as
`relation_outside_vocabulary`; that is a review signal, not a crash.

## Why a closed list

An open relation field lets two assertions say the same thing with
"activity" instead of "improves" and "accuracy" instead of "F1", which defeats
downstream comparison. A closed list makes relations queryable and makes wrong
relation *directions* visible: `improves` versus `is_outperformed_by` is a claim
about who won, and swapping it is a factual error, not a wording choice.

## Choosing a relation in five questions

1. **Is the paper comparing two named things?** -> `outperforms` /
   `is_outperformed_by` / `equivalent_to`. Put the loser in `object.label`, the
   metric in `qualifiers.metric`.
2. **Is it a movement of one quantity?** -> `increases` / `decreases`
   (higher-is-better quantities) or `improves` / `reduces` (evaluative framing).
   Put the number in `object.value`.
3. **Is it an absolute reported number?** -> `achieves` (a level: 52% of
   full-attention F1) or `reports` (the paper simply tabulates it and tests no
   relation).
4. **Is it about the method's structure or needs?** -> `uses`, `requires`,
   `enables`, `replaces`, `extends`, `proposes`, `is_bounded_by`.
5. **Is it about scope, cause or status?** -> `evaluates_on`,
   `generalizes_to`, `assumes`, `causes`, `correlates_with`, `mitigates`,
   `eliminates`, `limits`, `contradicts`, `defined_as`, `measures`.

## Direction is load-bearing

- `subject` is what the paper is *evaluating*; `object` is what it is compared
  against or produces. "SnapKV is outperformed by RefreshKV" and "RefreshKV
  outperforms SnapKV" are the same fact but different records; pick the one the
  paper's own sentence asserts and keep the polarity consistent.
- `reduces` with `object.value = "2.9x"` means a 2.9x reduction. If the paper
  says "2.9x faster", prefer `reduces` + `object.label = "decoding latency"` +
  `object.value = "2.9x"` and note the conversion in `qualifiers.notes`.
- Negative results are not failures of the skill: use `is_outperformed_by`,
  `fails_on`, `decreases` and keep the paper's own framing in `surface`.

## Mapping from common paper wording

| Paper says | relation id | object should be |
|---|---|---|
| "improves / boosts / outperforms" | `improves` or `outperforms` | the baseline for comparative; the metric for absolute |
| "reduces / lowers / cuts ... by N" | `reduces` | the quantity, `value` = N |
| "achieves / reaches / obtains N" | `achieves` | the metric, `value` = N |
| "requires / needs" | `requires` | resource or precondition |
| "enables / allows" | `enables` | the capability |
| "because / due to / comes from" | `causes` only if tested; else `correlates_with` | the effect |
| "we propose / introduce" | `proposes` | the contribution (one per assertion) |
| "evaluated on / tested on" | `evaluates_on` | dataset/benchmark |
| "assumes / relies on the assumption" | `assumes` | the condition |
| "does not reduce / no gain in" | `reduces` with `polarity: negative`, or `limits` | the quantity |
| a bare table row | `reports` | the metric, `value` = N |

## Escalation rules

- Wording like "may", "suggests", "appears to" -> keep `assertion_strength:
  hedged`; do not upgrade to `causes`.
- A single experiment on one model -> `evaluates_on`, not `generalizes_to`.
- "No gain in memory but faster decoding" is **two** assertions
  (`limits` on memory, `reduces`/`enables` on latency), not one `improves`.
- If two candidate relations both fit, prefer the one whose `notes` example is
  closest to the sentence; record the alternative in `qualifiers.notes`.

## Extending the vocabulary

Add an entry only when several papers need it. Keep `id` in `snake_case`, add
the inverse entry so backwards queries work, and bump `version`. Existing ids
must never be renamed - `nanopublications.trig` uses them as URIs.
