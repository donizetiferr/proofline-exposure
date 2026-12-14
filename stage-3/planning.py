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
        self.options = {}

    def newer(self, name):
        if name not in self.options:
            self.options[name] = [v for v in self.available[name] if v > self.current[name]]
        return self.options[name]

    def conflict(self, changes, shared, budget):
        # A violated edge touching two assigned nodes cannot be repaired.
        # With one endpoint fixed, only the other endpoint may change.
        forced = {}
        for src, old in self.current.items():
            deps = self.fleet.dependencies.get((src, changes.get(src, old)), {})
            for dst, (lo, hi) in deps.items():
                if src not in changes and dst not in changes:
                    continue
                actual = changes.get(dst, self.current.get(dst))
                if actual is not None and lo <= actual < hi:
                    continue
                if actual is None or (src in changes and dst in changes):
                    return False
                need = dst if src in changes else src
                if need not in forced:
                    forced[need] = len(self.newer(need))
                    if not forced[need]:
                        return False
                    if need[0] == "plain" or need not in shared:
                        budget -= 1
                        if budget < 0:
                            return False
        return min(forced, key=forced.get) if forced else True

    def bundle(self, name, targets, used, shared, remaining):
        def search(package, choices, budget):
            for target in choices:
                cost = int(slot(self.did, package, target) not in used)
                if cost > budget:
                    continue
                self.chosen[package] = target
                need = self.conflict(self.chosen, shared, budget - cost)
                if need is True or (need is not False and
                                    search(need, self.newer(need), budget - cost)):
                    return True
                del self.chosen[package]
            return False

        old = set(self.chosen)
        if not search(name, targets, remaining):
            return None
        return {p: t for p, t in self.chosen.items() if p not in old}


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
            before = fleet.matches(name, old)
            if not before:
                continue
            key = name, deployment.current[name]
            if key not in fixes:
                # Favor versions introducing little risk, then the newest.
                options = []
                for v in deployment.newer(name):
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
    shared = set()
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
            bundle = deployment.bundle(name, targets, used, shared, slots - len(used))
            if bundle is None:
                pending.append((priority, did, name, targets))
                continue
            for package, target in bundle.items():
                used.add(slot(did, package, target))
                shared.add(package)
                result.append(dict(deployment_id=did, ecosystem=package[0], package=package[1],
                                   version=fleet.releases[package][target]))
        if len(result) == size:
            break
        ranked = pending
    return result
