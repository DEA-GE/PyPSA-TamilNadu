"""Shared HiGHS parallelism settings for all optimization entry points."""

from __future__ import annotations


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


_HIPO_AVAILABLE: bool | None = None


def hipo_available() -> bool:
    """Whether the defaults use HiPO: checked once per process.

    HiPO is the default interior point wherever this process can run it
    (TZ-HiGHS installed, current C++ runtime loaded); otherwise the defaults
    stay on IPX and the simplex, with a warning when HiPO is installed but
    unusable, since that is an import-order mistake rather than a choice.
    """
    global _HIPO_AVAILABLE
    if _HIPO_AVAILABLE is None:
        reason = hipo_unavailable_reason()
        _HIPO_AVAILABLE = reason is None
        if reason is not None and "has no HiPO" not in reason:
            import warnings

            warnings.warn(f"Default solvers fall back from HiPO: {reason}", RuntimeWarning, stacklevel=2)
    return _HIPO_AVAILABLE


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
    """Return the LP algorithm used by default for a unit-commitment mode.

    Relaxed unit commitment produces large LPs (~400k rows per week after
    presolve) on which HiGHS' interior-point solver with crossover was 3.9x
    faster than the parallel dual simplex with an identical objective; HiPO
    (where available, see ``hipo_available``) was 2.4x faster again than IPX
    on week 1 (21 s against 52 s, Dec 2026). No-UC weeks are small and solve
    fastest with the dual simplex (2.8 s; IPX and HiPO about 5 s).
    """
    if unit_commitment != "relaxed":
        return "simplex"
    if use_hipo is None:
        use_hipo = hipo_available()
    return "hipo" if use_hipo else "ipm"


def default_annual_lp_solver(use_hipo: bool | None = None) -> str:
    """Return the full-year LP's default algorithm: HiPO where available.

    Otherwise the dual simplex: on the battery capacity-expansion LP, HiGHS'
    IPX needed about 28 min to build its starting basis and 21 min per
    iteration.
    """
    if use_hipo is None:
        use_hipo = hipo_available()
    return "hipo" if use_hipo else "simplex"


# HiPO's own choice of Newton system (normal equations) stalled at a 2e-5 gap
# on the relaxed week-1 LP and restarted with IPX (39 s); the augmented system
# converged alone (21 s; IPX 52 s), Dec 2026.
_HIPO_OPTIONS = {"hipo_system": "augmented"}


def highs_solver_options(
    unit_commitment: str,
    mip_rel_gap: float | None,
    threads: int,
    simplex_strategy: int | None = None,
    lp_solver: str | None = None,
    crossover: bool = True,
    ipm_optimality_tolerance: float | None = None,
    use_hipo: bool | None = None,
) -> dict[str, object]:
    """Return explicit, formulation-appropriate HiGHS options.

    HiGHS recommends no more than eight threads for most memory-bound solves.
    Full unit commitment uses parallel MIP tree search, with HiPO for the root
    LP and the analytic centre where available (week 1: 25 s against 34 s;
    the tree's node LPs stay on the dual simplex, which can warm-start).
    Relaxed unit commitment uses an interior-point solver with crossover
    (basic solution and duals): HiPO where available, otherwise IPX. No-UC
    uses the parallel PAMI dual simplex. ``lp_solver`` ("ipm", "hipo" or
    "simplex") overrides the LP default; "ipm" is HiGHS' IPX interior point
    and "hipo" its HiPO interior point, which needs a HiGHS build that
    includes it (see ``require_hipo``). ``use_hipo`` overrides the detection
    of HiPO for the defaults (None: ``hipo_available``). An explicit
    ``simplex_strategy`` implies the simplex and, for full unit commitment, no
    HiPO. ``crossover=False`` stops the interior-point solver at its interior
    solution (no basis; faster on very large LPs, with duals of
    interior-point accuracy). ``ipm_optimality_tolerance`` overrides HiGHS'
    relative-gap stopping tolerance of the interior-point solver (default
    1e-8).
    """
    if isinstance(threads, bool) or not isinstance(threads, int) or threads < 1:
        raise ValueError("solver_threads must be a positive integer")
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
        elif use_hipo or (use_hipo is None and hipo_available()):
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
            options.update({"solver": lp_solver, "run_crossover": "on" if crossover else "off"})
            if lp_solver == "hipo":
                options.update(_HIPO_OPTIONS)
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

    Interior-point runs (relaxed unit commitment by default; HiPO or IPX):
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
    if configured.get("solver") in {"ipm", "hipo"}:
        simplex = highs_solver_options(unit_commitment, mip_rel_gap, threads, lp_solver="simplex")
        simplex["time_limit"] = time_limit
        return [
            ("interior point" if configured["solver"] == "ipm" else "HiPO interior point", configured),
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
