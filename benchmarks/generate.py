"""Seeded synthetic wedding cases generated around a known legal seating."""
import argparse
import json
from copy import deepcopy
from math import ceil
from pathlib import Path
from random import Random


def generate(guests: int, seed: int, density: str = "low"):
    if guests < 2 or density not in {"low", "high"}:
        raise ValueError("Provide at least two guests and density low or high.")
    rng = Random(seed)
    ids = [f"G{i:04d}" for i in range(guests)]
    rng.shuffle(ids)
    blocks = [ids[i:i + 10] for i in range(0, guests, 10)]
    tags = ["warm", "quiet", "nearStage"]
    tables = []
    for i in range(len(blocks) + ceil(len(blocks) / 10)):
        tables.append({"id": f"T{i+1}", "capacity": 10, "accessibleSlots": 2,
                       "active": True, "tags": [tags[i % 3]], "x": i % 8, "y": i // 8})
    scenario = {"tables": tables, "guests": [], "groups": [], "constraints": []}
    rules = scenario["constraints"]

    def rule(kind, hard, **fields):
        rules.append({"id": f"R{len(rules)+1}", "type": kind, "hard": hard,
                      "confirmed": True, **fields})

    witness = {}
    for index, block in enumerate(blocks):
        family = f"F{index}"
        scenario["groups"].append({"id": family, "name": family})
        rule("GROUP_TOGETHER", True, groupId=family)
        accessible = rng.sample(block, min(2, len(block)))
        for pos, gid in enumerate(block):
            witness[gid] = tables[index]["id"]
            guest = {"id": gid, "name": f"Guest {gid}", "rsvpStatus": "CONFIRMED",
                     "requiresAccessibleSeat": gid in accessible,
                     "preferences": [{"tag": rng.choice(tags), "weight": rng.randint(1, 8), "confirmed": True}]}
            if pos < 3:
                guest["groupId"] = family
            if pos == 4 and index > 0:
                guest["lockedTableId"] = witness[gid]
            scenario["guests"].append(guest)

    for _ in range(guests // 10):
        rule("TOGETHER", False, guestIds=rng.sample(ids, 2), weight=3)
    # Densities use a common roster and nested sets of separation edges.
    if len(blocks) > 1:
        pairs = set()
        target = min(guests // (4 if density == "low" else 1),
                     sum(len(b) * (guests - len(b)) for b in blocks) // 2)
        while len(pairs) < target:
            a, b = sorted(rng.sample(ids, 2))
            if witness[a] != witness[b] and (a, b) not in pairs:
                pairs.add((a, b))
                rule("SEPARATE", True, guestIds=[a, b])
    scenario["guests"].sort(key=lambda g: g["id"])
    return scenario, witness


def disrupt(scenario, witness):
    changed = deepcopy(scenario)
    closed = changed["tables"][0]["id"]
    changed["tables"][0]["active"] = False
    cancelled = max(witness)
    guest = next(g for g in changed["guests"] if g["id"] == cancelled)
    guest["rsvpStatus"] = "CANCELLED"
    changed["guests"].append({"id": "new", "name": "New guest", "rsvpStatus": "CONFIRMED",
                              "requiresAccessibleSeat": False,
                              "preferences": [{"tag": "warm", "weight": 5, "confirmed": True}]})
    # Feasibility witness for checks only. No retained guest locked to the closed table.
    spare = next(t["id"] for t in changed["tables"] if t["id"] not in witness.values())
    repaired = {g: spare if t == closed else t for g, t in witness.items()}
    repaired["new"] = repaired.pop(cancelled)
    return changed, repaired


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guests", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--density", choices=["low", "high"], default="low")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    scenario, _ = generate(args.guests, args.seed, args.density)
    args.output.write_bytes((json.dumps(scenario, indent=2) + "\n").encode())
