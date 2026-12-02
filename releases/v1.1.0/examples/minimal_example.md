# Synthetic example

The following input and output illustrate the interface. The experiment is fictional.

Save `case.json` and `measurements.txt` in a local directory named `input`.

```json
{"case_id":"example-001","language":"en","materials":{"paper":"measurements.txt"},"output_contract":{"type":"object","properties":{"claims":{"type":"array","minItems":1},"status":{"enum":["success","partial","unable"]}},"required":["claims","status"]}}
```

```text
At 20 °C, Filter Q removed 12% of dye in water and reduced turbidity by 4 NTU.
```

With the current directory set to the Skill and the input directory in place, index the source.

```sh
python3 scripts/nanopub_tool.py prepare --case input/case.json --input-dir input --work work --output output
```

For a task about dye removal, save this single line as `work/claims_draft.jsonl`.

```json
{"claim_id":"c01","text":"At 20 °C, Filter Q removed 12% of dye in water.","subject":{"label":"Filter Q","type":"method"},"relation":{"id":"reduces","surface":"removed"},"object":{"label":"dye","type":"quantity","value":"12%"},"qualifiers":{"medium":"water","temperature":"20 °C"},"anchors":[{"page":1,"block_id":"line-1","quote":"At 20 °C, Filter Q removed 12% of dye in water","support":"direct","rationale":"The sentence gives the same device, temperature, medium and result."}]}
```

```sh
python3 scripts/nanopub_tool.py finalize --work work --output output
```

The example result below shows selected fields from `output/result.json`. The original file supplies line 1 and the exact character range. The experiment's bibliography is unavailable, so the full result also records a metadata gap.

```json
{
  "case_id": "example-001",
  "status": "success",
  "claims": [{
    "claim_id": "c01",
    "text": "At 20 °C, Filter Q removed 12% of dye in water.",
    "evidence": [{
      "quote": "At 20 °C, Filter Q removed 12% of dye in water",
      "location": "line 1 [0,46)",
      "support_type": "direct",
      "verification": "verified"
    }]
  }]
}
```
