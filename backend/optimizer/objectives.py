"""Integer objectives on the existing hard-feasible seating units."""
from collections import defaultdict

from .types import Plan


def movement_expression(previous_plan: Plan, choices, unit_of):
    previous = previous_plan["result"]
    if previous["status"] not in {"OPTIMAL", "FEASIBLE"}:
        raise ValueError("Repair requires a feasible previous plan.")
    seen = set()
    moves = []
    for assignment in previous["assignments"]:
        guest = assignment["guestId"]
        if guest in seen:
            raise ValueError("Duplicate guest in the previous plan.")
        seen.add(guest)
        if guest in unit_of:
            row = choices[unit_of[guest]]
            # A closed, removed or otherwise ineligible old table forces a move.
            moves.append(1 - row.get(assignment["tableId"], 0))
    return sum(moves)


def preference_expression(model, scenario, choices, unit_of):
    tables = {t["id"]: t for t in scenario["tables"]}
    groups = defaultdict(list)
    terms = []
    for guest in scenario["guests"]:
        if guest["id"] not in unit_of:
            continue
        unit = unit_of[guest["id"]]
        if "groupId" in guest:
            groups[guest["groupId"]].append(unit)
        weights = defaultdict(int)
        for pref in guest["preferences"]:
            if pref["confirmed"]:
                weights[pref["tag"]] += pref["weight"]
        if weights:
            for tid, selected in choices[unit].items():
                weight = sum(weights.get(tag, 0) for tag in tables[tid]["tags"])
                if weight:
                    terms.append(weight * selected)

    # Introduce table-number variables only for units mentioned by soft rules.
    # A group reward needs one comparison per member against a common anchor.
    number = {tid: i for i, tid in enumerate(tables)}
    table_vars = {}
    pair_equalities = {}

    def table_of(unit):
        if unit not in table_vars:
            table = model.new_int_var(0, max(0, len(tables) - 1), f"table_{unit}")
            model.add(table == sum(number[t] * selected for t, selected in choices[unit].items()))
            table_vars[unit] = table
        return table_vars[unit]

    def same_table(left, right):
        key = tuple(sorted((left, right)))
        if key not in pair_equalities:
            same = model.new_bool_var(f"same_{key[0]}_{key[1]}")
            a, b = table_of(left), table_of(right)
            model.add(a == b).only_enforce_if(same)
            model.add(a != b).only_enforce_if(~same)
            pair_equalities[key] = same
        return pair_equalities[key]

    for rule in scenario["constraints"]:
        if rule["hard"] or not rule["confirmed"]:
            continue
        if rule["type"] == "GROUP_TOGETHER":
            members = groups[rule["groupId"]]
        else:
            members = [unit_of[g] for g in rule["guestIds"] if g in unit_of]
        if len(members) < 2:
            continue
        units = sorted(set(members))
        matches = [same_table(units[0], u) for u in units[1:]]
        if not matches:
            together = 1  # All participants already belong to a single hard unit.
        elif len(matches) == 1:
            together = matches[0]
        else:
            together = model.new_bool_var(f"together_{rule['id']}")
            model.add_min_equality(together, matches)
        satisfied = 1 - together if rule["type"] == "SEPARATE" else together
        terms.append(rule["weight"] * satisfied)
    return sum(terms)
