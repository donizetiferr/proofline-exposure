# Exposure · Stage 1

From this directory, build and start with Docker.

```sh
docker build -t exposure-stage-1 . && docker run -d --name exposure-stage-1 -e PORT=8080 -p 8080:8080 exposure-stage-1
```

Check readiness with `curl -i http://localhost:8080/health`. The process uses only the Python standard library. SQLite stores its command log under /app in the container. Restart the same container to retain state. Export before removing it. Treat the export as sensitive because it includes token history. Its checksum detects corruption, and replay validates commands before replacement.

The planner compares released upgrades by the estimated net exposure weight saved through the next maintenance window. It accounts for overdue days, exploit flags, likelihood and exposures introduced by the target version. A plan never changes a scan.
