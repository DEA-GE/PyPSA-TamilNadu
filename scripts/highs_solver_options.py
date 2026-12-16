"""Shared HiGHS parallelism settings for all optimization entry points."""

from __future__ import annotations

import os


def reset_highs_global_scheduler() -> None:
    """Release HiGHS' process-wide thread scheduler before a new solve.

    HiGHS fixes its global scheduler to the thread count of the first solve in
    a Python process. Without a reset, changing ``SOLVER_THREADS`` in a
    notebook kernel makes the next solve return ``Not Set``.  These workflows
    do not run simultaneous solves in one process, so a forced reset is safe.
    """
    import highspy

    highspy.Highs.resetGlobalScheduler(True)


def hipo_unavailable_reason() -> str | None:
    """Return why HiPO cannot be used in this process, or None if it can.

    The PyPI highspy wheels do not include HiPO, and HiGHS refuses
    ``solver="hipo"`` with only a log warning, which linopy does not turn into
    an error: the solve would silently fall back to HiGHS' default method.
    TZ-HiGHS (``tz-highspy[extras]``, installed as ``highspy``) includes it.

    On Windows an outdated C++ runtime also rules it out: HiPO's library loads
    MSVCP140.dll by name and crashes the process (access violation) on the
    2020 copy that pyarrow ships, which is the one in use when pandas was
    imported before highspy. ``run_model.py`` imports highspy first.
    """
    import highspy

    probe = highspy.Highs()
    probe.setOptionValue("output_flag", False)
    if probe.setOptionValue("solver", "hipo") != highspy.HighsStatus.kOk:
        return (
            "the installed highspy has no HiPO; it needs a HiGHS build with HiPO, "
            "such as TZ-HiGHS (see docs/07-running-the-model.md, TZ-HiGHS environment)"
        )
    runtime = _loaded_cpp_runtime()
    if runtime is not None and runtime[1] < _HIPO_MIN_CPP_RUNTIME:
        return (
            f"HiPO would crash on the C++ runtime {runtime[0]} "
            f"(version {'.'.join(map(str, runtime[1]))}, older than "
            f"{'.'.join(map(str, _HIPO_MIN_CPP_RUNTIME))}); import highspy before pandas "
            "or pyarrow, as scripts/run_model.py does"
        )
    return None


def require_hipo() -> None:
    """Fail unless HiPO can be used in this process (explicit ``hipo``)."""
    reason = hipo_unavailable_reason()
    if reason is not None:
        raise RuntimeError(f"solver.lp_method: hipo cannot be used: {reason}")


# HiPO is optional: a run switches it on with solver.lp_method: hipo. The
# switch is an environment variable, so that the process pools of daily and
# monthly runs (spawned processes) inherit it.
HIPO_ENV = "PYPSA_TN_SOLVER_HIPO"


def set_hipo(enabled: bool) -> None:
    """Switch HiPO on or off for this process and the processes it starts."""
    os.environ[HIPO_ENV] = "1" if enabled else "0"


def hipo_selected() -> bool:
    """Whether the current run asked for HiPO (``set_hipo``); off by default."""
    return os.environ.get(HIPO_ENV) == "1"


# The TZ-HiGHS 1.0.0 Windows wheels bundle MSVCP140 14.40; Microsoft's C++
# runtime is backward compatible only, so HiPO needs at least that version.
_HIPO_MIN_CPP_RUNTIME = (14, 40)


def _loaded_cpp_runtime() -> tuple[str, tuple[int, int]] | None:
    """Return the path and major.minor version of the process' MSVCP140.dll.

    None off Windows, when it is not loaded, or when its version is unreadable.
    """
    import sys

    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    module = kernel32.GetModuleHandleW("msvcp140.dll")
    if not module:
        return None
    path = ctypes.create_unicode_buffer(32_768)
    kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    if not kernel32.GetModuleFileNameW(module, path, len(path)):
        return None

    version = ctypes.WinDLL("version")
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, wintypes.LPDWORD]
    version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    version.VerQueryValueW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)
    ]
    size = version.GetFileVersionInfoSizeW(path.value, None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path.value, 0, size, data):
        return None
    info, length = ctypes.c_void_p(), wintypes.UINT()
    if not version.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(length)):
        return None
    # VS_FIXEDFILEINFO: signature, struct version, then dwFileVersionMS.
    file_version_ms = ctypes.cast(info, ctypes.POINTER(wintypes.DWORD))[2]
    return path.value, (file_version_ms >> 16, file_version_ms & 0xFFFF)


# Per-attempt rolling-window time limits, by unit-commitment mode. Measured
# solve times (FY2025-26 model, Nov 2026): none ~3-8 s (simplex); relaxed
# with coal-only commitment ~70 s per week (interior point; the parallel dual
# simplex fallback ~210-230 s); full is a MIP and keeps its existing limit
# with gap-based acceptance. 700 s is ~10x a normal relaxed week, so a
# stalled interior-point solve falls back to the simplex within ~12 minutes.
# full: 1,800 s. A shorter limit saves little: in the tn_practice and offshore year runs
# (HiGHS logs, December 2026) 600 s left 15 and 24 of 53 weeks above a 1% gap, 1,200 s
# 8 and 9, 1,500 s 4 and 5, 1,800 s 2 and 3, for 0.6-3.5 h less solve time.
DEFAULT_ROLLING_TIME_LIMIT_SECONDS = {"none": 300.0, "relaxed": 700.0, "full": 1800.0}


def default_lp_solver(unit_commitment: str, use_hipo: bool | None = None) -> str:
    """Return the LP algorithm used for a unit-commitment mode.

    Relaxed unit commitment produces large LPs (~400k rows per week after
    presolve) on which HiGHS' interior-point solver with crossover was 3.9x
    faster than the parallel dual simplex with an identical objective. No-UC
    weeks are small and solve fastest with the dual simplex (2.8 s; IPX and
    HiPO about 5 s). With HiPO switched on (``use_hipo``; None: the run's
    ``hipo_selected``) every LP uses HiPO: on the relaxed week-1 LP it was
    2.4x faster than IPX (21 s against 52 s, Dec 2026).
    """
    if use_hipo is None:
        use_hipo = hipo_selected()
    if use_hipo:
        return "hipo"
    return "ipm" if unit_commitment == "relaxed" else "simplex"


# HiPO's own choice of Newton system (normal equations) stalled at a 2e-5 gap
# on the relaxed week-1 LP and restarted with IPX (39 s); the augmented system
# converged alone (21 s; IPX 52 s), Dec 2026.
_HIPO_OPTIONS = {"hipo_system": "augmented"}
# The normal equations suit the annual capacity-expansion LP once its
# capacities are split by week (capacity_periods): HiPO reached a 3e-6 gap in
# 16 min there, where the augmented system stalled at 4e-3 (Dec 2026).
HIPO_SYSTEMS = {"augmented", "normaleq", "choose"}


def highs_solver_options(
    unit_commitment: str,
    mip_rel_gap: float | None,
    threads: int,
    simplex_strategy: int | None = None,
    lp_solver: str | None = None,
    crossover: bool = True,
    ipm_optimality_tolerance: float | None = None,
    use_hipo: bool | None = None,
    hipo_system: str | None = None,
) -> dict[str, object]:
    """Return explicit, formulation-appropriate HiGHS options.

    HiGHS recommends no more than eight threads for most memory-bound solves.
    Full unit commitment uses parallel MIP tree search. Relaxed unit
    commitment uses the IPX interior-point solver with crossover (basic
    solution and duals). No-UC uses the parallel PAMI dual simplex.

    HiPO is optional (``use_hipo``; None: the run's ``hipo_selected``). When
    on, every LP is solved by HiPO with crossover, and a MIP uses it for its
    root LP and analytic centre (the tree's node LPs stay on the dual
    simplex, which can warm-start). HiPO needs a HiGHS build that includes
    it; ``require_hipo`` stops the run otherwise.

    ``lp_solver`` ("ipm", "hipo" or "simplex") overrides the LP choice; "ipm"
    is HiGHS' IPX interior point, passed to HiGHS as ``solver="ipx"``
    (HiGHS' own ``"ipm"`` starts HiPO where the build includes it). An explicit ``simplex_strategy`` implies
    the simplex and, for full unit commitment, no HiPO.
    ``crossover=False`` stops the interior-point solver at its interior
    solution (no basis; faster on very large LPs, with duals of
    interior-point accuracy). ``ipm_optimality_tolerance`` overrides HiGHS'
    relative-gap stopping tolerance of the interior-point solver (default
    1e-8). ``hipo_system`` ("augmented", "normaleq" or "choose") overrides
    HiPO's Newton system for an LP (default augmented).
    """
    if isinstance(threads, bool) or not isinstance(threads, int) or threads < 1:
        raise ValueError("solver_threads must be a positive integer")
    if hipo_system is not None and hipo_system not in HIPO_SYSTEMS:
        raise ValueError(f"hipo_system must be one of {sorted(HIPO_SYSTEMS)}, not {hipo_system!r}")
    if threads > 8:
        raise ValueError(
            "solver_threads must not exceed 8; HiGHS parallelism is normally "
            "memory-bandwidth-bound and simplex concurrency is capped at 8"
        )
    if unit_commitment not in {"full", "relaxed", "none"}:
        raise ValueError(f"Unknown unit-commitment mode: {unit_commitment!r}")
    if simplex_strategy is not None and (
        isinstance(simplex_strategy, bool)
        or not isinstance(simplex_strategy, int)
        or simplex_strategy not in range(5)
    ):
        raise ValueError("simplex_strategy must be an integer from 0 to 4")

    options: dict[str, object] = {
        "log_to_console": False,
        "threads": threads,
        "parallel": "on" if threads > 1 else "off",
    }
    if unit_commitment == "full":
        if mip_rel_gap is not None:
            options["mip_rel_gap"] = mip_rel_gap
        if simplex_strategy is not None:
            options["simplex_strategy"] = simplex_strategy
        elif use_hipo or (use_hipo is None and hipo_selected()):
            require_hipo()
            options.update({"mip_lp_solver": "hipo", "mip_ipm_solver": "hipo", **_HIPO_OPTIONS})
    else:
        if lp_solver is None:
            lp_solver = (
                "simplex" if simplex_strategy is not None
                else default_lp_solver(unit_commitment, use_hipo)
            )
        if lp_solver not in {"ipm", "hipo", "simplex"}:
            raise ValueError(f"lp_solver must be 'ipm', 'hipo' or 'simplex', not {lp_solver!r}")
        if lp_solver in {"ipm", "hipo"}:
            # HiGHS' "ipm" means its default interior point, which is HiPO with
            # HiPO's own Newton system in builds that include HiPO (TZ-HiGHS
            # 1.16): every week of a December 2026 relaxed year run labelled IPX
            # ran HiPO (normal equations), at 2.3x the time of lp_method: hipo.
            # "ipx" asks for IPX in every build.
            options.update({
                "solver": "ipx" if lp_solver == "ipm" else lp_solver,
                "run_crossover": "on" if crossover else "off",
            })
            if lp_solver == "hipo":
                require_hipo()
                options.update(_HIPO_OPTIONS)
                if hipo_system is not None:
                    options["hipo_system"] = hipo_system
            if ipm_optimality_tolerance is not None:
                options["ipm_optimality_tolerance"] = ipm_optimality_tolerance
        else:
            options.update(
                {
                    "solver": "simplex",
                    "simplex_strategy": (
                        simplex_strategy if simplex_strategy is not None
                        else 3 if threads > 1 else 1
                    ),
                    "simplex_max_concurrency": threads,
                }
            )
    return options


# HiGHS' default random_seed is 0. A different seed changes pivoting and
# task-scheduling choices, so a retry does not follow the same solver path.
RETRY_RANDOM_SEED = 1
# Termination conditions that a different solver path cannot change.
NON_RETRYABLE_CONDITIONS = {"infeasible", "infeasible_or_unbounded", "unbounded"}


def solve_attempts(
    unit_commitment: str,
    mip_rel_gap: float | None,
    threads: int,
    simplex_strategy: int | None,
    time_limit: float | None,
) -> list[tuple[str, dict[str, object]]]:
    """Return the ordered solver settings to try for one optimization.

    Interior-point runs (relaxed unit commitment with IPX, or any LP with
    HiPO switched on):
    1. Interior point with crossover.
    2. The dual simplex (parallel when threads > 1): a different algorithm,
       so it cannot repeat the first attempt's failure.

    Simplex and MIP runs:
    1. The configured settings.
    2. The same settings with a different random seed. A parallel solve that
       stalls (for example, a scheduler deadlock that makes no iterations
       before the time limit) usually completes on a different path. A MIP
       whose root LP was solved by HiPO retries without HiPO.
    3. The serial solver, only when the configured run is parallel; without
       HiPO as well.

    Retries need a finite time limit; without one a stalled solve never
    returns, so only the configured attempt is listed.
    """
    configured = highs_solver_options(unit_commitment, mip_rel_gap, threads, simplex_strategy)
    if time_limit is None:
        return [("configured", configured)]
    configured["time_limit"] = time_limit
    if configured.get("solver") in {"ipx", "hipo"}:
        simplex = highs_solver_options(unit_commitment, mip_rel_gap, threads, lp_solver="simplex")
        simplex["time_limit"] = time_limit
        return [
            ("interior point" if configured["solver"] == "ipx" else "HiPO interior point", configured),
            ("parallel dual simplex" if threads > 1 else "dual simplex", simplex),
        ]
    with_hipo = configured.get("mip_lp_solver") == "hipo"
    retry = (
        {**highs_solver_options(unit_commitment, mip_rel_gap, threads, simplex_strategy, use_hipo=False),
         "time_limit": time_limit}
        if with_hipo else configured
    )
    attempts = [
        ("configured", configured),
        (
            "configured without HiPO, new random seed" if with_hipo else "configured with new random seed",
            {**retry, "random_seed": RETRY_RANDOM_SEED},
        ),
    ]
    if threads > 1:
        serial = highs_solver_options(
            unit_commitment, mip_rel_gap, 1, use_hipo=False if with_hipo else None
        )
        serial["time_limit"] = time_limit
        attempts.append(("serial", serial))
    return attempts
