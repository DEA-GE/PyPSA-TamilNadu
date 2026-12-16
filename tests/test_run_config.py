from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_config  # noqa: E402
from run_config import ConfigError, load_run_config, run_selection_kwargs  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("path", sorted((ROOT / "config" / "runs").glob("*.yaml")))
def test_shipped_run_configs_are_valid(path):
    config = load_run_config(path)
    kwargs = run_selection_kwargs(config)
    assert kwargs["run_name"] == config["run"]["name"]
    assert kwargs["network_path"].is_absolute()


def test_run_config_overrides_only_given_keys(tmp_path):
    path = _write(
        tmp_path / "run.yaml",
        "run:\n  name: demo\n  mode: rolling\nformulation:\n  unit_commitment: full\n",
    )
    config = load_run_config(path)
    assert config["run"]["mode"] == "rolling"
    assert config["formulation"]["unit_commitment"] == "full"
    # Untouched values come from config/defaults.yaml.
    assert config["solver"]["threads"] == "Default"
    assert config["analysis"]["enabled"] is True


def test_unquoted_yaml_dates_are_accepted(tmp_path):
    path = _write(
        tmp_path / "run.yaml",
        "run:\n  name: demo\n  reference_date: 2025-08-01\n"
        "selected_weeks:\n  week_starts: [2025-04-07]\n",
    )
    config = load_run_config(path)
    assert config["run"]["reference_date"] == "2025-08-01"
    assert config["selected_weeks"]["week_starts"] == ["2025-04-07"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("run:\n  name: demo\nsolver:\n  thread: 4\n", "unknown key 'solver.thread'"),
        ("run:\n  name: demo\nsolvers: {}\n", "unknown section 'solvers'"),
        ("run:\n  mode: daily\n", "run.name is required"),
        ("run:\n  name: demo\n  mode: weekly\n", "run.mode must be one of"),
        (
            "run:\n  name: demo\n  mode: annual\nformulation:\n  unit_commitment: relaxed\n",
            "requires formulation.unit_commitment: none",
        ),
        ("run:\n  name: demo\nsolver:\n  threads: many\n", "solver.threads"),
        ("run:\n  name: demo\n  reference_date: 11/07/2025\n", "YYYY-MM-DD"),
    ],
)
def test_invalid_configs_are_rejected(tmp_path, text, message):
    path = _write(tmp_path / "run.yaml", text)
    with pytest.raises(ConfigError, match=message):
        load_run_config(path)


def test_command_line_overrides_are_parsed_as_yaml(tmp_path):
    path = _write(tmp_path / "run.yaml", "run:\n  name: demo\n  mode: rolling\n")
    config = load_run_config(
        path,
        [
            "run.name=other",
            "solver.threads=4",
            "rolling.time_limit=null",
            "rolling.max_windows=2",
            "run.resume=false",
        ],
    )
    kwargs = run_selection_kwargs(config)
    assert kwargs["run_name"] == "other"
    assert kwargs["solver_threads"] == 4
    assert kwargs["rolling_time_limit"] is None
    assert kwargs["max_windows"] == 2
    assert kwargs["resume"] is False


@pytest.mark.parametrize("value", ["None", "unlimited"])
def test_unlimited_rolling_time_limit_spellings(tmp_path, value):
    path = _write(tmp_path / "run.yaml", f"run:\n  name: demo\nrolling:\n  time_limit: {value}\n")
    assert load_run_config(path)["rolling"]["time_limit"] is None


def test_logging_settings_map_to_profiler_arguments(tmp_path):
    path = _write(
        tmp_path / "run.yaml",
        "run:\n  name: demo\nlogging:\n  profile: false\n  level: debug\n  sample_interval: 2\n",
    )
    kwargs = run_selection_kwargs(load_run_config(path))
    assert kwargs["profile"] is False
    assert kwargs["profile_log_level"] == "DEBUG"
    assert kwargs["profile_sample_interval"] == 2.0


def test_profiling_is_on_by_default():
    kwargs = run_selection_kwargs(load_run_config(ROOT / "config" / "runs" / "daily_demo.yaml"))
    assert kwargs["profile"] is True
    assert kwargs["profile_log_level"] == "INFO"


@pytest.mark.parametrize(
    "text, message",
    [
        ("logging:\n  level: verbose\n", "logging.level must be one of"),
        ("logging:\n  sample_interval: 0\n", "logging.sample_interval"),
        ("logging:\n  profile: maybe\n", "logging.profile must be true or false"),
    ],
)
def test_invalid_logging_settings_are_rejected(tmp_path, text, message):
    path = _write(tmp_path / "run.yaml", "run:\n  name: demo\n" + text)
    with pytest.raises(ConfigError, match=message):
        load_run_config(path)


@pytest.mark.parametrize("flag, expected", [("--no-profile", False), ("--profile", True)])
def test_profile_flag_overrides_config(tmp_path, capsys, flag, expected):
    import run_model
    import yaml

    path = _write(
        tmp_path / "run.yaml",
        f"run:\n  name: demo\nlogging:\n  profile: {str(not expected).lower()}\n",
    )
    assert run_model.main([str(path), flag, "--dry-run"]) == 0
    assert yaml.safe_load(capsys.readouterr().out)["logging"]["profile"] is expected


def test_override_requires_section_and_key():
    with pytest.raises(ConfigError, match="section.key"):
        run_config.parse_override("threads=4")


def test_resolved_config_round_trips(tmp_path):
    original = load_run_config(ROOT / "config" / "runs" / "selected_weeks_relaxed.yaml")
    saved = _write(tmp_path / "run_config.yaml", "# header\n" + run_config.dump_config(original))
    assert load_run_config(saved) == original


def test_annual_lp_method_and_crossover_settings(tmp_path, monkeypatch):
    import highs_solver_options as hso
    from highs_solver_options import highs_solver_options

    annual = ["run.name=x", "run.mode=annual", "formulation.unit_commitment=none"]
    config = load_run_config(None, annual)
    assert config["solver"]["lp_method"] == "Default"  # the dual simplex; HiPO is optional
    assert config["solver"]["crossover"] is False  # auto: off unless the cap shadow prices are read
    assert run_selection_kwargs(config)["lp_method"] == "Default"
    config = load_run_config(None, [*annual, "energy_targets.cap_transfer=shadow_price"])
    assert config["solver"]["crossover"] is True
    config = load_run_config(None, [*annual, "solver.crossover=true"])
    assert config["solver"]["crossover"] is True

    config = load_run_config(None, [*annual, "solver.lp_method=IPM", "solver.crossover=false"])
    assert config["solver"]["lp_method"] == "ipm"
    assert run_selection_kwargs(config)["crossover"] is False

    with pytest.raises(ConfigError, match="annual only"):
        load_run_config(None, ["run.name=x", "solver.lp_method=ipm"])
    with pytest.raises(ConfigError, match="lp_method"):
        load_run_config(None, [*annual, "solver.lp_method=barrier"])
    with pytest.raises(ConfigError, match="crossover"):
        load_run_config(None, [*annual, "solver.crossover=maybe"])

    import energy_target_policy as etp

    saved = _write(tmp_path / "run_config.yaml", "solver:\n  lp_method: ipm\n  crossover: false\n")
    with pytest.raises(ValueError, match="basic solution"):
        etp._check_basic_solution(saved)
    etp._check_basic_solution(_write(tmp_path / "run_config.yaml", "solver:\n  lp_method: ipm\n  crossover: true\n"))

    assert highs_solver_options("none", None, 8, lp_solver="ipm", crossover=False)["run_crossover"] == "off"
    assert highs_solver_options("none", None, 8, lp_solver="ipm")["run_crossover"] == "on"
    assert "ipm_optimality_tolerance" not in highs_solver_options("none", None, 8, lp_solver="ipm")
    assert highs_solver_options("none", None, 8, lp_solver="ipm", ipm_optimality_tolerance=1e-7)[
        "ipm_optimality_tolerance"] == 1e-7
    assert highs_solver_options("none", None, 3)["solver"] == "simplex"  # weekly windows unchanged

    # HiPO: optional in every mode; its availability is checked when its options are built.
    monkeypatch.setattr(hso, "require_hipo", lambda: None)
    config = load_run_config(None, [*annual, "solver.lp_method=HiPO"])
    assert config["solver"]["lp_method"] == "hipo"
    assert run_selection_kwargs(config)["lp_method"] == "hipo"
    rolling = load_run_config(None, ["run.name=x", "run.mode=rolling", "solver.lp_method=hipo"])
    assert run_selection_kwargs(rolling)["lp_method"] == "hipo"
    with pytest.raises(ConfigError, match="exclude each other"):
        load_run_config(None, ["run.name=x", "run.mode=rolling", "solver.lp_method=hipo", "solver.simplex_strategy=1"])
    hipo = highs_solver_options("none", None, 8, lp_solver="hipo", ipm_optimality_tolerance=1e-7)
    assert hipo["solver"] == "hipo" and hipo["run_crossover"] == "on"
    assert hipo["hipo_system"] == "augmented"
    assert highs_solver_options("none", None, 8, lp_solver="hipo", hipo_system="normaleq")["hipo_system"] == "normaleq"
    with pytest.raises(ValueError, match="hipo_system"):
        highs_solver_options("none", None, 8, lp_solver="hipo", hipo_system="cholesky")
    # Annual-only settings: HiPO's Newton system and the interior-point gap.
    config = load_run_config(None, annual)
    assert config["solver"]["hipo_system"] == config["solver"]["ipm_optimality_tolerance"] == "Default"
    assert run_selection_kwargs(config)["hipo_system"] is None
    assert run_selection_kwargs(config)["ipm_optimality_tolerance"] is None
    config = load_run_config(None, [*annual, "solver.hipo_system=NormalEq", "solver.ipm_optimality_tolerance=1e-5"])
    assert run_selection_kwargs(config)["hipo_system"] == "normaleq"
    assert run_selection_kwargs(config)["ipm_optimality_tolerance"] == 1e-5
    with pytest.raises(ConfigError, match="annual only"):
        load_run_config(None, ["run.name=x", "solver.hipo_system=normaleq"])
    with pytest.raises(ConfigError, match="between 0 and 1"):
        load_run_config(None, [*annual, "solver.ipm_optimality_tolerance=2"])
    with pytest.raises(ConfigError, match="hipo_system"):
        load_run_config(None, [*annual, "solver.hipo_system=cholesky"])
    assert "hipo_system" not in highs_solver_options("none", None, 8, lp_solver="ipm")
    assert hipo["ipm_optimality_tolerance"] == 1e-7
    with pytest.raises(ValueError, match="basic solution"):
        etp._check_basic_solution(
            _write(tmp_path / "run_config.yaml", "solver:\n  lp_method: hipo\n  crossover: false\n")
        )


@pytest.mark.parametrize("selected", [False, True])
def test_hipo_is_used_only_when_the_run_selects_it(monkeypatch, selected):
    import highs_solver_options as hso

    checks = []
    monkeypatch.setattr(hso, "require_hipo", lambda: checks.append(True))
    monkeypatch.setenv(hso.HIPO_ENV, "0")  # restored after the test
    monkeypatch.delenv(hso.HIPO_ENV)
    assert not hso.hipo_selected()  # off unless a run switches it on
    hso.set_hipo(selected)
    assert hso.hipo_selected() is selected

    relaxed = hso.highs_solver_options("relaxed", None, 8)
    none = hso.highs_solver_options("none", None, 3)
    full = hso.highs_solver_options("full", 0.01, 8)
    if selected:
        assert relaxed["solver"] == none["solver"] == "hipo"
        assert relaxed["hipo_system"] == "augmented" and relaxed["run_crossover"] == "on"
        assert full["mip_lp_solver"] == full["mip_ipm_solver"] == "hipo"
        assert checks  # every HiPO choice checks that HiPO can run
    else:
        assert relaxed["solver"] == "ipx" and none["solver"] == "simplex"
        assert not any(key.startswith(("mip_lp", "mip_ipm", "hipo")) for key in {**relaxed, **full})
        assert not checks
    # An explicit simplex strategy keeps a MIP off HiPO; explicit choices win.
    assert "mip_lp_solver" not in hso.highs_solver_options("full", 0.01, 8, simplex_strategy=1)
    # lp_solver "ipm" is IPX, asked for by name: HiGHS' "ipm" can start HiPO.
    assert hso.highs_solver_options("relaxed", None, 8, lp_solver="ipm")["solver"] == "ipx"
    assert hso.highs_solver_options("relaxed", None, 8, use_hipo=False)["solver"] == "ipx"

    relaxed_attempts = hso.solve_attempts("relaxed", None, 8, None, 700.0)
    assert [options["solver"] for _, options in relaxed_attempts] == [
        "hipo" if selected else "ipx", "simplex"
    ]
    full_attempts = hso.solve_attempts("full", 0.01, 8, None, 1800.0)
    assert [options.get("mip_lp_solver") for _, options in full_attempts] == (
        ["hipo", None, None] if selected else [None, None, None]
    )
    assert full_attempts[1][1]["random_seed"] == hso.RETRY_RANDOM_SEED
    assert all(options["time_limit"] == 1800.0 for _, options in full_attempts)


def test_require_hipo_matches_the_installed_highs():
    import highspy
    from highs_solver_options import _HIPO_MIN_CPP_RUNTIME, _loaded_cpp_runtime, require_hipo

    probe = highspy.Highs()
    probe.setOptionValue("output_flag", False)
    if probe.setOptionValue("solver", "hipo") != highspy.HighsStatus.kOk:
        with pytest.raises(RuntimeError, match="TZ-HiGHS"):
            require_hipo()
        return
    runtime = _loaded_cpp_runtime()
    if runtime is not None and runtime[1] < _HIPO_MIN_CPP_RUNTIME:
        # pytest imported pandas (and pyarrow's old runtime) before highspy.
        with pytest.raises(RuntimeError, match="C\\+\\+ runtime"):
            require_hipo()
    else:
        require_hipo()
