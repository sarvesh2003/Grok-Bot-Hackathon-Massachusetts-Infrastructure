# Fixtures

Contract-shaped JSON for building against before the real endpoints exist. Generated from the organizers' data by `tools/make_fixtures.py`; every file validates against `backend/app/contracts.py`.

```bash
GROKATHON_DATA=/path/to/Grokathon/data/schools python tools/make_fixtures.py
```

**Rules:** the UI shows a visible **MOCK** badge whenever it reads a fixture. A fixture never stands in for a failed live call.

| File | Endpoint | Real or illustrative |
|---|---|---|
| `building_profiles.json` | `/api/buildings` | Real: Quincy, TechBoston, Boston Latin Academy, Community Academy, O'Bryant |
| `public_concerns.json` | `/api/concerns` | Real: Quincy heat complaint, 5 meetings (from the minutes PDFs) |
| `evidence_techboston.json` | `/api/evidence` | Real: boiler rated 2, 171 failure tickets, BuildBPS 2015 "Moderate", staff report |
| `override_proposal_techboston.json` | `/api/conflicts` | Real evidence; wording of reason/uncertainty is a draft |
| `data_quality_BPS-123.json` | `/api/data_quality` | Real: Quincy missing, stale and join flags |
| `existing_commitments_fy27.json` | `/api/commitments` | Real: all 51 FY27 rows; program budgets flagged, never summed per building |
| `override_accepted_techboston.json` | `/api/overrides/{id}/review` | Same, after a demo staff review |
| `snapshots.json` | `/api/snapshots` | Shape only (raw and one corrected snapshot) |
| `investment_options_BPS-124_raw.json` | `/api/options` | Real: bottom-up repair option + organizers' renovate/add/replace ranges |
| `investment_options_BPS-124_corrected.json` | `/api/options` | Real: boiler on replacement line after the override |
| `scenario_comparison_techboston.json` | `/api/compare` | Real scope change: boiler excluded → included, +$3,904,000 line (+$3.51M to $5.27M); `benefit_delta` illustrative |
| `calculation_record_techboston_delta.json` | `/api/calculations/{id}` | Real |
| `portfolio_result_illustrative.json` | `/api/portfolio` | **Illustrative:** real option costs, but the selection is not solver output |
