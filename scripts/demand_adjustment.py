"""Scale whole months of area demand to a target energy (the ``demand`` run setting).

The built demand comes from NITI ICED's hourly export ("Yearly Demand
Profile"). In that export March 2026 is an hour-for-hour copy of January 2026
for every state (10,143 GWh, peak 17,359 MW for Tamil Nadu); downloading it
again gives the same data. Grid-India's daily power supply position reports
give Tamil Nadu 12,234 GWh for March 2026, peak 20,211 MW on 6 March.

Until the real hourly March demand is available, ``monthly_energy_gwh`` scales
the nine area demands of each listed month by one factor, so the month's total
matches the target. The shape within the month stays as built: for March that
is January's, including the Pongal dip on 15-18 March, and the scaled peak
(about 20,940 MW) is about 4% above the reported one. The interstate
injections and withdrawals are not demand and stay as built.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import pandas as pd
import pypsa

SECTION_KEYS = {"monthly_energy_gwh"}
DEMAND_SUFFIX = "_demand"
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def validate_section(section: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the checked ``demand`` settings."""
    section = section or {}
    unknown = set(section) - SECTION_KEYS
    if unknown:
        raise ValueError(f"demand: unknown key(s) {sorted(unknown)}; known: {sorted(SECTION_KEYS)}")
    targets = section.get("monthly_energy_gwh") or {}
    if not isinstance(targets, Mapping):
        raise ValueError('demand.monthly_energy_gwh must map months ("YYYY-MM") to energy in GWh')
    checked: dict[str, float] = {}
    for month, energy in targets.items():
        if not MONTH.fullmatch(str(month)):
            raise ValueError(f'demand.monthly_energy_gwh: "{month}" is not a month ("YYYY-MM")')
        period = pd.Period(str(month), freq="M")
        if isinstance(energy, bool) or not isinstance(energy, (int, float)) or not energy > 0:
            raise ValueError(f"demand.monthly_energy_gwh: {month} needs a positive energy in GWh")
        checked[str(period)] = float(energy)
    return {"monthly_energy_gwh": checked}


def demand_loads(network: pypsa.Network) -> pd.Index:
    """The area demand loads (the interstate injections and withdrawals are not demand)."""
    return network.loads.index[network.loads.index.str.endswith(DEMAND_SUFFIX)]


def apply_demand_adjustment(network: pypsa.Network, section: Mapping[str, Any] | None) -> pd.DataFrame:
    """Scale the area demand of each listed month to its target energy.

    Returns one row per scaled month: built and target energy (GWh) and the
    factor (empty when nothing is listed).
    """
    targets = validate_section(section)["monthly_energy_gwh"]
    if not targets:
        return pd.DataFrame(columns=["built_gwh", "target_gwh", "factor"])
    loads = demand_loads(network)
    if loads.empty:
        raise ValueError(f"demand.monthly_energy_gwh is set, but the network has no load named '*{DEMAND_SUFFIX}'")
    missing = loads.difference(network.loads_t.p_set.columns)
    if len(missing):
        raise ValueError(f"demand: area loads without an hourly series: {sorted(missing)}")
    snapshots = pd.DatetimeIndex(network.snapshots)
    months = snapshots.to_period("M")
    weights = network.snapshot_weightings.objective
    rows = []
    for month, target in targets.items():
        hours = snapshots[months == pd.Period(month, freq="M")]
        expected = pd.Period(month, freq="M").days_in_month * 24
        if weights.loc[hours].sum() != expected:
            raise ValueError(f"demand.monthly_energy_gwh: the network does not cover all of {month}")
        built = float(network.loads_t.p_set.loc[hours, loads].sum(axis=1).mul(weights.loc[hours]).sum()) / 1e3
        if built <= 0:
            raise ValueError(f"demand.monthly_energy_gwh: the built demand of {month} is not positive")
        factor = target / built
        network.loads_t.p_set.loc[hours, loads] *= factor
        rows.append((month, built, target, factor))
    return pd.DataFrame(rows, columns=["month", "built_gwh", "target_gwh", "factor"]).set_index("month")
