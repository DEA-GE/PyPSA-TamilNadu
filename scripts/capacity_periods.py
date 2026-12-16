"""Give each extendable capacity a copy per period of the LP, so it is not a dense column.

PyPSA links every hour's dispatch limit of an extendable asset to one capacity
variable. Over a year that variable sits in 8,760 rows per limit (26,280 for a
storage unit: discharge, charge and state of charge), a dense column for an
interior-point solver. On the Tamil Nadu battery capacity-expansion LP (nine
such columns) HiGHS' HiPO stalled at a 1% gap and handed over to IPX, which
took hours; normal equations overflowed (Dec 2026). The same LP without
batteries converged with HiPO in 12 minutes.

``split_capacity_by_period`` adds, for every extendable asset, one capacity
copy per period (a week by default), each at most the capacity, and moves the
hourly limits that a larger capacity relaxes (upper limits on discharge,
charge, state of charge and output) from the capacity onto the copy of their
period. The capacity then sits in one row per period plus the objective, and
no column has more than a period's hours of entries. Limits that a larger
capacity tightens (a minimum output above zero) keep the capacity itself.

Every hour stays within its limit at the capacity (copy <= capacity), so the
capacity, its cost and the dispatch it allows are as before. Each copy carries
a token cost (``COPY_COST``, 0.01 per MW per week: about 0.5 INR per MW and
year against 2.76 million for a battery). Without it, HiGHS' presolve sets
each copy to the capacity and substitutes it back (its aggregator), and the
dense columns return; with it, the optimum moves by at most that cost times
the copies.
"""

from __future__ import annotations

import logging

import linopy
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Component -> capacity variable attribute, for components whose hourly limits
# PyPSA ties to an extendable capacity.
CAPACITY_ATTRS = {
    "Generator": "p_nom",
    "StorageUnit": "p_nom",
    "Store": "e_nom",
    "Link": "p_nom",
}
COPY_DIM = "capacity_period"
# Objective cost per unit of each copy (currency per MW, or MWh for stores, per
# period). The smallest cost already in the LP is 0.01 (INR/MWh).
COPY_COST = 0.01


def copy_name(component: str) -> str:
    """Name of the copies of ``component``'s capacity in the model.

    No "-" in the name: PyPSA then leaves the variable and its constraint out
    of the results it writes back to the network.
    """
    return f"{component.lower()}_capacity_by_period"


def split_capacity_by_period(network, period: str = "W") -> dict[str, int]:
    """Move hourly limits of extendable capacities onto one copy per period.

    Call after every hourly constraint exists (for example last in
    ``extra_functionality``). Returns, per component, the number of hourly
    constraint groups that were moved onto the copies; an empty dict when
    nothing is extendable.
    """
    model = network.model
    snapshots = pd.DatetimeIndex(network.snapshots)
    codes, periods = pd.factorize(snapshots.to_period(period), sort=True)
    rewritten: dict[str, int] = {}
    for component, attr in CAPACITY_ATTRS.items():
        name = f"{component}-{attr}"
        if name not in model.variables:
            continue
        capacity = model.variables[name]
        if capacity.ndim != 1:
            continue
        asset_dim = capacity.dims[0]
        assets = capacity.indexes[asset_dim]
        cap_labels = capacity.labels.values
        if len(assets) == 0:
            continue
        upper = network.static(component)[f"{attr}_max"].reindex(assets).fillna(np.inf).to_numpy()
        columns = pd.RangeIndex(len(periods), name=COPY_DIM)
        copies = model.add_variables(
            lower=pd.DataFrame(0.0, index=assets, columns=columns),
            upper=pd.DataFrame(np.repeat(upper[:, None], len(periods), axis=1), index=assets, columns=columns),
            name=copy_name(component),
        )
        copy_labels = copies.labels.transpose(asset_dim, COPY_DIM).values  # (asset, period)
        model.add_constraints(copies - capacity <= 0, name=f"{copy_name(component)}_link")
        model.objective = model.objective + (COPY_COST * copies).sum()
        position = {int(label): i for i, label in enumerate(cap_labels)}

        count = 0
        for con_name in list(model.constraints):
            if con_name.startswith(copy_name(component)):
                continue
            con = model.constraints[con_name]
            lhs = con.lhs
            vars_da = lhs.data["vars"]
            if "snapshot" not in vars_da.dims:
                continue
            values = vars_da.values
            hit = np.isin(values, cap_labels)
            if not hit.any():
                continue
            labels = con.labels
            signs = np.unique(np.asarray(con.sign.values)[labels.values != -1])
            if len(signs) != 1:
                raise ValueError(f"{con_name}: mixed signs {signs.tolist()} cannot be rewritten")
            sign = str(signs[0])
            # Only limits that a larger capacity relaxes move to the copies:
            # capacity coefficient <= 0 in a "<=" row, >= 0 in a ">=" row.
            coeffs = lhs.data["coeffs"].values[hit]
            coeffs = coeffs[coeffs != 0]
            relaxes = (coeffs <= 0).all() if sign == "<=" else (coeffs >= 0).all() if sign == ">=" else False
            if coeffs.size == 0 or not relaxes:
                continue
            axis = vars_da.dims.index("snapshot")
            con_codes = codes[snapshots.get_indexer(pd.DatetimeIndex(vars_da.indexes["snapshot"]))]
            shape = [1] * values.ndim
            shape[axis] = len(con_codes)
            period_of = np.broadcast_to(con_codes.reshape(shape), values.shape)
            asset_of = np.vectorize(position.__getitem__, otypes=[np.int64])(values[hit])
            new_values = values.copy()
            new_values[hit] = copy_labels[asset_of, period_of[hit]]
            expr = linopy.LinearExpression(lhs.data.assign(vars=(vars_da.dims, new_values)), model)
            rhs, mask = con.rhs, labels != -1
            model.remove_constraints(con_name)
            model.add_constraints(expr, sign, rhs, name=con_name, mask=mask)
            count += 1
        rewritten[component] = count
        logger.info(
            "%s: %d extendable capacities split into %d %s periods (%d hourly constraint groups)",
            component, len(assets), len(periods), period, count,
        )
    return rewritten
