# SchoolImpact+ frontend

```bash
npm install
npm run dev            # live: proxies /api to BACKEND_URL (default http://localhost:8000)
# mock mode (fixtures from ../fixtures, MOCK badge shown):
#   open http://localhost:5173/?mock   or   VITE_MOCK=1 npm run dev
npm run build
```

- `src/types.ts` mirrors `backend/app/contracts.py`.
- `src/api.ts`: one client, two modes. Live failures show as errors; fixtures never stand in for a failed live call.
- Screens: `src/screens/EvidenceScreen.tsx` (P4-A), `ScenarioLab.tsx` and `DecisionReview.tsx` (P4-B).
- Shared UI: `src/components/ui.tsx` (LabelBadge, MockBadge, ErrorBox, ConditionChip, usd).
