"""Chapter 4: the deterministic task-scheduling MILP and its benchmarks.

The model is the one written in the thesis chapter "TASK SCHEDULING PROBLEM":
gas refilling (GR) and repair (RE) decisions on a set of GIS compartments,
technician windows, the operational refilling criterion, and a cap on the
cumulative ``SF6`` leakage obtained from the ideal-gas conversion.

Two constraint blocks admit an equivalent short form, and both are built here
so that the equivalence can be checked rather than asserted:

``pairwise``
    as written in the chapter: no two starts of a kind within their duration,
    quantified pairwise, and the post-repair pressure pinned for every pair
    (start, later period).

``compact``
    the same integer feasible set with O(T) rows: a sliding window of length
    ``d_gr`` (``d_re``) holds at most one GR (repair) start, and a
    nondecreasing repaired-indicator pins the pressure at ``p_bar`` from the
    completion of a repair onwards.

The cross-type exclusion of eq. (state-mutex) is on by default (``mutex``): a
compartment never carries a GR and a repair at the same time, as the duration
assumption of the chapter states.  With the durations of the parameter table it
is never binding at the optimum, which ``check_ch4_model.py`` verifies.

The solver is HiGHS through ``highspy``; Gurobi is used when an unrestricted
licence is available (the restricted licence in this environment refuses
models beyond 2000 rows or columns).

Solves are two-stage: the cost of eq. (sched-obj) is minimised first, then,
with cost fixed at its optimum, the leakage of the plan is minimised.  Cost
optima are typically numerous, and reporting the leakage of an arbitrary
optimum would make the environmental comparison depend on solver behaviour.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from math import inf

import numpy as np


# --------------------------------------------------------------------------
# small linear-expression / model builder
# --------------------------------------------------------------------------

class Expr:
    """Linear expression over column indices: constant plus coefficients."""

    __slots__ = ('const', 'terms')

    def __init__(self, const: float = 0.0, terms: dict[int, float] | None = None):
        self.const = float(const)
        self.terms = dict(terms or {})

    @classmethod
    def var(cls, col: int, coef: float = 1.0) -> Expr:
        return cls(0.0, {col: coef})

    def __add__(self, other):
        out = Expr(self.const, self.terms)
        if isinstance(other, Expr):
            out.const += other.const
            for c, v in other.terms.items():
                out.terms[c] = out.terms.get(c, 0.0) + v
        else:
            out.const += float(other)
        return out

    __radd__ = __add__

    def __mul__(self, scalar):
        s = float(scalar)
        return Expr(self.const * s, {c: v * s for c, v in self.terms.items()})

    __rmul__ = __mul__

    def __sub__(self, other):
        return self + (-1) * other

    def __rsub__(self, other):
        return (-1) * self + other

    def __neg__(self):
        return (-1) * self


class MILP:
    """Sparse MILP in row form; adapters solve it with HiGHS or Gurobi."""

    def __init__(self):
        self.col_lb: list[float] = []
        self.col_ub: list[float] = []
        self.kind: list[str] = []          # 'c' | 'b' | 'i'
        self.cost: list[float] = []
        self.rows: list[tuple[float, float, dict[int, float]]] = []

    def add_var(self, lb: float = 0.0, ub: float = inf, kind: str = 'c',
                cost: float = 0.0) -> int:
        self.col_lb.append(lb)
        self.col_ub.append(ub)
        self.kind.append(kind)
        self.cost.append(cost)
        return len(self.col_lb) - 1

    def add_row(self, expr: Expr, lo: float = -inf, hi: float = inf) -> None:
        rhs_lo = lo - expr.const
        rhs_hi = hi - expr.const
        self.rows.append((rhs_lo, rhs_hi, dict(expr.terms)))

    @property
    def n_cols(self) -> int:
        return len(self.col_lb)

    @property
    def n_rows(self) -> int:
        return len(self.rows)


def solve_highs(model: MILP, *, time_limit: float, gap: float,
                verbose: bool = False):
    """Solve with HiGHS through ``scipy.optimize.milp``.

    Infinite row bounds become a finite sentinel: every variable in this
    model is bounded (binaries, pressures inside the operating band), so no
    information is lost and the sparse matrix stays clean.
    """
    from scipy.optimize import LinearConstraint, milp
    from scipy.sparse import coo_matrix

    BIG = 1e20
    rows = [(r, c, float(v))
            for r, (_, _, terms) in enumerate(model.rows)
            for c, v in terms.items()]
    if rows:
        ri, ci, vv = zip(*rows)
        A = coo_matrix((vv, (ri, ci)),
                       shape=(model.n_rows, model.n_cols)).tocsr()
    else:
        A = coo_matrix((model.n_rows, model.n_cols)).tocsr()
    row_lb = [lo if lo > -inf else -BIG for lo, _, _ in model.rows]
    row_ub = [hi if hi < inf else BIG for _, hi, _ in model.rows]
    integrality = np.array([1 if k in ('b', 'i') else 0 for k in model.kind])
    lb = np.array([max(b, -BIG) for b in model.col_lb])
    ub = np.array([min(b, BIG) for b in model.col_ub])

    t0 = time.perf_counter()
    res = milp(np.asarray(model.cost, dtype=float),
               constraints=LinearConstraint(A, row_lb, row_ub),
               integrality=integrality, bounds=(lb, ub),
               options={'time_limit': float(time_limit),
                        'mip_rel_gap': float(gap), 'disp': verbose})
    dt = time.perf_counter() - t0
    # HiGHS status: 0 optimal, 1 time limit with a solution, 2 infeasible
    if res.x is None or res.status in (2, 3, 4, 5):
        return None, None, dt, str(res.status), None
    gap_out = None
    if getattr(res, 'fun', None) is not None:
        # scipy exposes the relative gap of a interrupted branch-and-cut run as
        # ``mip_gap`` alongside ``mip_dual_bound``
        if getattr(res, 'mip_gap', None) is not None:
            gap_out = float(res.mip_gap)
        elif getattr(res, 'mip_dual_bound', None) is not None:
            bound = float(res.mip_dual_bound)
            gap_out = abs(res.fun - bound) / max(abs(bound), 1e-9)
    return float(res.fun), np.asarray(res.x), dt, str(res.status), gap_out


def solve_gurobi(model: MILP, *, time_limit: float, gap: float,
                 verbose: bool = False):
    import gurobipy as gp
    from gurobipy import GRB

    g = gp.Model('ch4')
    g.setParam('OutputFlag', 1 if verbose else 0)
    g.setParam('TimeLimit', float(time_limit))
    g.setParam('MIPGap', float(gap))
    cols = []
    for j in range(model.n_cols):
        k = model.kind[j]
        vtype = (GRB.BINARY if k == 'b' else GRB.INTEGER if k == 'i'
                 else GRB.CONTINUOUS)
        lb = -GRB.INFINITY if model.col_lb[j] == -inf else model.col_lb[j]
        ub = GRB.INFINITY if model.col_ub[j] == inf else model.col_ub[j]
        cols.append(g.addVar(lb=lb, ub=ub, vtype=vtype, obj=model.cost[j]))
    g.setObjective(0, GRB.MINIMIZE)
    for lo, hi, terms in model.rows:
        expr = gp.LinExpr([v for v in terms.values()],
                          [cols[c] for c in terms])
        if lo > -inf and hi < inf and abs(lo - hi) < 1e-12:
            g.addConstr(expr == lo)
        else:
            if lo > -inf:
                g.addConstr(expr >= lo)
            if hi < inf:
                g.addConstr(expr <= hi)
    g.optimize()
    if g.SolCount == 0:
        return None, None, 0.0, str(g.Status), None
    x = np.array([c.X for c in cols])
    return g.ObjVal, x, g.Runtime, str(g.Status), g.MIPGap


def solve(model: MILP, *, time_limit: float = 120.0, gap: float = 1e-9,
          backend: str = 'auto', verbose: bool = False):
    """Solve with HiGHS by default; Gurobi only on explicit request."""
    if backend in ('auto', 'highs'):
        return solve_highs(model, time_limit=time_limit, gap=gap, verbose=verbose)
    if backend == 'gurobi':
        return solve_gurobi(model, time_limit=time_limit, gap=gap, verbose=verbose)
    raise ValueError(backend)


# --------------------------------------------------------------------------
# parameters and instances
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class SchedParams:
    """Parameters of one scheduling instance (chapter parameter table)."""
    c_gr: float = 10.0
    c_re: float = 100.0
    lam_ref: float = 1000.0
    kappa: float = 5.993            # kg per bar for V = 1 m^3
    H: int = 15                     # historical window (days)
    r_hist_bar: int = 2             # GR allowed inside the window
    rho_gr: int = 3                 # technicians per GR
    rho_re: int = 5                 # technicians per repair
    rho_bar_gr: float = 3.0         # technicians available for GR
    rho_bar_re: float = 5.0         # technicians available for repair
    d_gr: int = 1                   # GR duration (days)
    d_re: int = 3                   # repair duration (days)
    p_bar: float = 3.5
    p_min: float = 3.0
    eps: float = 0.01
    omega: float = 3.6              # Big-M: p_bar - (p_min + eps) rounded up
    q_multiplier: float | None = 1.0    # q_bar = q_multiplier * 2.5 I T / 30
    p_ref: float = 3.2              # trigger of the condition-based policy


def q_bar(params: SchedParams, I: int, T: int) -> float | None:
    if params.q_multiplier is None:
        return None
    return params.q_multiplier * 2.5 * I * T / 30.0


@dataclass(frozen=True)
class Instance:
    seed: int
    I: int
    T: int
    delta: np.ndarray
    p0: np.ndarray


def make_instance(seed: int, I: int, T: int, delta: float | np.ndarray = 0.008,
                  p_lo: float = 3.001, p_hi: float = 3.5) -> Instance:
    """Initial pressures drawn uniformly above the alarm floor.

    A draw that sits at or below the alarm floor p_min + eps of the model is
    raised a hair above it: such a compartment would already have been tripped
    out of service before the horizon opens, and with p_{i,0} pinned and
    p_{i,t} >= p_min + eps the model is infeasible at t = 0.  Draws strictly
    above the floor are left exactly as sampled, so the instances of every
    other cell of the grid are unchanged.
    """
    rng = np.random.default_rng(seed)
    d = np.full(I, float(delta)) if np.isscalar(delta) else np.asarray(delta)
    p0 = np.maximum(rng.uniform(p_lo, p_hi, I), 3.0101)
    return Instance(seed=seed, I=I, T=T, delta=d, p0=p0)


@dataclass
class Plan:
    gr: dict[tuple[int, int], int] = field(default_factory=dict)
    re: dict[tuple[int, int], int] = field(default_factory=dict)
    status: str = ''
    backend: str = ''
    seconds: float = 0.0
    gap: float | None = None
    cost: float | None = None
    cost_stage2: float | None = None
    leakage_kg: float | None = None
    cap_kg: float | None = None
    breaches: int = 0
    alarms: int = 0
    n_gr: int = 0
    n_re: int = 0
    n_rows: int = 0
    n_cols: int = 0


# --------------------------------------------------------------------------
# the MILP
# --------------------------------------------------------------------------

def build_model(inst: Instance, params: SchedParams, *, compact: bool = True,
                drop_form: str = 'two_row', mutex: bool = True) -> MILP:
    """Rows and columns of the chapter model (see module docstring).

    ``compact`` chooses the sliding-window reading of the no-overlap
    constraints instead of the pairwise one; ``drop_form`` chooses the
    two-row reading of the leakage linearisation instead of the Big-M
    selector form.  Both pairs are equivalent, as ``check_ch4_model.py``
    verifies; the defaults are what the study solves.  ``mutex`` adds the
    chapter's cross-type exclusion, which keeps a compartment from carrying a
    refilling and a repair at the same time; ``check_ch4_model.py`` verifies
    that it never binds at the optimum for the parameters of the chapter.
    """
    I, T, P = inst.I, inst.T, params
    m = MILP()

    u_gr = {(i, t): m.add_var(0, 1, 'b', P.c_gr) for i in range(I) for t in range(T)}
    u_re = {(i, t): m.add_var(0, 1, 'b', P.c_re) for i in range(I) for t in range(T)}
    zeta = {(i, t): m.add_var(0, 1, 'b', P.lam_ref)
            for i in range(I) for t in range(T + 1)}
    s_gr = {(i, t): m.add_var(0, 1, 'b') for i in range(I) for t in range(T + 1)}
    s_re = {(i, t): m.add_var(0, 1, 'b') for i in range(I) for t in range(T + 1)}
    rep = {(i, t): m.add_var(0, 1, 'b') for i in range(I) for t in range(T + 1)}
    p = {(i, t): m.add_var(P.p_min + P.eps, P.p_bar)
         for i in range(I) for t in range(T + 1)}
    dp = {(i, t): m.add_var(0.0, P.omega) for i in range(I) for t in range(1, T + 1)}
    bdrop = ({(i, t): m.add_var(0, 1, 'b')
              for i in range(I) for t in range(1, T + 1)}
             if drop_form == 'binary' else {})

    def starts(t: int, d: int):
        return range(max(0, t - d + 1), min(t, T - 1) + 1)

    def sum_cols(cols):
        e = Expr()
        for c in cols:
            if not isinstance(c, int):
                raise TypeError(f'column index expected, got {c!r}')
            e = e + Expr.var(c)
        return e

    # initial pressure
    for i in range(I):
        m.add_row(Expr.var(p[i, 0]), lo=inst.p0[i], hi=inst.p0[i])

    # technician windows
    cap_gr = P.rho_bar_gr / P.rho_gr
    cap_re = P.rho_bar_re / P.rho_re
    for t in range(T + 1):
        m.add_row(sum_cols(u_gr[i, tp] for i in range(I)
                           for tp in starts(t, P.d_gr)), hi=cap_gr)
        m.add_row(sum_cols(u_re[i, tp] for i in range(I)
                           for tp in starts(t, P.d_re)), hi=cap_re)

    # pressure dynamics, suspended while occupied or after a repair
    for i in range(I):
        for t in range(T):
            susp = (Expr.var(s_gr[i, t]) + Expr.var(s_re[i, t])
                    + Expr.var(rep[i, t]))
            lhs = (Expr.var(p[i, t + 1])
                   - (1 - inst.delta[i]) * Expr.var(p[i, t]))
            # p_{t+1} = (1-delta) p_t whenever nothing is ongoing
            m.add_row(lhs + P.omega * susp, lo=0.0)
            m.add_row(lhs - P.omega * susp, hi=0.0)

    # GR restores p_bar at completion
    for i in range(I):
        for t in range(T):
            if t + P.d_gr <= T:
                # p_{t+d} >= p_bar - M(1-u)  and  p_{t+d} <= p_bar + M(1-u)
                m.add_row(Expr.var(p[i, t + P.d_gr])
                          - P.omega * Expr.var(u_gr[i, t]), lo=P.p_bar - P.omega)
                m.add_row(Expr.var(p[i, t + P.d_gr])
                          + P.omega * Expr.var(u_gr[i, t]), hi=P.p_bar + P.omega)

    # after a repair the compartment stays at p_bar
    for i in range(I):
        for t in range(T + 1):
            done = [u_re[i, tp] for tp in range(0, min(t - P.d_re, T - 1) + 1)]
            m.add_row(Expr.var(rep[i, t]) - sum_cols(done), hi=0.0)
            if t > 0:
                m.add_row(Expr.var(rep[i, t]) - Expr.var(rep[i, t - 1]), lo=0.0)
            if t >= P.d_re:
                m.add_row(Expr.var(rep[i, t]) - Expr.var(u_re[i, t - P.d_re]), lo=0.0)
            m.add_row(Expr.var(p[i, t]) - P.omega * Expr.var(rep[i, t]),
                      lo=P.p_bar - P.omega)
            if not compact:
                for tp in range(0, min(t, T - 1) + 1):
                    if tp + P.d_re <= t:
                        m.add_row(Expr.var(p[i, t])
                                  + P.omega * Expr.var(u_re[i, tp]),
                                  hi=P.p_bar + P.omega)

    # state variables mark the occupied periods
    for i in range(I):
        for t in range(T):
            for k in range(P.d_gr):
                if t + k <= T:
                    m.add_row(Expr.var(s_gr[i, t + k]) - Expr.var(u_gr[i, t]), lo=0.0)
            for k in range(P.d_re):
                if t + k <= T:
                    m.add_row(Expr.var(s_re[i, t + k]) - Expr.var(u_re[i, t]), lo=0.0)
            m.add_row(Expr.var(s_gr[i, t])
                      - sum_cols(u_gr[i, tp] for tp in starts(t, P.d_gr)), hi=0.0)
            m.add_row(Expr.var(s_re[i, t])
                      - sum_cols(u_re[i, tp] for tp in starts(t, P.d_re)), hi=0.0)

    # no overlapping work of the same kind on one compartment
    for i in range(I):
        if compact:
            for t in range(T):
                m.add_row(sum_cols(u_gr[i, tp] for tp in starts(t, P.d_gr)), hi=1.0)
                m.add_row(sum_cols(u_re[i, tp] for tp in starts(t, P.d_re)), hi=1.0)
        else:
            # pairwise over overlapping starts only: a second start is
            # forbidden while the first job of that kind is still running
            for t in range(T):
                for tp in range(t + 1, min(t + P.d_gr, T)):
                    m.add_row(Expr.var(u_gr[i, t]) + Expr.var(u_gr[i, tp]), hi=1.0)
                for tp in range(t + 1, min(t + P.d_re, T)):
                    m.add_row(Expr.var(u_re[i, t]) + Expr.var(u_re[i, tp]), hi=1.0)

    # eq. (state-mutex): a compartment carries one intervention at a time,
    # whatever its type, as promised by the duration assumption of the chapter.
    # Written on the start variables, exactly as in the chapter, so it is
    # identical under both readings of the same-type no-overlap block.
    if mutex:
        for i in range(I):
            for t in range(T):
                for tp in range(max(0, t - P.d_re + 1), min(t + P.d_gr, T)):
                    m.add_row(Expr.var(u_gr[i, t]) + Expr.var(u_re[i, tp]), hi=1.0)

    # operational refilling criterion
    for i in range(I):
        for t in range(1, T + 1):
            cnt = sum_cols(u_gr[i, tp] for tp in range(
                max(0, t - P.H), min(t, T - 1) + 1))
            # r_hist <= r_bar + zeta   and
            # r_hist >= r_bar + 1 - (r_bar + 1)(1 - zeta)
            m.add_row(cnt - Expr.var(zeta[i, t]), hi=P.r_hist_bar)
            m.add_row(cnt - (P.r_hist_bar + 1) * Expr.var(zeta[i, t]), lo=0.0)

    # positive part of the daily pressure change; exact because Delta p+ only
    # enters the leakage cap, which pushes it down to max(0, drop)
    if drop_form not in ('two_row', 'binary'):
        raise ValueError(f'unknown drop_form {drop_form!r}')
    for i in range(I):
        for t in range(1, T + 1):
            m.add_row(Expr.var(dp[i, t])
                      - Expr.var(p[i, t - 1]) + Expr.var(p[i, t]), lo=0.0)
            if drop_form == 'binary':
                # Big-M selector form of the max{} linearisation, kept only to
                # verify that the single row above loses nothing
                b = Expr.var(bdrop[i, t])
                m.add_row(P.omega * b - Expr.var(p[i, t - 1])
                          + Expr.var(p[i, t]), lo=0.0)
                m.add_row(P.omega * (1 - b)
                          + Expr.var(p[i, t - 1]) - Expr.var(p[i, t]), lo=0.0)
                m.add_row(P.omega * b - Expr.var(dp[i, t]), lo=0.0)
                m.add_row(P.omega * (1 - b) - Expr.var(dp[i, t])
                          + Expr.var(p[i, t - 1]) - Expr.var(p[i, t]), lo=0.0)

    qb = q_bar(P, I, T)
    if qb is not None:
        leak = Expr()
        for i in range(I):
            for t in range(1, T + 1):
                leak = leak + P.kappa * Expr.var(dp[i, t])
        m.add_row(leak, hi=qb)
    return m


def solve_scheduling(inst: Instance, params: SchedParams, *, compact: bool = True,
                     time_limit: float = 120.0, backend: str = 'auto',
                     tie_break_leakage: bool = True,
                     drop_form: str = 'two_row', mutex: bool = True) -> Plan:
    """Two-stage solve: minimum cost, then minimum leakage among cost optima.

    ``compact`` and ``drop_form`` select between the equivalent writings of
    the chapter; the study uses the defaults.
    """
    I, T, P = inst.I, inst.T, params
    plan = Plan(cap_kg=q_bar(P, I, T), backend=backend)

    model = build_model(inst, params, compact=compact, drop_form=drop_form,
                        mutex=mutex)
    plan.n_rows, plan.n_cols = model.n_rows, model.n_cols
    obj, x, dt, status, gap = solve(model, time_limit=time_limit, backend=backend)
    plan.seconds = dt
    plan.status = status
    plan.gap = gap
    if x is None:
        return plan
    plan.cost = obj

    if tie_break_leakage and status == '0':
        # the leakage tie break is only meaningful once the cost is proven
        # optimal; on a time-limited run the incumbent plan is reported as it
        # stands
        model2 = build_model(inst, params, compact=compact, mutex=mutex)
        # fix the cost: rows of model2 mirror model1 columns exactly
        cost_terms = Expr()
        for j, c in enumerate(model2.cost):
            if c:
                cost_terms = cost_terms + c * Expr.var(j)
        model2.add_row(cost_terms, hi=obj + 1e-6)
        for j in range(model2.n_cols):
            model2.cost[j] = 0.0
        dp_cols = _dp_columns(I, T)
        for j in dp_cols:
            model2.cost[j] = P.kappa
        obj2, x2, dt2, status2, gap2 = solve(model2, time_limit=time_limit,
                                             backend=backend)
        plan.seconds += dt2
        if x2 is not None:
            x = x2
            plan.cost_stage2 = obj2
            plan.status = f'{status}+{status2}'
            plan.gap = max(g or 0.0 for g in (gap, gap2))

    for i in range(I):
        for t in range(T):
            if x[_col_u_gr(I, T, P)(i, t)] > 0.5:
                plan.gr[(i, t)] = 1
            if x[_col_u_re(I, T, P)(i, t)] > 0.5:
                plan.re[(i, t)] = 1
    plan.n_gr = len(plan.gr)
    plan.n_re = len(plan.re)
    plan = plan_metrics(plan, inst, params)
    return plan


# column layouts are fixed by build_model; these helpers locate them.

def _offsets(I: int, T: int) -> dict[str, int]:
    """Column offsets of the blocks declared by :func:`build_model`.

    Declaration order: u_gr (I*T), u_re (I*T), then one I*(T+1) block each
    for zeta, s_gr, s_re, rep and p, then the daily drops dp (I*T, indexed
    by the period 1..T in which the drop happens).
    """
    n = I * T
    n2 = I * (T + 1)
    out = {'u_gr': 0, 'u_re': n, 'zeta': 2 * n}
    for k, name in enumerate(('s_gr', 's_re', 'rep', 'p'), start=1):
        out[name] = 2 * n + k * n2
    out['dp'] = 2 * n + 5 * n2
    return out


def _col_u_gr(I, T, P):
    o = _offsets(I, T)['u_gr']
    return lambda i, t: o + i * T + t


def _col_u_re(I, T, P):
    o = _offsets(I, T)['u_re']
    return lambda i, t: o + i * T + t


def _dp_columns(I, T):
    o = _offsets(I, T)['dp']
    return [o + i * T + k for i in range(I) for k in range(T)]


# --------------------------------------------------------------------------
# policies evaluated by simulation (benchmarks)
# --------------------------------------------------------------------------

def simulate_trajectory(plan: Plan, inst: Instance, params: SchedParams) -> np.ndarray:
    """Pressure paths implied by a plan; used for leakage and alarm counts."""
    I, T, P = inst.I, inst.T, params
    p = np.empty((I, T + 1))
    p[:, 0] = inst.p0
    busy_gr = np.zeros(I, dtype=int)
    busy_re = np.zeros(I, dtype=int)
    repaired = np.zeros(I, dtype=bool)
    for t in range(T):
        for i in range(I):
            if plan.gr.get((i, t)):
                busy_gr[i] = P.d_gr
            if plan.re.get((i, t)):
                busy_re[i] = P.d_re
            if busy_gr[i] > 0:
                busy_gr[i] -= 1
                p[i, t + 1] = P.p_bar if busy_gr[i] == 0 else p[i, t]
            elif busy_re[i] > 0:
                busy_re[i] -= 1
                if busy_re[i] == 0:
                    repaired[i] = True
                    p[i, t + 1] = P.p_bar
                else:
                    p[i, t + 1] = p[i, t]
            elif repaired[i]:
                p[i, t + 1] = P.p_bar
            else:
                p[i, t + 1] = (1 - inst.delta[i]) * p[i, t]
    return p


def plan_metrics(plan: Plan, inst: Instance, params: SchedParams) -> Plan:
    plan.n_gr = len(plan.gr)
    plan.n_re = len(plan.re)
    paths = simulate_trajectory(plan, inst, params)
    plan.leakage_kg = leakage_from_paths(paths, params)
    plan.alarms = int(np.sum(paths < params.p_min + params.eps - 1e-9))
    plan.cost = params.c_gr * plan.n_gr + params.c_re * plan.n_re
    return plan


def leakage_from_paths(paths: np.ndarray, params: SchedParams) -> float:
    drops = np.maximum(paths[:, :-1] - paths[:, 1:], 0.0)
    return float(params.kappa * drops.sum())


def solve_min_leakage(inst: Instance, params: SchedParams, *,
                      time_limit: float = 120.0, mutex: bool = True) -> Plan:
    """Smallest leaked mass this instance admits, allowance aside.

    The companion model of the published work: same constraints, objective
    turned from cost to mass. Because $\\Delta p^+$ is minimised here, the
    one-row linearisation of the chapter is exact for this objective too.
    The value answers "can this allowance be met at all", which is what the
    infeasible cells of the grid hinge on.
    """
    I, T, P = inst.I, inst.T, params
    plan = Plan(cap_kg=q_bar(P, I, T), backend='min_leakage')
    # the cap is what this value is meant to test, so it is left out
    model = build_model(inst, replace(params, q_multiplier=None), mutex=mutex)
    plan.n_rows, plan.n_cols = model.n_rows, model.n_cols
    for j in range(model.n_cols):          # cost off, mass on
        model.cost[j] = 0.0
    for j in _dp_columns(I, T):
        model.cost[j] = P.kappa
    obj, x, dt, status, gap = solve(model, time_limit=time_limit)
    plan.seconds, plan.status, plan.gap = dt, status, gap
    if x is None:
        return plan
    for i in range(I):
        for t in range(T):
            if x[_col_u_gr(I, T, P)(i, t)] > 0.5:
                plan.gr[(i, t)] = 1
            if x[_col_u_re(I, T, P)(i, t)] > 0.5:
                plan.re[(i, t)] = 1
    return plan_metrics(plan, inst, params)


def simulate_condition_based(inst: Instance, params: SchedParams,
                             lookahead: int = 10) -> Plan:
    """Condition-based benchmark of the chapter.

    A compartment is serviced when its pressure reaches ``p_ref``.  A refilling
    is replaced by a repair when the operational criterion is already
    exceeded, or when the pressure would pass the alarm floor before a
    refilling could be completed.  Technician limits are respected; the
    leakage cap is not part of the policy, which is the point of the
    comparison.
    """
    I, T, P = inst.I, inst.T, params
    p = inst.p0.copy()
    repaired = np.zeros(I, dtype=bool)
    gr_hist: list[list[int]] = [[] for _ in range(I)]
    busy_gr = np.zeros(I, dtype=int)
    busy_re = np.zeros(I, dtype=int)
    cap_gr = int(params.rho_bar_gr // params.rho_gr)
    cap_re = int(params.rho_bar_re // params.rho_re)
    plan = Plan(status='condition-based', cap_kg=q_bar(P, I, T))

    for t in range(T):
        busy_gr = np.maximum(0, busy_gr - 1)
        busy_re = np.maximum(0, busy_re - 1)
        # a job that just finished restores the pressure
        for i in range(I):
            if busy_gr[i] == 0 and plan.gr.get((i, t - P.d_gr)):
                p[i] = P.p_bar
            if busy_re[i] == 0 and plan.re.get((i, t - P.d_re)):
                repaired[i] = True
                p[i] = P.p_bar
        gr_on = int(np.sum(busy_gr > 0))
        re_on = int(np.sum(busy_re > 0))
        for i in np.argsort(p):                       # worst first
            if repaired[i] or busy_gr[i] > 0 or busy_re[i] > 0 or p[i] > P.p_ref:
                continue
            recent = [s for s in gr_hist[i] if s > t - P.H]
            # or with no crew free, the wait itself is dangerous
            wait = 0 if gr_on < cap_gr else min(
                max(0, next((t + k for k in range(1, lookahead + 1)
                             if all(busy_gr[j] == 0 or plan.gr.get((j, t + k - 1))
                                    for j in range(I))), lookahead)) - t, lookahead)
            fall_wait = p[i] * (1 - (1 - inst.delta[i]) ** (wait + P.d_gr - 1))
            if (len(recent) >= P.r_hist_bar
                    or p[i] - fall_wait <= P.p_min + P.eps):
                if re_on < cap_re:
                    plan.re[(i, t)] = 1
                    busy_re[i] = P.d_re
                    re_on += 1
            else:
                if gr_on < cap_gr:
                    plan.gr[(i, t)] = 1
                    busy_gr[i] = P.d_gr
                    gr_hist[i].append(t)
                    gr_on += 1
        # decay for the idle compartments
        for i in range(I):
            if busy_gr[i] == 0 and busy_re[i] == 0 and not repaired[i]:
                p[i] = (1 - inst.delta[i]) * p[i]
    return plan_metrics(plan, inst, params)


def simulate_periodic(inst: Instance, params: SchedParams) -> Plan:
    """Static preventive benchmark: refill each compartment on a fixed
    calendar, at the longest interval that still keeps the pressure above
    the alarm floor.  With the parameters of the chapter this interval is
    the eighteen-to-thirty-day cycle the operator is used to (Chapter 3)."""
    I, T, P = inst.I, inst.T, params
    plan = Plan(status='periodic', cap_kg=q_bar(P, I, T))
    cap_gr = int(params.rho_bar_gr // params.rho_gr)
    used: dict[int, int] = {}
    for i in range(I):
        # longest gap from p_bar that keeps the floor, in days
        k = max(1, int(np.floor(np.log((P.p_min + P.eps) / P.p_bar)
                                / np.log(1 - inst.delta[i]))))
        # first refill: the day before the floor would be reached
        t = max(1, int(np.floor(np.log((P.p_min + P.eps) / inst.p0[i])
                                / np.log(1 - inst.delta[i]))))
        while t < T:
            while t < T and used.get(t, 0) >= cap_gr:
                t += 1                      # wait for a crew
            if t >= T:
                break
            plan.gr[(i, t)] = 1
            used[t] = used.get(t, 0) + 1
            t += k
    return plan_metrics(plan, inst, params)
