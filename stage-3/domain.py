"""Validation and deterministic state transitions for Exposure."""
from collections import defaultdict
from copy import copy
from bisect import bisect_right
from planning import constrained_plan
from versions import ECOSYSTEMS, version
import re


class Invalid(ValueError):
    pass


def check(condition):
    if not condition:
        raise Invalid()


def fields(obj, required, optional=""):
    check(type(obj) is dict and set(required.split()) <= obj.keys()
          <= set((required + " " + optional).split()))


def number(n, low=0, high=None):
    check(type(n) is int and low <= n and (high is None or n <= high))


def string(s):
    check(type(s) is str and s)
    s.encode("utf8")
    return s


def identifier(s):
    check(re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", string(s)))


def package(s):
    check(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", string(s)))


def identity(item):
    eco = item.get("ecosystem", "plain")
    check(eco in ECOSYSTEMS)
    package(item["package"])
    return eco, item["package"]


def with_ecosystem(item):
    return {"ecosystem": "plain", **item}


def original_record(obj):
    """Preserve the exact response shape of a pre-migration retry."""
    if isinstance(obj, dict):
        return {k: original_record(v) for k, v in obj.items() if k != "ecosystem"}
    if isinstance(obj, list):
        return [original_record(v) for v in obj]
    return obj


def settings(b):
    if "windows" in b:
        w = b["windows"]
        check(type(w) is list and w)
        for day in w:
            number(day, 0, 6)
        check(len(set(w)) == len(w))
    if "criticality" in b:
        number(b["criticality"], 1, 5)


def bounds(eco, r):
    fields(r, "introduced fixed")
    lo = version(eco, r["introduced"]) if r["introduced"] is not None else ()
    hi = version(eco, r["fixed"]) if r["fixed"] is not None else (10**9,)
    check(lo < hi)
    return lo, hi


def requirements(b):
    eco, own = identity(b)
    items = b.get("requires", [])
    check(type(items) is list and len(items) <= 10)
    result = {}
    for item in items:
        fields(item, "package range")
        name = item["package"]
        package(name)
        check(name != own and (eco, name) not in result)
        result[eco, name] = bounds(eco, item["range"])
    return result


def validate(op, b):
    check(type(b) is dict and "day" in b)
    number(b["day"])
    if op == "tokens":
        fields(b, "day token", "role team_id")
        check(len(b) == 3)
        string(b["token"])
        if "role" in b:
            check(b["role"] in ("feed", "scanner"))
        else:
            identifier(b["team_id"])
    elif op == "freezes":
        fields(b, "day deployment_id from until")
        identifier(b["deployment_id"])
        number(b["from"], b["day"])
        number(b["until"], b["from"])
    elif op in ("releases", "yanks"):
        fields(b, "day package version", "ecosystem requires" if op == "releases" else "ecosystem")
        if op == "releases":
            requirements(b)
        version(identity(b)[0], b["version"])
    elif op == "advisories":
        fields(b, "day advisory_id package ranges severity likelihood", "ecosystem")
        identifier(b["advisory_id"])
        eco, _ = identity(b)
        number(b["severity"], 0, 100)
        number(b["likelihood"], 0, 1000)
        check(type(b["ranges"]) is list and 1 <= len(b["ranges"]) <= 10)
        for r in b["ranges"]:
            bounds(eco, r)
    elif op == "scans":
        fields(b, "day packages")
        check(type(b["packages"]) is list)
        seen = set()
        for item in b["packages"]:
            fields(item, "package version", "ecosystem")
            name = identity(item)
            version(name[0], item["version"])
            check(name not in seen)
            seen.add(name)
    elif op == "changes":
        fields(b, "day", "criticality windows")
        check(len(b) > 1)
        settings(b)
    elif op == "plans":
        fields(b, "day slots")
        number(b["slots"], 0, 1000)
    else:
        fields(b, "day")


def error(status, code):
    return status, {"error": {"code": code, "message": code.replace("_", " ")}}


def deadline(severity):
    return 7 if severity >= 90 else 30 if severity >= 70 else 90 if severity >= 40 else 180


class Fleet:
    def __init__(self, reset=None):
        self.day = 0
        self.cutoff = 0
        self.history = {}
        self.dependencies = {}
        self.origins = {}
        self._summary = None
        self.tokens = {}
        self.used = set()
        self.devices = {}
        self.running = {}
        self.releases = defaultdict(dict)
        self.yanked = defaultdict(set)
        self.freezes = defaultdict(list)
        self.advisories = {}
        self.by_package = defaultdict(dict)
        self.affected = {}
        self.open = defaultdict(dict)
        self.plans = {}
        self.keys = {}
        if reset is None:
            return
        fields(reset, "teams deployments feed_token scanner_token ops_token")
        for role in ("feed", "scanner", "ops"):
            self.assign(role, reset[role + "_token"])
        check(type(reset["teams"]) is list and type(reset["deployments"]) is list)
        for t in reset["teams"]:
            fields(t, "team_id token")
            identifier(t["team_id"])
            self.assign(("team", t["team_id"]), t["token"])
        for d in reset["deployments"]:
            fields(d, "deployment_id team_id criticality windows")
            did = d["deployment_id"]
            identifier(did)
            identifier(d["team_id"])
            settings(d)
            check(did not in self.devices and ("team", d["team_id"]) in self.tokens)
            self.devices[did] = dict(d, last_scan_day=None, packages=[])
            self.running[did] = {}

    def assign(self, caller, token):
        check(caller not in self.tokens and string(token) not in self.used)
        self.tokens[caller] = token
        self.used.add(token)

    def matches(self, name, ver):
        cache = self.affected.setdefault(name, {})
        if ver not in cache:
            v = version(name[0], ver)
            cache[ver] = frozenset(aid for aid, ranges in self.by_package.get(name, {}).items()
                                   if any(lo <= v < hi for lo, hi in ranges))
        return cache[ver]

    def reconcile(self, did, day):
        current = self.open[did]
        valid = {}
        for name, ver in self.running[did].items():
            for aid in self.matches(name, ver):
                valid[aid] = current.get(aid) or (day, day + deadline(self.advisories[aid]["severity"]))
        self.open[did] = valid

    def roots(self, did):
        running = self.running[did]
        edges = {p: self.dependencies.get((p, version(p[0], v)), {}).keys() & running.keys()
                 for p, v in running.items()}
        roots = set(running).difference(*edges.values())
        via = {p: [] for p in running}
        for root in sorted(roots):
            seen, stack = set(), [root]
            while stack:
                node = stack.pop()
                if node not in seen:
                    seen.add(node)
                    via[node].append(root[1])
                    stack.extend(edges[node])
        return via

    def snapshot(self):
        # Deployment and scan records are replaced, never edited in place.
        # Save the maps only at a day boundary. Days without writes use the
        # nearest prior snapshot and evaluate deadlines at the requested day.
        return (self.devices.copy(), self.running.copy(), self.open.copy(),
                self.origins.copy(), self.advisories.copy())

    def at(self, query):
        if "as_of" not in query:
            return self
        raw = query["as_of"]
        check(re.fullmatch("[0-9]+", raw))
        day = int(raw)
        check(self.cutoff <= day <= self.day)
        if day == self.day:
            return self
        days = list(self.history)
        source = days[bisect_right(days, day) - 1]
        view = copy(self)
        view.day = day
        view._summary = None
        (view.devices, view.running, view.open, view.origins,
         view.advisories) = self.history[source]
        return view

    def visible(self, did, team):
        return did in self.devices and (team is None or self.devices[did]["team_id"] == team)

    def exposures(self, team, query):
        eco = query.get("ecosystem")
        check(eco is None or eco in ECOSYSTEMS)
        selected = query.get("deployment_id")
        if selected is not None and not self.visible(selected, team):
            return error(404, "not_found")
        limit = query.get("limit", "100")
        check(re.fullmatch("[0-9]+", limit) and 1 <= int(limit) <= 500)
        after = ("", "")
        if "after" in query:
            after = tuple(query["after"].split("/"))
            check(len(after) == 2)
            for part in after:
                identifier(part)
        view = self.at(query)
        if view is not self:
            return view.exposures(team, {k: v for k, v in query.items() if k != "as_of"})
        rows = []
        for did in ([selected] if selected else sorted(self.devices)):
            if not self.visible(did, team) or did < after[0]:
                continue
            for aid in sorted(self.open.get(did, {})):
                if (did, aid) <= after:
                    continue
                if eco and self.advisories[aid]["ecosystem"] != eco:
                    continue
                if len(rows) == int(limit):
                    return 200, dict(exposures=rows, has_more=True)
                opened, due = self.open[did][aid]
                a = self.advisories[aid]
                name = identity(a)
                rows.append(dict(deployment_id=did, advisory_id=aid, ecosystem=name[0], package=name[1],
                                 version=self.running[did][name], opened_day=opened, fix_by=due,
                                 via=self.origins[did][name],
                                 exploited=a["exploited_day"] is not None, overdue=self.day > due))
        return 200, dict(exposures=rows, has_more=False)

    def summary(self):
        if self._summary is not None:
            return self._summary
        count = overdue = exploited = risk = 0
        for did, active in self.open.items():
            subtotal = 0
            count += len(active)
            for aid, (_, due) in active.items():
                a = self.advisories[aid]
                flagged = a["exploited_day"] is not None
                late = self.day > due
                overdue += late
                exploited += flagged
                subtotal += a["severity"] * (10 if flagged else 1) * (5 if late else 1)
            risk += subtotal * self.devices[did]["criticality"]
        self._summary = dict(day=self.day, open_exposures=count, overdue=overdue,
                             exploited_open=exploited, risk=risk)
        return self._summary

    def targets(self, name):
        # Sweep range endpoints once. Inside a segment every release has
        # identical exposure effects, so only its newest version matters.
        from bisect import bisect_left
        ordered = sorted(self.releases[name].keys() - self.yanked[name])
        releases = [self.releases[name][v] for v in ordered]
        events = defaultdict(list)
        events[0] = []
        events[len(ordered)] = []
        bits = {}
        weights = {}
        for index, (aid, ranges) in enumerate(self.by_package[name].items()):
            bits[aid] = 1 << index
            a = self.advisories[aid]
            factor = 10000 if a["exploited_day"] is not None else 1000 + 9 * a["likelihood"]
            weights[aid] = a["severity"] * factor
            for lo, hi in ranges:
                events[bisect_left(ordered, lo)].append((aid, 1))
                events[bisect_left(ordered, hi)].append((aid, -1))
        active = defaultdict(int)
        risk = mask = previous = 0
        targets = []
        for pos in sorted(events):
            if pos > previous:
                targets.append((risk, -pos, mask, releases[pos - 1]))
            for aid, delta in events[pos]:
                active[aid] += delta
                if active[aid] == 1 and delta == 1:
                    mask |= bits[aid]
                    risk += weights[aid]
                elif active[aid] == 0:
                    mask &= ~bits[aid]
                    risk -= weights[aid]
            previous = pos
        return sorted(targets), bits, weights

    def plan(self, day, slots):
        if self.dependencies:
            return constrained_plan(self, day, slots)
        # Select the lowest-risk newer release that fixes something. Rank
        # upgrades by loss avoided through the next maintenance window.
        candidates = []
        options = {}
        for did, device in self.devices.items():
            windows = device["windows"]
            if day % 7 not in windows or not slots:
                continue
            if any(start <= day <= end for start, end in self.freezes.get(did, ())):
                continue
            span = next(i for i in range(1, 8) if (day + i) % 7 in windows)
            for name, old in self.running[did].items():
                before = self.matches(name, old)
                if not before:
                    continue
                if name not in options:
                    options[name] = self.targets(name)
                targets, bits, weights = options[name]
                current = sum(bits[i] for i in before)
                for risk, _, mask, target in targets:
                    if current & ~mask and version(name[0], target) > version(name[0], old):
                        gain = (sum(weights[i] for i in before) - risk) * span
                        for aid in before:
                            if not mask & bits[aid]:
                                due = self.open[did][aid][1]
                                late = max(0, min(span, day + span - 1 - due))
                                gain += 4 * late * weights[aid]
                        candidates.append((-gain * device["criticality"], did, name, target))
                        break
        groups = defaultdict(list)
        for score, did, name, target in candidates:
            slot = (name, target, did if name[0] == "plain" else None)
            groups[slot].append((score, did, name, target))
        ranked = sorted(groups.values(), key=lambda group: (sum(c[0] for c in group), min(group)))
        return [dict(deployment_id=d, ecosystem=p[0], package=p[1], version=v)
                for group in ranked[:slots] for _, d, p, v in sorted(group)]

    def change(self, op, ident, b, team):
        day = b["day"]
        if day < self.day:
            return error(409, "stale_time")
        if op == "tokens":
            owner = b.get("role") or ("team", b["team_id"])
            if owner not in self.tokens:
                return error(404, "not_found")
            if b["token"] in self.used:
                return error(409, "token_taken")
            self.tokens[owner] = b["token"]
            self.used.add(b["token"])
            return 200, {"token": {k: v for k, v in b.items() if k != "token"}}
        if op == "freezes":
            did = b["deployment_id"]
            if not self.visible(did, team):
                return error(404, "not_found")
            self.freezes[did].append((b["from"], b["until"]))
            return 201, {"freeze": b}
        if op in ("releases", "yanks"):
            name = identity(b)
            v = version(name[0], b["version"])
            versions = self.releases[name]
            if op == "yanks":
                if v not in versions:
                    return error(409, "unknown_release")
                if v in self.yanked[name]:
                    return error(409, "already_yanked")
                self.yanked[name].add(v)
                return 200, {"yank": dict(with_ecosystem(b), version=versions[v])}
            if v in versions:
                return error(409, "already_released")
            versions[v] = b["version"]
            deps = requirements(b)
            if deps:
                self.dependencies[name, v] = deps
            release = with_ecosystem(b)
            release.setdefault("requires", [])
            return 201, {"release": release}
        if op == "advisories":
            aid, name = b["advisory_id"], identity(b)
            if aid in self.advisories:
                return error(409, "already_exists")
            a = dict(with_ecosystem(b), published_day=day, exploited_day=None)
            del a["day"]
            self.advisories[aid] = a
            self.by_package[name][aid] = [bounds(name[0], r) for r in b["ranges"]]
            # Extend cached matches only for the newly published advisory.
            ranges = self.by_package[name][aid]
            for ver, matches in self.affected.get(name, {}).items():
                if any(lo <= version(name[0], ver) < hi for lo, hi in ranges):
                    self.affected[name][ver] = matches | {aid}
            for did, packages in self.running.items():
                if name in packages and aid in self.matches(name, packages[name]):
                    self.open[did] = {**self.open[did], aid: (day, day + deadline(a["severity"]))}
            return 201, {"advisory": a}
        if op == "exploited":
            a = self.advisories[ident]
            if a["exploited_day"] is not None:
                return error(409, "already_exploited")
            self.advisories[ident] = dict(a, exploited_day=day)
            return 200, {"advisory": self.advisories[ident]}
        if op == "plans":
            if day in self.plans:
                return error(409, "already_planned")
            self.plans[day] = dict(b, upgrades=self.plan(**b))
            return 201, {"plan": self.plans[day]}
        device = self.devices[ident]
        if op == "scans":
            packages = {identity(item): item["version"] for item in b["packages"]}
            if any(version(p[0], v) not in self.releases.get(p, ()) for p, v in packages.items()):
                return error(409, "unknown_release")
            self.running[ident] = packages
            self.reconcile(ident, day)
            self.origins[ident] = self.roots(ident)
            device = dict(device, packages=sorted(map(with_ecosystem, b["packages"]), key=identity),
                          last_scan_day=day)
        else:
            device = dict(device, **{k: v for k, v in b.items() if k != "day"})
        self.devices[ident] = device
        return 200, {"deployment": device}

    def request(self, method, path, token, key, b, query, generation=3):
        caller = next((k for k, v in self.tokens.items() if v == token), None)
        if caller is None:
            return error(401, "unauthenticated"), False
        team = caller[1] if isinstance(caller, tuple) else None
        role = "team" if team else caller
        for verb, pattern, roles, op in ROUTES:
            match = re.fullmatch(pattern, path)
            if verb == method and match:
                break
        else:
            return error(404, "not_found"), False
        if role not in roles.split():
            return error(403, "forbidden"), False
        ident = match[1] if match.groups() else None
        if ident and not (self.visible(ident, team) if path.startswith("/deployments/")
                          else ident in self.advisories):
            return error(404, "not_found"), False
        if method == "GET":
            if op == "summary":
                return (200, self.at(query).summary()), False
            if op == "exposures":
                return self.exposures(team, query), False
            obj = self.at(query).devices[ident] if op == "deployment" else self.advisories[ident]
            return (200, {op: obj}), False
        validate(op, b)
        check(1 <= len(string(key)) <= 200)
        previous = self.keys.get((caller, key))
        if previous:
            if previous[:2] != (path, b):
                return error(409, "idempotency_key_reuse"), False
            return previous[2], False
        prior = self.snapshot() if b["day"] > self.day else None
        result = self.change(op, ident, b, team)
        if generation < 3 and op == "releases" and result[0] == 201:
            result[1]["release"].pop("requires")
        if generation == 1:
            result = result[0], original_record(result[1])
        if result[0] < 300:
            if prior is not None:
                self.history[self.day] = prior
            self.day = b["day"]
            if generation < 3:
                self.cutoff = self.day
            # Even token rotation can advance the day past a deadline.
            self._summary = None
        self.keys[caller, key] = path, b, result
        return result, True


ROUTES = [
    ("POST", "/freezes", "ops team", "freezes"),
    ("POST", "/yanks", "feed", "yanks"),
    ("GET", "/summary", "ops", "summary"),
    ("GET", "/exposures", "ops team", "exposures"),
    ("GET", "/deployments/([^/]+)", "ops team", "deployment"),
    ("GET", "/advisories/([^/]+)", "ops", "advisory"),
    ("POST", "/deployments/([^/]+)/scans", "scanner", "scans"),
    ("POST", "/deployments/([^/]+)/changes", "ops", "changes"),
    ("POST", "/advisories/([^/]+)/exploited", "feed", "exploited"),
    ("POST", "/advisories", "feed", "advisories"),
    ("POST", "/releases", "feed", "releases"),
    ("POST", "/plans", "ops", "plans"),
    ("POST", "/tokens", "ops", "tokens"),
]
