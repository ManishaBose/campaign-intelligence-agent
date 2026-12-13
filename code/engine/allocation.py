"""Optimization problem model and exact solver (pure functions, no LLM, no floats in the math).

Divisible spend is a small linear program: maximize sum(c_i * x_i) subject to the request budget, shared
scope caps, group caps, per-(scope, ad) limits and capacity-derived caps. With a handful of candidates the
optimum is found exactly by enumerating the feasible polytope's vertices in rational arithmetic and picking
the lexicographic best, which gives a deterministic tie-break:
  1. maximize the objective, 2. spend less money, 3. fill candidates in priority order
(priority = higher per-dollar coefficient first, then scope_id, ad_id).

Objectives (provisional semantics, calibrated on samples; see ARCHITECTURE 5.5 [OPEN]):
  cost_per_outcome / max_confirmed_outcomes: coefficient = outcomes per dollar (spend all eligible capacity
      in cheapest-first order; this equals the sample behaviour);
  net_value: coefficient = outcomes per dollar * net value per outcome - 1; a dollar is spent only if it
      returns more than it costs.
Indivisible reservation blocks are chosen by subset enumeration (exclusion groups, budget, scope caps).
"""
from __future__ import annotations

import hashlib
import itertools
import json
from fractions import Fraction
from typing import Optional

from models.request import Frozen, Objective

MAX_VERTEX_ROWS = 40
MAX_BLOCKS = 12


def _fr(x) -> Fraction:
    return x if isinstance(x, Fraction) else Fraction(str(x))


class SolverCandidate(Frozen):
    scope_id: str
    ad_id: str
    hist_spend_usd: float
    hist_outcomes: int
    net_value_per_outcome_usd: Optional[float] = None  # contribution minus incentive (net_value objective)
    ad_limit_usd: Optional[float] = None
    capacity_cap_usd: Optional[float] = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.scope_id, self.ad_id)

    def outcomes_per_usd(self) -> Fraction:
        return Fraction(self.hist_outcomes) / _fr(self.hist_spend_usd)


class GroupCap(Frozen):
    name: str
    keys: tuple[tuple[str, str], ...]
    cap_usd: float


class Block(Frozen):
    block_id: str
    scope_id: str
    ad_id: str
    price_usd: float
    projected_outcomes: int
    net_value_per_outcome_usd: Optional[float] = None
    exclusion_group: Optional[str] = None


class OptimizationProblem(Frozen):
    case_id: str
    budget_usd: float
    objective: Objective
    candidates: tuple[SolverCandidate, ...] = ()
    scope_caps: tuple[tuple[str, float], ...] = ()  # (scope_id, cap); absent scope = uncapped
    group_caps: tuple[GroupCap, ...] = ()
    blocks: tuple[Block, ...] = ()
    allow_negative_blocks: bool = False

    def handle(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]


class Allocation(Frozen):
    scope_id: str
    ad_id: str
    allocation_usd: float


class SolverResult(Frozen):
    problem_handle: str
    handle: str
    canonical: bool
    allocations: tuple[Allocation, ...]
    allocated_usd: float
    unallocated_usd: float
    objective_value: float
    expected_outcomes: float
    binding_constraints: tuple[str, ...]
    note: Optional[str] = None


# ---------------------------------------------------------------- coefficients

def _coefficient(problem: OptimizationProblem, c: SolverCandidate) -> Fraction:
    r = c.outcomes_per_usd()
    if problem.objective == "net_value":
        if c.net_value_per_outcome_usd is None:
            raise ValueError(f"net_value objective needs net_value_per_outcome_usd for {c.key}")
        return r * _fr(c.net_value_per_outcome_usd) - 1
    return r


def _ordered(problem: OptimizationProblem) -> list[tuple[SolverCandidate, Fraction]]:
    items = [(c, _coefficient(problem, c)) for c in problem.candidates if c.hist_outcomes > 0 and c.hist_spend_usd > 0]
    items.sort(key=lambda t: (-t[1], t[0].scope_id, t[0].ad_id))
    return items


# ------------------------------------------------------------------ linear algebra

def _solve_square(rows: list[list[Fraction]], rhs: list[Fraction]) -> Optional[list[Fraction]]:
    n = len(rows)
    aug = [list(r) + [b] for r, b in zip(rows, rhs)]
    for col in range(n):
        piv = next((i for i in range(col, n) if aug[i][col] != 0), None)
        if piv is None:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        pv = aug[col][col]
        aug[col] = [v / pv for v in aug[col]]
        for i in range(n):
            if i != col and aug[i][col] != 0:
                f = aug[i][col]
                aug[i] = [a - f * b for a, b in zip(aug[i], aug[col])]
    return [aug[i][n] for i in range(n)]


def _vertices(rows: list[list[Fraction]], rhs: list[Fraction], n: int) -> list[tuple[Fraction, ...]]:
    if len(rows) > MAX_VERTEX_ROWS:
        raise ValueError("problem too large for exact vertex enumeration")
    seen: set[tuple[Fraction, ...]] = set()
    for combo in itertools.combinations(range(len(rows)), n):
        x = _solve_square([rows[i] for i in combo], [rhs[i] for i in combo])
        if x is None:
            continue
        if all(sum(a * v for a, v in zip(rows[i], x)) <= rhs[i] for i in range(len(rows))):
            seen.add(tuple(x))
    return sorted(seen)


# ----------------------------------------------------------------- divisible LP

def _constraint_system(problem: OptimizationProblem, items):
    n = len(items)
    index = {c.key: i for i, (c, _) in enumerate(items)}
    rows: list[list[Fraction]] = []
    rhs: list[Fraction] = []
    names: list[str] = []

    def add(coefs: dict[int, int], bound: Fraction, name: str) -> None:
        row = [Fraction(0)] * n
        for i, v in coefs.items():
            row[i] = Fraction(v)
        rows.append(row)
        rhs.append(bound)
        names.append(name)

    for i in range(n):
        add({i: -1}, Fraction(0), f"nonneg:{i}")
    add({i: 1 for i in range(n)}, _fr(problem.budget_usd), "budget")
    caps = dict(problem.scope_caps)
    for scope_id, cap in sorted(caps.items()):
        members = {i: 1 for (sid, _), i in index.items() if sid == scope_id}
        if members:
            add(members, _fr(cap), f"scope_cap:{scope_id}")
    for g in problem.group_caps:
        members = {index[k]: 1 for k in g.keys if k in index}
        if members:
            add(members, _fr(g.cap_usd), f"group_cap:{g.name}")
    for (c, _), i in zip(items, range(n)):
        if c.ad_limit_usd is not None:
            add({i: 1}, _fr(c.ad_limit_usd), f"ad_limit:{c.scope_id}/{c.ad_id}")
        if c.capacity_cap_usd is not None:
            add({i: 1}, _fr(c.capacity_cap_usd), f"capacity:{c.scope_id}/{c.ad_id}")
    return rows, rhs, names


def _solve_divisible(problem: OptimizationProblem) -> tuple[list[tuple[SolverCandidate, Fraction]], list[Fraction], list[str]]:
    items = _ordered(problem)
    n = len(items)
    if n == 0:
        return items, [], []
    rows, rhs, names = _constraint_system(problem, items)
    coefs = [c for _, c in items]
    best_key = None
    best_x: Optional[tuple[Fraction, ...]] = None
    for x in _vertices(rows, rhs, n):
        key = (sum(c * v for c, v in zip(coefs, x)), -sum(x)) + tuple(x)
        if best_key is None or key > best_key:
            best_key, best_x = key, x
    assert best_x is not None
    # Spending never helps when the best achievable value is not positive: stay at zero.
    if sum(c * v for c, v in zip(coefs, best_x)) <= 0 and problem.objective == "net_value":
        best_x = tuple(Fraction(0) for _ in range(n))
    binding = [
        names[i] for i in range(len(rows))
        if not names[i].startswith("nonneg") and sum(a * v for a, v in zip(rows[i], best_x)) == rhs[i]
    ]
    return items, list(best_x), binding


# ----------------------------------------------------------------- indivisible blocks

def _solve_blocks(problem: OptimizationProblem) -> tuple[list[Block], list[str]]:
    blocks = sorted(problem.blocks, key=lambda b: b.block_id)
    if len(blocks) > MAX_BLOCKS:
        raise ValueError("too many reservation blocks for subset enumeration")
    caps = dict(problem.scope_caps)
    best: Optional[tuple] = None
    best_set: tuple[Block, ...] = ()

    def block_value(b: Block) -> Fraction:
        if problem.objective == "net_value":
            if b.net_value_per_outcome_usd is None:
                raise ValueError(f"net_value objective needs net_value_per_outcome_usd for {b.block_id}")
            return b.projected_outcomes * _fr(b.net_value_per_outcome_usd) - _fr(b.price_usd)
        return Fraction(b.projected_outcomes)

    for r in range(len(blocks) + 1):
        for subset in itertools.combinations(blocks, r):
            spend = sum((_fr(b.price_usd) for b in subset), Fraction(0))
            if spend > _fr(problem.budget_usd):
                continue
            groups = [b.exclusion_group for b in subset if b.exclusion_group]
            if len(groups) != len(set(groups)):
                continue
            per_scope: dict[str, Fraction] = {}
            for b in subset:
                per_scope[b.scope_id] = per_scope.get(b.scope_id, Fraction(0)) + _fr(b.price_usd)
            if any(s > _fr(caps[sid]) for sid, s in per_scope.items() if sid in caps):
                continue
            value = sum((block_value(b) for b in subset), Fraction(0))
            if subset and problem.objective == "net_value" and not problem.allow_negative_blocks and value <= 0:
                continue
            tie = tuple(b.block_id for b in subset)
            cand = (value, -spend)
            if best is None or cand > best[0] or (cand == best[0] and tie < best[1]):
                best, best_set = (cand, tie), subset
    binding = []
    spend = sum((_fr(b.price_usd) for b in best_set), Fraction(0))
    if spend == _fr(problem.budget_usd):
        binding.append("budget")
    return list(best_set), binding


# --------------------------------------------------------------------- public API

def _floor_cents(x: Fraction) -> float:
    return float(Fraction(int(x * 100), 100))


def solve(problem: OptimizationProblem, *, canonical: bool = True, note: Optional[str] = None) -> SolverResult:
    """Solve exactly. canonical=True marks the reference solution for the unmodified validated problem."""
    allocations: list[Allocation] = []
    expected = Fraction(0)
    objective = Fraction(0)
    binding: list[str]
    if problem.blocks:
        chosen, binding = _solve_blocks(problem)
        for b in chosen:
            allocations.append(Allocation(scope_id=b.scope_id, ad_id=b.ad_id, allocation_usd=float(_fr(b.price_usd))))
            expected += b.projected_outcomes
            if problem.objective == "net_value":
                objective += b.projected_outcomes * _fr(b.net_value_per_outcome_usd) - _fr(b.price_usd)
            else:
                objective += b.projected_outcomes
    else:
        items, xs, binding = _solve_divisible(problem)
        for (c, coef), x in zip(items, xs):
            if x > 0:
                allocations.append(Allocation(scope_id=c.scope_id, ad_id=c.ad_id, allocation_usd=_floor_cents(x)))
                expected += c.outcomes_per_usd() * x
                objective += coef * x
    allocations.sort(key=lambda a: (a.scope_id, a.ad_id))
    allocated = sum(a.allocation_usd for a in allocations)
    handle = hashlib.sha256(f"{problem.handle()}|{canonical}|{note or ''}".encode()).hexdigest()[:16]
    return SolverResult(
        problem_handle=problem.handle(), handle=handle, canonical=canonical,
        allocations=tuple(allocations), allocated_usd=round(allocated, 2),
        unallocated_usd=round(problem.budget_usd - allocated, 2),
        objective_value=float(objective), expected_outcomes=float(expected),
        binding_constraints=tuple(binding), note=note,
    )


def solve_alternative(problem: OptimizationProblem, *, exclude: tuple[tuple[str, str], ...] = (), note: str) -> SolverResult:
    """Counterfactual run: drop candidates or blocks. Never canonical; never a valid final plan."""
    banned = set(exclude)
    reduced = problem.model_copy(update={
        "candidates": tuple(c for c in problem.candidates if c.key not in banned),
        "blocks": tuple(b for b in problem.blocks if (b.scope_id, b.ad_id) not in banned),
    })
    return solve(reduced, canonical=False, note=note)


def verify_allocation(problem: OptimizationProblem, allocations: list[Allocation]) -> list[str]:
    """Independent feasibility check of an allocation against every constraint. Empty list = feasible."""
    problems: list[str] = []
    amounts = {(a.scope_id, a.ad_id): _fr(a.allocation_usd) for a in allocations}
    cands = {c.key: c for c in problem.candidates}
    blocks = {(b.scope_id, b.ad_id): b for b in problem.blocks}
    if any(v < 0 for v in amounts.values()):
        problems.append("negative allocation")
    if sum(amounts.values(), Fraction(0)) > _fr(problem.budget_usd):
        problems.append("request budget exceeded")
    for key, v in amounts.items():
        if v == 0:
            continue
        if problem.blocks:
            b = blocks.get(key)
            if b is None:
                problems.append(f"{key} is not an offered block")
            elif v != _fr(b.price_usd):
                problems.append(f"{key} must take the full block price")
            continue
        c = cands.get(key)
        if c is None:
            problems.append(f"{key} is not a fundable candidate")
            continue
        if c.ad_limit_usd is not None and v > _fr(c.ad_limit_usd):
            problems.append(f"{key} exceeds its ad limit")
        if c.capacity_cap_usd is not None and v > _fr(c.capacity_cap_usd):
            problems.append(f"{key} exceeds its capacity")
    for scope_id, cap in problem.scope_caps:
        if sum((v for (sid, _), v in amounts.items() if sid == scope_id), Fraction(0)) > _fr(cap):
            problems.append(f"scope cap exceeded for {scope_id}")
    for g in problem.group_caps:
        if sum((amounts.get(k, Fraction(0)) for k in g.keys), Fraction(0)) > _fr(g.cap_usd):
            problems.append(f"group cap {g.name} exceeded")
    groups: dict[str, int] = {}
    for key, v in amounts.items():
        b = blocks.get(key)
        if b and v > 0 and b.exclusion_group:
            groups[b.exclusion_group] = groups.get(b.exclusion_group, 0) + 1
    problems += [f"exclusion group {g} used more than once" for g, n in groups.items() if n > 1]
    return problems


def project_block_outcomes(price_usd: float, hist_outcomes: int, hist_spend_usd: float) -> int:
    """floor(price * historical outcomes / historical spend), exact."""
    return int((_fr(price_usd) * hist_outcomes) // _fr(hist_spend_usd))


def block_net_value(price_usd: float, projected_outcomes: int, contribution_usd: float, incentive_usd: float = 0.0) -> float:
    return float(projected_outcomes * (_fr(contribution_usd) - _fr(incentive_usd)) - _fr(price_usd))


def build_problem(
    request,
    evaluations,
    scopes,
    *,
    group_caps: tuple[GroupCap, ...] = (),
    blocks: tuple[Block, ...] = (),
    net_value_by_key: Optional[dict] = None,
    exclude_keys: frozenset = frozenset(),
) -> OptimizationProblem:
    """Compile fundable evaluations into the numerical problem. Candidates must be ELIGIBLE."""
    from engine.limits import capacity_spend_cap

    scope_caps = tuple(sorted((s.scope_id, s.max_spend_usd) for s in scopes if s.max_spend_usd is not None))
    default_net = None
    if request.outcome_value_usd is not None:
        default_net = request.outcome_value_usd - (request.incentive_cost_usd or 0.0)
    cands = []
    for ev in evaluations:
        if not ev.fundable or ev.key in exclude_keys:
            continue
        cap = None
        lim = ev.resolved_limit
        if lim is not None and lim.remaining_capacity is not None:
            cs = capacity_spend_cap(lim.remaining_capacity, ev.pooled.cost_per_outcome)
            cap = None if cs is None else float(cs)
        cands.append(SolverCandidate(
            scope_id=ev.scope_id, ad_id=ev.ad_id, hist_spend_usd=ev.pooled.spend_usd,
            hist_outcomes=ev.pooled.outcomes or 0,
            net_value_per_outcome_usd=(net_value_by_key or {}).get(ev.key, default_net),
            ad_limit_usd=None if lim is None else lim.max_spend_usd, capacity_cap_usd=cap,
        ))
    return OptimizationProblem(
        case_id=request.case_id, budget_usd=request.budget_usd, objective=request.objective,
        candidates=tuple(cands), scope_caps=scope_caps, group_caps=group_caps, blocks=blocks,
    )
