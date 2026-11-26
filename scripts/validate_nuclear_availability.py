"""Validate the modelled nuclear availability against SRPC and NITI data, FY2025-26.

The outage module (``outages.nuclear: record``) builds the nuclear units'
availability from auxiliary consumption and the NITI outage record only. This
script compares the result with two series kept for validation:

- **SRPC declared capacity** (ex-bus, per station: Kudankulam 1, Kudankulam 2,
  MAPS; ``data/model_inputs/nuclear_declared_capacity_FY2025_26.csv``): the
  modelled station availability, Tamil Nadu's units plus the fixed export
  schedule, against the declared capacity, mean MW per month.
- **NITI nuclear generation** (gross): monthly plant generation and the daily
  series behind the nuclear energy target. Nuclear runs at its availability
  (must-run), so the modelled generation is the available energy; it is
  compared net (ex-bus) and grossed up by the auxiliary consumption.

It also reports each unit's demonstrated capability (best whole day without
outage, NITI daily unit generation), which the module does not apply.

    python scripts/validate_nuclear_availability.py [--planned actual] [--forced actual]

Writes ``results/nuclear_validation/`` (gitignored).
"""

from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import pandas as pd
import pypsa
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from generator_outages import apply_outages, read_auxiliary, read_record  # noqa: E402
from prepare_coal_outages import build_capability_table, nuclear_units  # noqa: E402

DECLARED = ROOT / "data" / "model_inputs" / "nuclear_declared_capacity_FY2025_26.csv"
STATION_UNITS = ROOT / "data" / "model_inputs" / "nuclear_station_units.csv"
MONTHLY = ROOT / "data" / "model_inputs" / "niti_iced_tamil_nadu_monthly_generation.csv"
DAILY = ROOT / "model" / "nuclear_daily_energy_budget.csv"
OUTPUT = ROOT / "results" / "nuclear_validation"
PLANTS = {"kknpp": "Kudankulam Atomic Power Project", "kknppU2": "Kudankulam Atomic Power Project",
          "maps": "Madras Atomic Power Station"}


def station_availability(network: pypsa.Network, stations: pd.DataFrame) -> pd.DataFrame:
    """Hourly modelled ex-bus MW per station: Tamil Nadu units plus export schedule."""
    available = network.get_switchable_as_dense("Generator", "p_max_pu") * network.generators.p_nom
    frame = {}
    for station, members in stations.groupby("station"):
        columns = list(members.component) + [members.export_reservation.iloc[0]]
        frame[station] = available[[c for c in columns if c in available]].sum(axis=1)
    return pd.DataFrame(frame)


def validate(settings: dict) -> dict[str, pd.DataFrame]:
    network = pypsa.Network(ROOT / "model")
    result = apply_outages(network, settings)
    stations = pd.read_csv(STATION_UNITS)
    modelled = station_availability(network, stations)
    declared = pd.read_csv(DECLARED, index_col=0, parse_dates=True).reindex(modelled.index)
    month = modelled.index.to_period("M")
    availability = pd.concat(
        {"modelled_mw": modelled.groupby(month).mean(), "declared_mw": declared.groupby(month).mean()}, axis=1
    )
    for station in modelled:
        availability[("ratio", station)] = (
            availability[("modelled_mw", station)] / availability[("declared_mw", station)]
        )

    # Generation: must-run, so modelled generation = available energy (MWh -> GWh).
    auxiliary = read_auxiliary(settings["nuclear_auxiliary"]) / 100.0
    aux_by_station = stations.set_index("component").station.map(
        lambda s: float(auxiliary[stations.component[stations.station.eq(s)]].mean())
    ).groupby(stations.set_index("component").station).first()
    net = modelled.groupby(month).sum() / 1_000.0
    gross = net.div(1.0 - aux_by_station[net.columns], axis=1)
    observed = pd.read_csv(MONTHLY, parse_dates=["month"])
    observed = observed[observed.source.eq("nuclear")]
    observed = observed.assign(period=observed.month.dt.to_period("M")).pivot_table(
        index="period", columns="plant_name", values="generation_mu", aggfunc="sum"
    )
    daily = pd.read_csv(DAILY, parse_dates=["date"])
    daily_total = daily.groupby(daily.date.dt.to_period("M")).observed_generation_mu.sum()
    generation = pd.DataFrame({
        "modelled_net_gwh": net.sum(axis=1),
        "modelled_gross_gwh": gross.sum(axis=1),
        "niti_monthly_gwh": observed.sum(axis=1).reindex(net.index),
        "niti_daily_gwh": daily_total.reindex(net.index),
        "declared_gwh": declared.groupby(month).sum().sum(axis=1) / 1_000.0,
    })
    for plant in sorted(set(PLANTS.values())):
        codes = [code for code, name in PLANTS.items() if name == plant]
        generation[f"modelled_gross_gwh {plant}"] = gross[codes].sum(axis=1)
        generation[f"niti_monthly_gwh {plant}"] = observed[plant].reindex(net.index)

    reactors = nuclear_units()
    record = read_record(settings["nuclear_record"])
    capability = build_capability_table(reactors, record, source="nuclear")
    return {
        "station_monthly_availability": availability,
        "monthly_generation": generation,
        "unit_capability": capability,
        "units": result.nuclear_units,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--planned", default="actual")
    parser.add_argument("--forced", default="actual")
    args = parser.parse_args(argv)
    settings = yaml.safe_load((ROOT / "config" / "defaults.yaml").read_text(encoding="utf-8"))["outages"]
    settings.update(enabled=True, planned=args.planned, forced=args.forced, nuclear="record")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tables = validate(settings)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    label = f"{args.planned}_{args.forced}"
    for name, table in tables.items():
        table.to_csv(OUTPUT / f"{name}_{label}.csv")
    pd.set_option("display.width", 200)
    print(f"Planned {args.planned}, forced {args.forced}; tables in {OUTPUT.relative_to(ROOT)}")
    print("\nStation availability, mean MW per month (modelled = Tamil Nadu units + export schedule):")
    print(tables["station_monthly_availability"].round(2).to_string())
    generation = tables["monthly_generation"]
    print("\nNuclear generation, GWh (must-run: modelled = available energy):")
    print(generation.round(0).to_string())
    totals = generation.sum()
    print(
        f"\nYear: modelled {totals.modelled_net_gwh:,.0f} GWh net, {totals.modelled_gross_gwh:,.0f} GWh gross; "
        f"NITI monthly {totals.niti_monthly_gwh:,.0f}, NITI daily {totals.niti_daily_gwh:,.0f}, "
        f"declared {totals.declared_gwh:,.0f} GWh"
    )
    print("\nDemonstrated capability (validation only):")
    print(tables["unit_capability"][["component", "clean_days", "median", "best_day"]].to_string(index=False))


if __name__ == "__main__":
    main()
