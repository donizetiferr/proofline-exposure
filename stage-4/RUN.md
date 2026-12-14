# Exposure · Stage 4

From this directory, build and start with Docker.

```sh
docker build -t exposure-stage-4 . && docker run -d --name exposure-stage-4 -e PORT=8080 -p 8080:8080 exposure-stage-4
```

Check readiness with `curl -i http://localhost:8080/health`. The process uses only the Python standard library. SQLite stores its command log under /app in the container. Restart the same container to retain state. Export before removing it. Treat the export as sensitive because it includes token history. Its checksum detects corruption, and replay validates commands before replacement.

The planner compares released upgrades by the estimated net exposure weight saved through the next maintenance window. It accounts for overdue days, exploit flags, likelihood and exposures introduced by the target version. A plan never changes a scan.

Open [Fleet overview](http://localhost:8080/dashboard) and enter the ops token from your reset. The page uses only this service. Refresh keeps the selected ecosystem. The first 50 matching open exposures are shown.

A stage 1 export can be posted to `/_test/import`. Its existing responses retain the original shape on retry. New records include the ecosystem. Plans combine identical non-plain upgrade targets into one slot and skip yanked targets and frozen deployments.

Stage 2 exports also import with their original retries. Historical deployment, summary and exposure reads use `?as_of=DAY` from the migration day onward, or from day zero after reset. The service records state at day boundaries. For dependency plans it follows broken requirements in both directions and tries alternate released versions when an assignment fails.

Stage 3 imports retain the earlier history. A late scan can correct up to 14 days of history, bounded by the import day. For exposures and summaries, `?as_of=5&known=9` shows day 5 using reports available by day 9. Omit `known` for the latest corrected view. After stage 3 migration, `known` must be at least the import day. Accepted exposures remain visible with zero weight through the displayed end day.
