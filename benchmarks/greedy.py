"""Deterministic one-pass baseline with no backtracking and no optimality claims."""
from collections import defaultdict
from time import perf_counter

from backend.optimizer.model import _seating_units


def greedy(scenario, prior=None, seconds=10):
    deadline = perf_counter() + seconds
    old = prior or {}
    guests = {g["id"]: g for g in scenario["guests"] if g["rsvpStatus"] == "CONFIRMED"}
    units, unit_of, apart = _seating_units(guests, scenario["constraints"])
    tables = {t["id"]: t for t in scenario["tables"] if t["active"]}
    remaining = {t: v["capacity"] for t, v in tables.items()}
    slots = {t: v["accessibleSlots"] for t, v in tables.items()}
    conflicts = defaultdict(set)
    for a, b in apart:
        left, right = unit_of[a], unit_of[b]
        conflicts[left].add(right)
        conflicts[right].add(left)

    groups = defaultdict(list)
    for gid, g in guests.items():
        if "groupId" in g:
            groups[g["groupId"]].append(gid)
    rewards = defaultdict(list)
    for rule in scenario["constraints"]:
        if rule["confirmed"] and not rule["hard"]:
            members = (groups[rule["groupId"]] if rule["type"] == "GROUP_TOGETHER"
                       else [gid for gid in rule["guestIds"] if gid in guests])
            if len(members) >= 2:
                indexes = {unit_of[gid] for gid in members}
                for i in indexes:
                    rewards[i].append((indexes - {i}, rule["type"], rule["weight"]))

    def order(i):
        unit = units[i]
        return (not any("lockedTableId" in g for g in unit),
                not any(old.get(g["id"]) in tables for g in unit),
                -sum(g["requiresAccessibleSeat"] for g in unit),
                -len(unit), -len(conflicts[i]), min(g["id"] for g in unit))

    chosen = {}
    seats = {}
    timed_out = False
    for i in sorted(range(len(units)), key=order):
        if perf_counter() >= deadline:
            timed_out = True
            break
        unit = units[i]
        need = sum(g["requiresAccessibleSeat"] for g in unit)
        locks = {g["lockedTableId"] for g in unit if "lockedTableId" in g}
        blocked = {chosen[j] for j in conflicts[i] if j in chosen}
        best = None
        for tid, table in tables.items():
            if (len(unit) > remaining[tid] or need > slots[tid] or tid in blocked
                    or (locks and locks != {tid}) or i in conflicts[i]):
                continue
            score = sum(p["weight"] for g in unit for p in g["preferences"]
                        if p["confirmed"] and p["tag"] in table["tags"])
            for others, kind, weight in rewards[i]:
                if others <= chosen.keys():
                    together = all(chosen[j] == tid for j in others)
                    if together != (kind == "SEPARATE"):
                        score += weight
            moves = sum(g["id"] in old and old[g["id"]] != tid for g in unit)
            rank = (moves, -score, -remaining[tid], tid)
            if best is None or rank < best:
                best = rank
        if best is None:
            continue
        tid = best[-1]
        chosen[i] = tid
        seats.update((g["id"], tid) for g in unit)
        remaining[tid] -= len(unit)
        slots[tid] -= need

    status = "FEASIBLE" if len(seats) == len(guests) else ("TIME_LIMIT" if timed_out else "PARTIAL")
    return status, seats
