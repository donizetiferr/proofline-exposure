"""One ordered stream of commands. Commit each command before responding."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import threading
from urllib.parse import parse_qsl, unquote

from domain import Fleet, check, error, fields

DASHBOARD = Path(__file__).with_name("dashboard.html").read_bytes()


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False)


def restore(records):
    check(type(records) is list)
    if not records:
        return Fleet()
    check(type(records[0]) is dict)
    fleet = Fleet(records[0])
    for event in records[1:]:
        check(type(event) is list and (len(event) == 4 or (len(event) == 5 and event[4] in (2, 3, 4))))
        path, token, key, body = event[:4]
        _, fresh = fleet.request("POST", path, token, key, body, {}, generation=1 if len(event) == 4 else event[4])
        check(fresh)
    return fleet


class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.db = sqlite3.connect("fleet.db", check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS events (record TEXT NOT NULL)")
        self.records = [r for r, in self.db.execute("SELECT record FROM events ORDER BY rowid")]
        self.fleet = restore([json.loads(r) for r in self.records])

    def persist(self, records, replace=False):
        try:
            with self.db:
                if replace:
                    self.db.execute("DELETE FROM events")
                self.db.executemany("INSERT INTO events VALUES (?)", ((r,) for r in records))
        except sqlite3.Error:
            # Never serve memory ahead of the durable log after a failed commit.
            os._exit(1)

    def serve(self, method, path, token, key, body, query):
        if method == "GET" and path == "/health":
            return 200, {"status": "ok"}
        if method == "GET" and path == "/_test/export":
            data = "[" + ",".join(self.records) + "]"
            return 200, {"events": data, "sha256": hashlib.sha256(data.encode()).hexdigest()}
        if method == "POST" and path in ("/_test/reset", "/_test/import"):
            if path == "/_test/reset":
                records = [body]
            else:
                fields(body, "events sha256")
                data = body["events"]
                check(type(data) is str and hashlib.sha256(data.encode()).hexdigest() == body["sha256"])
                records = json.loads(data)
            candidate = restore(records)
            serialized = [encode(r) for r in records]
            self.persist(serialized, replace=True)
            self.records, self.fleet = serialized, candidate
            return 204, None
        result, fresh = self.fleet.request(method, path, token, key, body, query)
        if fresh:
            record = encode([path, token, key, body, 4])
            self.persist([record])
            self.records.append(record)
        return result


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        path, _, params = self.path.partition("?")
        if self.command == "GET" and path == "/dashboard":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(DASHBOARD)))
            self.end_headers()
            self.wfile.write(DASHBOARD)
            return
        auth = self.headers.get("Authorization", "")
        token = auth[7:] if auth[:7].lower() == "bearer " else None
        body = None
        if self.command == "POST":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                check(size >= 0)
                body = json.loads(self.rfile.read(size).decode("utf8"))
            except (ValueError, RecursionError):
                self.close_connection = True
        try:
            with self.server.store.lock:
                status, result = self.server.store.serve(
                    self.command, unquote(path), token, self.headers.get("Idempotency-Key"),
                    body, dict(parse_qsl(params, keep_blank_values=True)))
        except (ValueError, TypeError, RecursionError, KeyError):
            status, result = error(422, "validation_failed")
        payload = b"" if status == 204 else encode(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    do_POST = do_GET


class Server(ThreadingHTTPServer):
    request_queue_size = 128


if __name__ == "__main__":
    store = Store()
    with Server(("0.0.0.0", int(os.getenv("PORT", "8080"))), Handler) as server:
        server.store = store
        server.serve_forever()
