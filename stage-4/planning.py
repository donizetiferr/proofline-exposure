"""Find simultaneous upgrades by following violated requirements."""

from versions import version


def slot(did, name, target):
    return name, target, did if name[0] == "plain" else None


class Deployment:
    def __init__(self, fleet, did, available):
        self.did = did
        self.fleet = fleet
        self.current = {p: version(p[0], v) for p, v in fleet.running[did].items()}
        self.chosen = {}
        self.available = available
        self.domains = None

    def propagate(self, domains, queue):
        # Each candidate needs at least one compatible neighbor in both
        # directions. Removing an option can invalidate another package's
        # last choice, including through a cycle or a long dependency chain.
        while queue:
            src, dst = queue.pop()
            before = domains[src]
            after = [v for v in before if any(
                self.compatible(src, v, dst, w) for w in domains[dst])]
            if not after:
                return False
            if len(after) < len(before):
                domains[src] = after
                queue.update((p, src) for p in self.neighbors[src] if p != dst)
        return True

    def prepare(self):
        deps = self.fleet.dependencies
        self.neighbors = {p: set() for p in self.current}
        self.domains = {}
        for p, old in self.current.items():
            choices = [old] + [v for v in self.available[p] if v > old
                               and deps.get((p, v), {}).keys() <= self.current.keys()]
            self.domains[p] = choices
            for v in choices:
                for q in deps.get((p, v), {}):
                    if q in self.current:
                        self.neighbors[p].add(q)
                        self.neighbors[q].add(p)

        self.propagate(self.domains, {(p, q) for p in self.neighbors for q in self.neighbors[p]})

    def compatible(self, p, v, q, w):
        if v == self.current[p] and w == self.current[q]:
            return True
        deps = self.fleet.dependencies
        forward = deps.get((p, v), {}).get(q)
        reverse = deps.get((q, w), {}).get(p)
        return ((forward is None or forward[0] <= w < forward[1]) and
                (reverse is None or reverse[0] <= v < reverse[1]))

    def newer(self, name):
        if self.domains is None:
            self.prepare()
        return self.domains[name][1:]

    def bundle(self, name, targets, used, remaining):
        def cost(p, v):
            return int(slot(self.did, p, v) not in used)

        def search(domains, pending, budget):
            candidates = {}
            minimum = 0
            for p, choices in domains.items():
                if p in self.chosen or p in pending or self.current[p] in choices:
                    continue
                feasible = [v for v in choices if cost(p, v) <= budget]
                if not feasible:
                    return None
                minimum += min(cost(p, v) for v in feasible)
                if minimum > budget:
                    return None
                candidates[p] = feasible
            if not candidates:
                return pending
            p = min(candidates, key=lambda x: len(candidates[x]))
            for v in sorted(candidates[p], key=lambda x: cost(p, x)):
                branch = domains.copy()
                branch[p] = [v]
                if self.propagate(branch, {(q, p) for q in self.neighbors[p]}):
                    result = search(branch, {**pending, p: v}, budget - cost(p, v))
                    if result:
                        return result
            return None

        for target in targets:
            price = cost(name, target)
            if price > remaining or target not in self.domains[name]:
                continue
            branch = self.domains.copy()
            branch[name] = [target]
            if not self.propagate(branch, {(q, name) for q in self.neighbors[name]}):
                continue
            result = search(branch, {name: target}, remaining - price)
            if result:
                self.chosen.update(result)
                for p, v in result.items():
                    self.domains[p] = [v]
                self.propagate(self.domains, {(q, p) for p in result for q in self.neighbors[p]})
                return result
        return None


def constrained_plan(fleet, day, slots):
    if not slots:
        return []
    available = {p: sorted(versions.keys() - fleet.yanked[p], reverse=True)
                 for p, versions in fleet.releases.items()}
    ranked = []
    deployments = {}
    fixes = {}
    for did, device in fleet.devices.items():
        if day % 7 not in device["windows"] or any(
                start <= day <= end for start, end in fleet.freezes.get(did, ())):
            continue
        if not fleet.open.get(did):
            continue
        deployment = deployments[did] = Deployment(fleet, did, available)
        for name, old in fleet.running[did].items():
            before = fleet.actionable(did, name, old, day)
            if not before:
                continue
            newer = deployment.newer(name)
            key = name, deployment.current[name], tuple(newer), before
            if key not in fixes:
                # Favor versions introducing little risk, then the newest.
                options = []
                for v in newer:
                    after = fleet.matches(name, fleet.releases[name][v])
                    if before - after:
                        cost = sum(fleet.advisories[i]["severity"] *
                                   (10 if fleet.advisories[i]["exploited_day"] is not None else 1)
                                   for i in after)
                        options.append((cost, v))
                fixes[key] = [v for _, v in sorted(options, key=lambda x: x[0])]
            if fixes[key]:
                score = 0
                for aid in before:
                    a = fleet.advisories[aid]
                    urgency = 10000 if a["exploited_day"] is not None else 1000 + 9 * a["likelihood"]
                    score += urgency * a["severity"] * (5 if day > fleet.open[did][aid][1] else 1)
                ranked.append((-score * device["criticality"], did, name, fixes[key]))
    ranked.sort()
    used = set()
    result = []
    # A later assignment can make a previously unaffordable bundle fit
    # because a non-plain target on another deployment shares a slot.
    while ranked:
        pending = []
        size = len(result)
        for priority, did, name, targets in ranked:
            deployment = deployments[did]
            if name in deployment.chosen:
                continue
            if len(used) == slots and name[0] == "plain":
                continue
            bundle = deployment.bundle(name, targets, used, slots - len(used))
            if bundle is None:
                pending.append((priority, did, name, targets))
                continue
            for package, target in bundle.items():
                used.add(slot(did, package, target))
                result.append(dict(deployment_id=did, ecosystem=package[0], package=package[1],
                                   version=fleet.releases[package][target]))
        if len(result) == size:
            break
        ranked = pending
    return result
