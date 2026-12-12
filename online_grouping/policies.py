"""Strategy families compared in Chapter 6.

Naming follows the thesis tables:

===========  ============================================================
S1           reactive, no grouping (alarm-triggered, one trip per task)
S2           grouping, periodic re-solve, Chapter 5 window
S3           grouping, event-triggered, Chapter 5 window
S4           grouping, event-triggered, chance-constrained window
S5           the proposed method: risk window, the two trigger conditions,
             no protection of announced dates
S6           S5 with daily re-solve (upper bound on adaptivity)
S7           static plan, never re-optimised (open-loop Chapter 5 usage)
O1           clairvoyant online re-planning (regret reference)
===========  ============================================================

S5 is event-triggered with the trigger set of Section 6.4.3 kept after the
reduction, that is ``margin`` (condition 4, small risk margin) and ``periodic``
(condition 6, maximum interval).  The arms below with an explicit ``triggers``
argument vary that set and are not (yet) part of the thesis tables:

===================  ==================================================
S5_full              the configuration used before the reduction: all of
                     initial, unassigned, overdue, margin and drift, and with
                     the anchoring the method has since dropped
S5_margin_only       condition 4 alone
S5_periodic_only     condition 6 alone
===================  ==================================================
"""
from __future__ import annotations

from .controller import Strategy

# Chapter 5 window parameters used by the "nominal" window family.
_NOMINAL = dict(window='nominal', stability=False, detect=True)
_RISK = dict(window='risk', stability=False, detect=True)
# The method the chapter describes does not protect announced dates: a planned
# date is worth keeping only for what the grouping itself pays for it, so no
# anchoring term is added to the window problem.  ``stability`` is kept as a flag
# because the alternative is still there in the code, and ``S5_full`` below pins
# it, being the frozen pre-reduction configuration that the old results
# reproduce.
_PROPOSED = dict(grouping='M2', window='risk', stability=False)

# Trigger set used by the study before Section 6.4.3 was reduced.  Kept so the
# committed results stay reproducible: S5_full reproduces the old S5 exactly
# (checked by online_grouping/trigger_study.py --block verify).
TRIGGERS_FULL = 'initial,unassigned,overdue,margin,drift'


def strategies() -> list[Strategy]:
    return [
        Strategy('S1_reactive', grouping='none', replan='daily',
                 window='risk', stability=False, creation='reactive'),
        Strategy('S2_periodic', grouping='M2', replan='periodic', **_NOMINAL),
        Strategy('S3_event_ch5win', grouping='M2', replan='event', **_NOMINAL),
        Strategy('S4_event_riskwin', grouping='M2', replan='event', **_RISK),
        # triggers = None -> policy.triggers, now 'margin,periodic'
        Strategy('S5_proposed', replan='event', **_PROPOSED),
        Strategy('S6_daily', replan='daily', **_PROPOSED),
        Strategy('S7_static', replan='none', **_NOMINAL),
        Strategy('O2_offline_clair', replan='none',
                 window='risk', clairvoyant=True, stability=False,
                 creation='proactive', detect=False),
        Strategy('O1_oracle', replan='event', window='risk',
                 stability=True, clairvoyant=True),
        # --- trigger-set arms (Section 6.4.3 reduction) ----------------
        Strategy('S5_full', replan='event', triggers=TRIGGERS_FULL,
                 stability=True, **{k: v for k, v in _PROPOSED.items()
                                    if k != 'stability'}),
        Strategy('S5_margin_only', replan='event', triggers='margin', **_PROPOSED),
        Strategy('S5_periodic_only', replan='event', triggers='periodic',
                 **_PROPOSED),
    ]


def by_name(names: list[str] | None) -> list[Strategy]:
    table = {s.name: s for s in strategies()}
    if not names:
        return strategies()
    missing = [n for n in names if n not in table]
    if missing:
        raise KeyError(f'unknown strategies: {missing}')
    return [table[n] for n in names]


ORACLE = 'O1_oracle'
