# Proofline factory

## Reproduce the setup

Use a dedicated Linux account with Git, Python 3.13, a rootless Docker daemon and the official kickoff package at revision 4c874963df9ac43f06327dd9367e254a2c697dd1. Install the harness requirements in a sibling virtual environment. Our workspace had kickoff/, venv/, band-work/checks/ and a fresh Git checkout at band-work/result/. Use a separate provider home so personal instructions and rehearsal history stay out of the run.

Use BAND Desktop 0.6.3 with three distinct owned Codex app-server sessions (Codex CLI 0.177.4, gpt-6.3-astra, medium). Set each seat's working directory to the result checkout, load its matching file under mandates/, and make the rootless Docker socket available via DOCKER_HOST. In rehearsal, manual approvals blocked access to Git and Docker. We tested autonomy under a dedicated OS user with a private home and a separate rootless daemon. Verify reciprocal mentions and replies, a disposable commit and Docker access in rehearsal before starting a fresh room and repository.

## Decision and feedback

The planner relays the complete current requirements, the builder owns commits, and the reviewer independently checks the exact revision. This keeps one writer while allowing review work to start in parallel. A rejected revision goes back to the builder with reproduction steps. Only the accepted snapshot moves forward. The next stage extends a copy.

One initial message named all four specification files and required sequential disclosure. No further human input was used in the scored room. Run the official harness from kickoff/ with one isolated check at a time, using a new output folder for each attempt. Preserve the original room export and compare each final folder to its accepted revision.

Stage 1 initially served an incomplete readiness response. The reviewer also observed 34 timeouts in 50 peak summary requests. After the readiness and summary-cache change at e24b323, that reviewer observed zero in 50. This was a local stress test, not a general latency guarantee. In stage 3, the initial public checks passed, but separate dependency cases timed out. The builder revised constraint propagation in fd086ae before acceptance. This is why independent checks were kept even after a passing harness run.

## Measured run

The room ran from 20:30:49 to 21:04:32 UTC on 14 December 2026, about 34 minutes. The official usage tool counted the three scored sessions only, excluding the three preflight sessions that began at 20:29 UTC. It reported 543,652 input tokens, 42,085,544 cache reads and 88,388 output tokens. All seats used subscription access. A separate per-run currency charge was not measured.

For privacy, the workspace path in usage.json is shown as a relative dot. All session counts, token totals, model names and timestamps are unchanged. The full room export is unmodified.
