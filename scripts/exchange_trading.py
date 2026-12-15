"""Price-responsive power-exchange trading of Tamil Nadu.

The interstate schedule built into the network is fixed: loads at the
external gateway buses deliver Tamil Nadu's metered net import every hour,
and that import includes the state's power-exchange trades (day-ahead, green
day-ahead, high-price day-ahead and real-time). With this module enabled the
exchange part becomes a decision of the model, taken against the exchange
price, while the contracted part (long-term, GNA, T-GNA, REMC) stays fixed:

- an ``IEX`` market bus is connected to every gateway bus that carries
  interstate loads by one-way buy and sell links, so traded power reaches
  Tamil Nadu over the existing interstate links with their capacity and 3%
  loss;
- the per-MWh short-term transmission charge (``access_charge_inr_per_mwh``,
  TNERC's FY2025-26 short-term open-access charge by default) is charged on
  the market links, on purchases and on sales. The interstate links lose
  their per-MWh charge: contracted flows pay transmission charges per MW of
  capacity, so a MWh more or less of contracted flow costs nothing at the
  margin (with the charge on every interstate MWh, reselling a contracted
  import at the gateway would appear to save it);
- fixed loads at the gateway buses equal to the observed exchange trades
  take them out of the fixed schedule (imports split by the build's import
  gateway shares, exports by its export shares); with no trading the
  state's net import falls by exactly the observed exchange trades;
- import steps (generators at the market bus) sell to Tamil Nadu at the
  hourly exchange price plus a step adder, and export steps (generators with
  negative output) buy from it at the price minus the adder. The default is
  one step with no adder: Tamil Nadu trades as a price taker, and the only
  frictions are the transmission charge and the interstate loss. Optional
  further steps with non-decreasing adders form a convex merit-order curve,
  so the problem stays a linear programme.

Three trade limits are available (``limit``): ``headroom`` leaves the volume
to the steps and to the interconnector capacity not used by the fixed flows;
``observed`` caps each hour's imports and exports at the observed exchange
imports and exports, filled step by step; ``weekly_max`` caps each hour's
imports and exports at the largest hourly import and export observed in its
calendar week (Monday to Sunday), so the exchange price decides in which hours
of the week the state trades, up to volumes it actually traded that week.

``volume_cap`` adds a cap on the traded energy on top of the hourly limit:
``daily`` caps each day's purchases and sales at the state's observed
exchange purchases and sales of that day, ``weekly`` each week's. A weekly
cap covers a rolling window's committed days (Monday-to-Sunday weeks in other
solves); a look-ahead day gets its own day's volume. The price then decides
when in the day or week the state trades, but not how much more it trades
than it did. The caps are added to each solve by
:func:`add_exchange_volume_caps`.

``export_buffer`` lists generator carriers (e.g. ``[offshore_wind]``) whose
available output is added to the sale limits: each hour's sale cap
(``observed`` or ``weekly_max``) rises by the carriers' available MW of that
hour, and a ``volume_cap`` by their available energy of the period. Sales
above the observed volumes are then possible up to what a new plant could
produce, at the same exchange price less the access charge. It is meant for
scenario plants (an offshore wind farm) that the observed trades cannot
contain; with ``limit: headroom`` and no volume cap there is no limit to
raise. The carriers' generators must be in the network when trading is
applied (scenario technologies are).

The network must use the metered interchange basis (the default build): the
transaction-only basis does not contain the exchange trades.

Bilateral purchases (``bilateral``): Tamil Nadu's short-term bilateral
imports (T-GNA in SRPC's composite schedule, ``bilateral_trades``) are part
of the fixed schedule, so their contract price never sets a price in the
model. ``dispatchable`` takes the observed bilateral imports in the hours
``bilateral_hours`` (default 18-24 h, the evening block of Tamil Nadu's
short-term tenders) out of the fixed schedule the same way, and adds a
``Bilateral`` bus with one-way buy links (the same access charge and gateway
shares as exchange purchases) and a supply up to the observed MW of each
hour, at the month's contract price (``bilateral_price``, column
``bilateral_price_column``: CERC's monthly sale price of peak-hour contracts
through traders, all India, by default). The model then buys that power only
when it needs it at that price.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import pypsa
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
MARKET_BUS = "IEX"
REVERSAL_PREFIX = "interstate_exchange_observed_trades_"
IMPORT_CARRIER = "exchange_import"
EXPORT_CARRIER = "exchange_export"
LINK_CARRIER = "exchange_access"
GATEWAY_SPLIT_KEY = "exchange_gateway_split"
LIMIT_CHOICES = ("headroom", "observed", "weekly_max")
VOLUME_CAP_CHOICES = ("none", "daily", "weekly")
VOLUME_CAP_META = "exchange_volume_cap"
TRADE_COLUMNS = {"import": "exchange_import_mw", "export": "exchange_export_mw"}
BILATERAL_CHOICES = ("fixed", "dispatchable")
BILATERAL_BUS = "Bilateral"
BILATERAL_CARRIER = "bilateral_import"
BILATERAL_REVERSAL_PREFIX = "interstate_bilateral_observed_purchases_"
BILATERAL_DEFAULTS = {
    "bilateral": "fixed",
    "bilateral_trades": "data/model_inputs/tn_bilateral_trades_FY2025_26.csv",
    "bilateral_hours": [18, 24],
    "bilateral_price": "data/source/cerc_short_term_market_fy2025_26/cerc_short_term_market_monthly_fy2025_26.csv",
    "bilateral_price_column": "trader_peak",
}
SECTION_KEYS = {
    "enabled", "limit", "price", "trades", "gateway_shares", "access_charge_inr_per_mwh",
    "import_steps", "export_steps", "volume_cap", "export_buffer", *BILATERAL_DEFAULTS,
}
EXPORT_BUFFER_KEY = "exchange_export_buffer"


class ExchangeTradingError(ValueError):
    """Invalid exchange-trading settings or inputs."""


@dataclass
class ExchangeTradingResult:
    gateways: pd.DataFrame
    steps: pd.DataFrame
    notes: list[str]


def _resolve(path: str | Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else ROOT / path


def _validate_steps(name: str, steps: Any) -> list[tuple[float, float]]:
    if not isinstance(steps, (list, tuple)) or not steps:
        raise ExchangeTradingError(f"exchange_trading.{name} must be a non-empty list of [MW, INR/MWh] pairs")
    parsed = []
    for step in steps:
        if not isinstance(step, (list, tuple)) or len(step) != 2:
            raise ExchangeTradingError(f"exchange_trading.{name}: each step is [MW, INR/MWh adder], got {step!r}")
        size, adder = (float(value) for value in step)
        if not size > 0:
            raise ExchangeTradingError(f"exchange_trading.{name}: step sizes must be positive")
        if adder < 0:
            raise ExchangeTradingError(f"exchange_trading.{name}: adders must be non-negative")
        parsed.append((size, adder))
    adders = [adder for _, adder in parsed]
    if any(later < earlier for earlier, later in zip(adders, adders[1:])):
        raise ExchangeTradingError(
            f"exchange_trading.{name}: adders must not decrease (a convex merit order keeps the problem linear)"
        )
    return parsed


def validate_section(section: Mapping[str, Any]) -> dict[str, Any]:
    """Check and normalise the ``exchange_trading`` config section."""
    unknown = set(section) - SECTION_KEYS
    if unknown:
        raise ExchangeTradingError(f"exchange_trading: unknown keys {sorted(unknown)}")
    settings = dict(section)
    if not isinstance(settings.get("enabled"), bool):
        raise ExchangeTradingError("exchange_trading.enabled must be true or false")
    limit = str(settings.get("limit")).strip().lower()
    if limit not in LIMIT_CHOICES:
        raise ExchangeTradingError(f"exchange_trading.limit must be one of {list(LIMIT_CHOICES)}, got {settings.get('limit')!r}")
    settings["limit"] = limit
    volume_cap = str(settings.get("volume_cap", "none")).strip().lower()
    if volume_cap not in VOLUME_CAP_CHOICES:
        raise ExchangeTradingError(
            f"exchange_trading.volume_cap must be one of {list(VOLUME_CAP_CHOICES)}, got {settings.get('volume_cap')!r}"
        )
    settings["volume_cap"] = volume_cap
    for key in ("price", "trades", "gateway_shares"):
        if not settings.get(key):
            raise ExchangeTradingError(f"exchange_trading.{key} must name a CSV file")
        settings[key] = str(settings[key])
    charge = settings.get("access_charge_inr_per_mwh")
    if isinstance(charge, bool) or not isinstance(charge, (int, float)) or charge < 0:
        raise ExchangeTradingError("exchange_trading.access_charge_inr_per_mwh must be a non-negative number")
    settings["access_charge_inr_per_mwh"] = float(charge)
    buffer = settings.get("export_buffer") or []
    if not isinstance(buffer, (list, tuple)) or not all(isinstance(c, str) and c.strip() for c in buffer):
        raise ExchangeTradingError("exchange_trading.export_buffer must be a list of generator carriers")
    settings["export_buffer"] = [c.strip() for c in buffer]
    settings["import_steps"] = _validate_steps("import_steps", settings.get("import_steps"))
    settings["export_steps"] = _validate_steps("export_steps", settings.get("export_steps"))
    settings = {**BILATERAL_DEFAULTS, **settings}
    settings["bilateral"] = str(settings["bilateral"]).strip().lower()
    if settings["bilateral"] not in BILATERAL_CHOICES:
        raise ExchangeTradingError(f"exchange_trading.bilateral must be one of {list(BILATERAL_CHOICES)}")
    hours = settings["bilateral_hours"]
    if (not isinstance(hours, (list, tuple)) or len(hours) != 2
            or not all(isinstance(h, int) and not isinstance(h, bool) for h in hours)
            or not 0 <= hours[0] < hours[1] <= 24):
        raise ExchangeTradingError("exchange_trading.bilateral_hours must be [start, end] hours, 0 <= start < end <= 24")
    settings["bilateral_hours"] = [int(h) for h in hours]
    for key in ("bilateral_trades", "bilateral_price", "bilateral_price_column"):
        if not settings.get(key):
            raise ExchangeTradingError(f"exchange_trading.{key} must be set")
        settings[key] = str(settings[key])
    return settings


def read_bilateral(settings: Mapping[str, Any], snapshots: pd.DatetimeIndex) -> pd.DataFrame:
    """Observed bilateral imports in the bilateral hours (MW) and their monthly contract price (INR/MWh)."""
    frame = pd.read_csv(_resolve(settings["bilateral_trades"]), parse_dates=["snapshot"], index_col="snapshot")
    if "bilateral_import_mw" not in frame:
        raise ExchangeTradingError(f"{settings['bilateral_trades']}: no bilateral_import_mw column")
    volume = frame["bilateral_import_mw"].reindex(snapshots)
    if volume.isna().any():
        raise ExchangeTradingError(f"{settings['bilateral_trades']}: no trades for {int(volume.isna().sum())} snapshot(s)")
    start, end = settings["bilateral_hours"]
    hour = pd.DatetimeIndex(snapshots).hour
    volume = volume.where((hour >= start) & (hour < end), 0.0).astype(float)
    prices = pd.read_csv(_resolve(settings["bilateral_price"]), index_col="month")
    column = settings["bilateral_price_column"]
    if column not in prices:
        raise ExchangeTradingError(f"{settings['bilateral_price']}: no column {column!r}")
    price = prices[column].reindex(pd.DatetimeIndex(snapshots).strftime("%Y-%m"))
    if price.isna().any():
        raise ExchangeTradingError(f"{settings['bilateral_price']}: no {column} for {int(price.isna().sum())} snapshot(s)")
    return pd.DataFrame({"volume_mw": volume.to_numpy(), "price_inr_per_mwh": price.to_numpy(dtype=float)},
                        index=snapshots)


def read_price(path: str | Path, snapshots: pd.DatetimeIndex) -> pd.Series:
    """Hourly exchange price (INR/MWh) on the network snapshots."""
    frame = pd.read_csv(_resolve(path), parse_dates=["timestamp"], index_col="timestamp")
    if "price_inr_per_mwh" not in frame:
        raise ExchangeTradingError(f"{path}: no price_inr_per_mwh column")
    price = frame["price_inr_per_mwh"].reindex(snapshots)
    if price.isna().any():
        raise ExchangeTradingError(f"{path}: no price for {int(price.isna().sum())} snapshot(s)")
    return price.astype(float)


def read_trades(path: str | Path, snapshots: pd.DatetimeIndex) -> pd.DataFrame:
    """Observed hourly exchange imports and exports (MW) on the network snapshots."""
    frame = pd.read_csv(_resolve(path), parse_dates=["snapshot"], index_col="snapshot")
    columns = ["exchange_import_mw", "exchange_export_mw", "exchange_net_import_mw"]
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ExchangeTradingError(f"{path}: missing columns {sorted(missing)}")
    trades = frame[columns].reindex(snapshots)
    if trades.isna().any().any():
        raise ExchangeTradingError(f"{path}: no trades for {int(trades.isna().any(axis=1).sum())} snapshot(s)")
    return trades.astype(float)


def weekly_maximum(path: str | Path, snapshots: pd.DatetimeIndex) -> pd.DataFrame:
    """Largest observed hourly exchange import and export (MW) of each snapshot's week.

    Weeks run Monday to Sunday and their maxima come from the whole trades
    file, so a solve covering part of a week (a warm-up or look-ahead day, a
    rolling window) gets the same limit as a full-year solve.
    """
    frame = pd.read_csv(_resolve(path), parse_dates=["snapshot"], index_col="snapshot")
    columns = list(TRADE_COLUMNS.values())
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ExchangeTradingError(f"{path}: missing columns {sorted(missing)}")
    maximum = frame[columns].groupby(frame.index.to_period("W-SUN")).max()
    snapshots = pd.DatetimeIndex(snapshots)
    caps = maximum.reindex(snapshots.to_period("W-SUN"))
    caps.index = snapshots
    if caps.isna().any().any():
        raise ExchangeTradingError(f"{path}: no trades in the week of {int(caps.isna().any(axis=1).sum())} snapshot(s)")
    return caps.astype(float)


def daily_volume(path: str | Path) -> pd.DataFrame:
    """Observed exchange imports and exports per day (MWh), from the whole hourly trades file."""
    frame = pd.read_csv(_resolve(path), parse_dates=["snapshot"], index_col="snapshot")
    columns = list(TRADE_COLUMNS.values())
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ExchangeTradingError(f"{path}: missing columns {sorted(missing)}")
    return frame[columns].groupby(frame.index.normalize()).sum().astype(float)


def read_gateway_shares(path: str | Path, gateways: list[str]) -> pd.DataFrame:
    """Import and export allocation shares per gateway (columns import, export)."""
    frame = pd.read_csv(_resolve(path))
    missing = {"direction", "gateway", "allocation_share"} - set(frame.columns)
    if missing:
        raise ExchangeTradingError(f"{path}: missing columns {sorted(missing)}")
    shares = frame.pivot_table(index="gateway", columns="direction", values="allocation_share", aggfunc="sum")
    shares = shares.reindex(index=gateways, columns=["import", "export"]).fillna(0.0)
    for direction in ("import", "export"):
        total = shares[direction].sum()
        if not total > 0:
            raise ExchangeTradingError(f"{path}: no {direction} share on gateways {gateways}")
        shares[direction] /= total
    return shares


def gateway_buses(network: pypsa.Network) -> list[str]:
    """External buses that carry the fixed interstate loads."""
    loads = network.loads
    interstate = loads.index[
        loads.index.str.startswith("interstate_") & ~loads.index.str.startswith(REVERSAL_PREFIX)
    ]
    if not interstate.str.startswith("interstate_metered_correction_").any():
        raise ExchangeTradingError(
            "exchange_trading needs the metered interchange basis (interstate_metered_correction_* loads); "
            "the transaction-only schedule does not contain the exchange trades"
        )
    return sorted(loads.loc[interstate, "bus"].unique())


def export_buffer_mw(network: pypsa.Network, carriers: list[str]) -> pd.Series:
    """Hourly available MW of the generators of ``carriers`` (the export buffer)."""
    units = network.generators.index[network.generators.carrier.isin(carriers)]
    missing = sorted(set(carriers) - set(network.generators.carrier.loc[units]))
    if missing:
        raise ExchangeTradingError(
            f"exchange_trading.export_buffer: no generators of carrier(s) {missing} in the network"
        )
    p_max_pu = network.get_switchable_as_dense("Generator", "p_max_pu", inds=units)
    return (p_max_pu * network.generators.loc[units, "p_nom"]).sum(axis=1).reindex(network.snapshots).fillna(0.0)


def step_availability(cap: pd.Series, sizes: list[float]) -> tuple[pd.DataFrame, list[float]]:
    """Per-unit availability of each step when the hourly volume is capped at ``cap``.

    Steps fill in order; the last step is enlarged if needed to hold the
    largest hourly cap.
    """
    sizes = list(sizes)
    before = float(sum(sizes[:-1]))
    sizes[-1] = max(sizes[-1], float(cap.max()) - before)
    columns = {}
    start = 0.0
    for k, size in enumerate(sizes):
        columns[k] = ((cap - start).clip(lower=0.0, upper=size) / size).astype(float)
        start += size
    return pd.DataFrame(columns, index=cap.index), sizes


def apply_exchange_trading(
    network: pypsa.Network, settings: Mapping[str, Any] | None
) -> ExchangeTradingResult | None:
    """Add the market bus, trading steps and observed-trade reversal in place."""
    if not settings or not settings.get("enabled"):
        return None
    if MARKET_BUS in network.buses.index:
        raise ExchangeTradingError(f"The network already has a {MARKET_BUS} bus")
    snapshots = pd.DatetimeIndex(network.snapshots)
    price = read_price(settings["price"], snapshots)
    trades = read_trades(settings["trades"], snapshots)
    gateways = gateway_buses(network)

    links = network.links
    rating = links.p_nom * links.p_max_pu
    capacity = {bus: float(rating[links.bus0.eq(bus)].sum()) for bus in gateways}
    # The market links are not physical; sized to both directions of the
    # gateway's interstate links so that only those can bind.
    access = {bus: capacity[bus] + float(rating[links.bus1.eq(bus)].sum()) for bus in gateways}
    if not all(value > 0 for value in capacity.values()):
        raise ExchangeTradingError(f"Gateway without interstate link capacity: {capacity}")
    interstate = links.index[links.bus0.isin(gateways) | links.bus1.isin(gateways)]
    shares = read_gateway_shares(settings["gateway_shares"], gateways)
    charge = settings["access_charge_inr_per_mwh"]

    # Contracted flows pay capacity-based transmission charges: no per-MWh
    # charge on the interstate links; the short-term charge moves to trades.
    network.links.loc[interstate, "marginal_cost"] = 0.0
    for carrier, nice in ((IMPORT_CARRIER, "exchange import"), (EXPORT_CARRIER, "exchange export"),
                          (LINK_CARRIER, "exchange access")):
        if carrier not in network.carriers.index:
            network.add("Carrier", carrier, nice_name=nice)
    xy = network.buses.loc[gateways, ["x", "y"]].mean()
    extra = {"kind": "power exchange"} if "kind" in network.buses else {}
    network.add("Bus", MARKET_BUS, carrier="AC", x=float(xy.x), y=float(xy.y), **extra)
    for bus in gateways:
        # One-way links so the charge applies to purchases and to sales; a
        # charge on a bidirectional link would become a revenue for reverse flow.
        network.add("Link", f"{MARKET_BUS} buy via {bus}", bus0=MARKET_BUS, bus1=bus, carrier=LINK_CARRIER,
                    p_nom=access[bus], efficiency=1.0, marginal_cost=charge)
        network.add("Link", f"{MARKET_BUS} sell via {bus}", bus0=bus, bus1=MARKET_BUS, carrier=LINK_CARRIER,
                    p_nom=access[bus], efficiency=1.0, marginal_cost=charge)
        reversal = (trades["exchange_import_mw"] * shares.at[bus, "import"]
                    - trades["exchange_export_mw"] * shares.at[bus, "export"])
        network.add("Load", f"{REVERSAL_PREFIX}{bus.lower().replace(' ', '_')}", bus=bus,
                    carrier="electricity", p_set=reversal)

    # The gateway shares of the market links, for a solve that keeps the
    # exchange from carrying power between neighbours
    # (interstate.pass_through: blocked, scripts/interstate_drawal_limit.py).
    split = {
        "buy": {f"{MARKET_BUS} buy via {bus}": float(shares.at[bus, "import"]) for bus in gateways},
        "sell": {f"{MARKET_BUS} sell via {bus}": float(shares.at[bus, "export"]) for bus in gateways},
    }
    bilateral_notes = []
    if settings.get("bilateral", "fixed") == "dispatchable":
        bilateral = read_bilateral(settings, snapshots)
        if BILATERAL_BUS in network.buses.index:
            raise ExchangeTradingError(f"The network already has a {BILATERAL_BUS} bus")
        if BILATERAL_CARRIER not in network.carriers.index:
            network.add("Carrier", BILATERAL_CARRIER, nice_name="bilateral import")
        extra = {"kind": "bilateral contracts"} if "kind" in network.buses else {}
        network.add("Bus", BILATERAL_BUS, carrier="AC", x=float(xy.x), y=float(xy.y), **extra)
        for bus in gateways:
            network.add("Link", f"{BILATERAL_BUS} buy via {bus}", bus0=BILATERAL_BUS, bus1=bus, carrier=LINK_CARRIER,
                        p_nom=access[bus], efficiency=1.0, marginal_cost=charge)
            network.add("Load", f"{BILATERAL_REVERSAL_PREFIX}{bus.lower().replace(' ', '_')}", bus=bus,
                        carrier="electricity", p_set=bilateral.volume_mw * shares.at[bus, "import"])
        size = max(float(bilateral.volume_mw.max()), 1.0)
        network.add("Generator", BILATERAL_CARRIER, bus=BILATERAL_BUS, carrier=BILATERAL_CARRIER, p_nom=size,
                    committable=False, p_max_pu=bilateral.volume_mw / size, p_min_pu=0.0,
                    marginal_cost=bilateral.price_inr_per_mwh)
        split["bilateral_buy"] = {f"{BILATERAL_BUS} buy via {bus}": float(shares.at[bus, "import"]) for bus in gateways}
        start, end = settings["bilateral_hours"]
        active = bilateral.volume_mw.gt(0)
        bilateral_notes.append(
            f"bilateral purchases {start:02d}-{end:02d} h dispatchable: {bilateral.volume_mw.sum() / 1e6:.2f} TWh "
            f"taken out of the fixed schedule, up to the observed MW at {settings['bilateral_price_column']} "
            f"{bilateral.price_inr_per_mwh[active].min():,.0f}-{bilateral.price_inr_per_mwh[active].max():,.0f} INR/MWh."
        )
    network.meta = {**(network.meta or {}), GATEWAY_SPLIT_KEY: split}
    limit = settings["limit"]
    caps = None
    if limit == "observed":
        caps = trades[list(TRADE_COLUMNS.values())].copy()
    elif limit == "weekly_max":
        caps = weekly_maximum(settings["trades"], snapshots)
    buffer_carriers = list(settings.get("export_buffer") or [])
    buffer = export_buffer_mw(network, buffer_carriers) if buffer_carriers else None
    buffer_notes = []
    if buffer is not None:
        network.meta = {**network.meta, EXPORT_BUFFER_KEY: buffer_carriers}
        if caps is not None:
            caps["exchange_export_mw"] = caps["exchange_export_mw"] + buffer
        raised = [part for part, on in (("hourly sale cap", caps is not None),
                                        ("sale volume cap", settings.get("volume_cap", "none") != "none")) if on]
        buffer_notes.append(
            f"export buffer ({', '.join(buffer_carriers)}): {buffer.mean():,.0f} MW on average, "
            f"{buffer.sum() / 1e6:.2f} TWh, added to the "
            + (" and ".join(raised) if raised else "sales, which have no cap to raise (limit headroom)") + "."
        )
    rows = []
    for direction, steps, carrier in (
        ("import", settings["import_steps"], IMPORT_CARRIER),
        ("export", settings["export_steps"], EXPORT_CARRIER),
    ):
        sizes = [size for size, _ in steps]
        availability = None
        if caps is not None:
            availability, sizes = step_availability(caps[TRADE_COLUMNS[direction]], sizes)
        sign = 1.0 if direction == "import" else -1.0
        for k, ((_, adder), size) in enumerate(zip(steps, sizes)):
            name = f"{carrier}_{k + 1}"
            pu = availability[k] if availability is not None else pd.Series(1.0, index=snapshots)
            kwargs = dict(p_max_pu=pu, p_min_pu=0.0) if direction == "import" else dict(p_max_pu=0.0, p_min_pu=-pu)
            network.add("Generator", name, bus=MARKET_BUS, carrier=carrier, p_nom=size, committable=False,
                        marginal_cost=price + sign * adder, **kwargs)
            rows.append({"generator": name, "direction": direction, "step": k + 1, "size_mw": size,
                         "adder_inr_per_mwh": adder})
    gateway_table = pd.DataFrame({
        "bus": gateways, "interstate_capacity_mw": [capacity[b] for b in gateways],
        "import_share": shares["import"].to_numpy(), "export_share": shares["export"].to_numpy(),
    })
    notes = [
        f"{limit} limit, access charge {charge:,.2f} INR/MWh on trades;",
        f"observed exchange trades taken out of the fixed schedule: {trades.exchange_import_mw.sum() / 1e6:.2f} TWh "
        f"imports, {trades.exchange_export_mw.sum() / 1e6:.2f} TWh exports over the network's snapshots.",
    ]
    volume_cap = settings.get("volume_cap", "none")
    if volume_cap != "none":
        volume = daily_volume(settings["trades"])
        if buffer is not None:
            extra = buffer.groupby(pd.DatetimeIndex(buffer.index).normalize()).sum()
            volume["exchange_export_mw"] = volume["exchange_export_mw"].add(extra, fill_value=0.0)
        network.meta = {**network.meta, VOLUME_CAP_META: {
            "period": volume_cap,
            "units": {
                direction: [row["generator"] for row in rows if row["direction"] == direction]
                for direction in TRADE_COLUMNS
            },
            "daily_mwh": {
                direction: {f"{day:%Y-%m-%d}": float(value) for day, value in volume[column].items()}
                for direction, column in TRADE_COLUMNS.items()
            },
        }}
        notes.append(
            f"{volume_cap} volume cap: traded energy per {'day' if volume_cap == 'daily' else 'week'} "
            "at most the observed exchange imports and exports of that period."
        )
    if limit == "weekly_max":
        notes.append(
            f"weekly maximum limit: imports up to {caps.exchange_import_mw.mean():,.0f} MW and exports up to "
            f"{caps.exchange_export_mw.mean():,.0f} MW on average (observed hourly means "
            f"{trades.exchange_import_mw.mean():,.0f} and {trades.exchange_export_mw.mean():,.0f} MW)."
        )
    notes.extend(buffer_notes)
    notes.extend(bilateral_notes)
    return ExchangeTradingResult(gateways=gateway_table, steps=pd.DataFrame(rows), notes=notes)


def add_exchange_volume_caps(
    network: pypsa.Network,
    snapshots: pd.DatetimeIndex,
    periods: list[pd.DatetimeIndex] | None = None,
) -> None:
    """extra_functionality hook: traded energy per day or week at most the observed volume.

    ``daily``: one cap per calendar day. ``weekly``: one cap per entry of
    ``periods`` (a rolling window's committed days), by default each
    Monday-to-Sunday week of ``snapshots``; solved hours outside ``periods``
    (the look-ahead day) get one cap per day. Each cap is the observed
    volume of the period's days, prorated by the share of each day solved.
    """
    spec = (network.meta or {}).get(VOLUME_CAP_META)
    if not spec:
        return
    snapshots = pd.DatetimeIndex(snapshots)
    model = network.model
    dispatch = model["Generator-p"]
    dimension = next(d for d in dispatch.dims if d != "snapshot")
    weights = network.snapshot_weightings.generators.reindex(snapshots).astype(float)
    days = snapshots.normalize()
    if spec["period"] == "daily":
        groups = [snapshots[days == day] for day in days.unique()]
    else:
        if periods is None:
            monday = days - pd.to_timedelta(snapshots.dayofweek, unit="D")
            groups = [snapshots[monday == week] for week in monday.unique()]
        else:
            groups = [snapshots.intersection(pd.DatetimeIndex(period)) for period in periods]
            covered = pd.DatetimeIndex([]).append(groups) if groups else pd.DatetimeIndex([])
            rest = snapshots.difference(covered)
            groups += [rest[rest.normalize() == day] for day in rest.normalize().unique()]
    for direction, column in TRADE_COLUMNS.items():
        units = [unit for unit in spec["units"][direction] if unit in network.generators.index]
        if not units:
            continue
        daily = pd.Series(spec["daily_mwh"][direction], dtype=float)
        daily.index = pd.to_datetime(daily.index)
        sign = 1.0 if direction == "import" else -1.0
        for group in groups:
            if not len(group):
                continue
            hours = weights.reindex(group)
            day_hours = hours.groupby(group.normalize()).sum()
            if daily.reindex(day_hours.index).isna().any():
                raise ExchangeTradingError(f"No observed exchange {direction}s for some days of {group[0]:%Y-%m-%d}")
            observed = float((daily.reindex(day_hours.index) * day_hours / 24.0).sum())
            weight = xr.DataArray(hours.to_numpy(), dims="snapshot", coords={"snapshot": group})
            energy = (dispatch.sel({dimension: units, "snapshot": group}) * weight).sum() * sign
            model.add_constraints(energy <= observed, name=f"ExchangeVolume-{direction}-{group[0]:%Y%m%d%H}")
