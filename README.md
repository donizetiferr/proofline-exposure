# Proofline | Exposure

Exposure turns software inventory and published advisories into a daily upgrade plan. To see the complete service, follow [stage 4](stage-4/RUN.md). It includes an offline fleet dashboard and time-aware queries. Run one snapshot at a time.

| Snapshot | Reviewed commit | What changed | Public checks passed |
|---|---|---|---|
| [1](stage-1/RUN.md) | e24b323 | Inventory, exposure and maintenance plans | 8/8 |
| [2](stage-2/RUN.md) | 6aff93c | Ecosystems, migration and fleet dashboard | 20/20 |
| [3](stage-3/RUN.md) | fd086ae | Historical state and dependency bundles | 26/26 |
| [4](stage-4/RUN.md) | b87d720 | Advisory revisions, late observations and accepted risk | 32/32 |

Each row is a separate isolated run of the supplied checks. The counts are cumulative within a row. Hidden tests and final judging remain with the organizers.

## Inspect the work

Start with [the factory](FACTORY.md), then compare the mandates with the actual handoffs in the full BAND room export. The builder's six commits include two changes after review. The measured usage is in [usage.json](usage.json). Treat test data and exports as disposable. Never import production credentials.
