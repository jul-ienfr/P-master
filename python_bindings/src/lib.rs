use postflop_solver::{
    assess_cash as assess_cash_native, bankroll_for_target_ror as bankroll_for_target_ror_native,
    evaluate_equity as evaluate_equity_native, kelly_fraction as kelly_fraction_native,
    llm_assist_stub_response, measure_best_response_gap as measure_best_response_gap_native,
    normalize_solver_action as normalize_solver_action_native,
    probability_of_profit_cash as probability_of_profit_cash_native,
    probability_of_profit_mtt as probability_of_profit_mtt_native,
    range_relative_strength as range_relative_strength_native, risk_band as risk_band_native,
    risk_of_ruin_cash as risk_of_ruin_cash_native, risk_of_ruin_mtt as risk_of_ruin_mtt_native,
    select_action as select_action_native, session_verdict as session_verdict_native,
    solve_spot as solve_spot_native, solve_spot_v2 as solve_spot_v2_native,
    update_range as update_range_native, ActionOptionV2, BestResponseRequest, BetSizeSpec,
    CachePolicy, CacheTier, DecisionWarning, EquityMode, EquityRequest, EquityResponse,
    ExploitProfile, LlmAssistResponse, LlmAssistTask, LlmConfig, LlmContextScope, LlmPrivacyMode,
    LlmProviderMode, RangeModelVersion, RangeStrengthRequest, RangeStrengthResponse,
    RangeUpdateConfig, RiskBand, SessionLimits, SessionVerdict, SolveActionV2, SolveRequest,
    SolveRequestV2, SolveResponse, SolveResponseV2, StopReason, TreePresetId, WinnerTypeDetail,
};
use postflop_solver::{
    evaluate_action_gate as evaluate_action_gate_native,
    is_possible_board_reset as is_possible_board_reset_native,
    is_possible_new_hand_pot as is_possible_new_hand_pot_native,
    is_same_hand_board_transition as is_same_hand_board_transition_native,
    is_suspect_stack_drop as is_suspect_stack_drop_native,
    required_coordinates_for_action as required_coordinates_for_action_native,
    requires_multiframe_street_confirmation as requires_multiframe_street_confirmation_native,
    validate_board_cards as validate_board_cards_native, validate_state as validate_state_native,
    GateInput,
};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};
use std::{collections::BTreeMap, time::Instant};

#[pyfunction]
#[pyo3(signature = (
    oop_range,
    ip_range,
    board,
    starting_pot,
    effective_stack,
    hero_is_oop,
    max_iterations = 200,
    target_exploitability = 0.5,
    use_cache = true
))]
fn solve_spot(
    py: Python<'_>,
    oop_range: String,
    ip_range: String,
    board: Vec<String>,
    starting_pot: f64,
    effective_stack: f64,
    hero_is_oop: bool,
    max_iterations: u32,
    target_exploitability: f64,
    use_cache: bool,
) -> PyResult<Py<PyAny>> {
    let request = SolveRequest {
        oop_range,
        ip_range,
        board: trim_cards(board),
        starting_pot: starting_pot as f32,
        effective_stack: effective_stack as f32,
        hero_is_oop,
        max_iterations,
        target_exploitability: target_exploitability as f32,
        use_cache,
        hero_hand: None,
        action_history: Vec::new(),
        rake_rate: 0.0,
        rake_cap: 0.0,
        sample_mixed: false,
        random_seed: None,
        bet_size_spec: None,
        time_budget_ms: None,
        compress_tree: true,
        discount_schedule: None,
    };

    let response =
        solve_spot_native(request).map_err(|err| PyRuntimeError::new_err(err.to_string()))?;
    solve_response_to_python(py, response)
}

#[pyfunction]
#[pyo3(signature = (
    hero_hand,
    villain_ranges,
    board,
    dead_cards = Vec::new(),
    mode = "auto".to_string(),
    max_samples = 5000,
    seed = None,
    use_cache = true
))]
fn evaluate_equity(
    py: Python<'_>,
    hero_hand: Vec<String>,
    villain_ranges: Vec<String>,
    board: Vec<String>,
    dead_cards: Vec<String>,
    mode: String,
    max_samples: u32,
    seed: Option<u64>,
    use_cache: bool,
) -> PyResult<Py<PyAny>> {
    let request = EquityRequest {
        hero_hand: trim_cards(hero_hand),
        villain_ranges: trim_cards(villain_ranges),
        board: trim_cards(board),
        dead_cards: trim_cards(dead_cards),
        mode: parse_mode(&mode)?,
        max_samples,
        seed,
        use_cache,
        pot: None,
    };

    let response =
        evaluate_equity_native(request).map_err(|err| PyRuntimeError::new_err(err.to_string()))?;
    equity_response_to_python(py, response)
}

#[pyfunction]
#[pyo3(signature = (
    hero_hand,
    hero_range,
    villain_ranges,
    board,
    dead_cards = Vec::new(),
    mode = "auto".to_string(),
    max_samples = 5000,
    seed = None,
    use_cache = true
))]
fn range_relative_strength(
    py: Python<'_>,
    hero_hand: Vec<String>,
    hero_range: String,
    villain_ranges: Vec<String>,
    board: Vec<String>,
    dead_cards: Vec<String>,
    mode: String,
    max_samples: u32,
    seed: Option<u64>,
    use_cache: bool,
) -> PyResult<Py<PyAny>> {
    let request = RangeStrengthRequest {
        hero_hand: trim_cards(hero_hand),
        hero_range: hero_range.trim().to_string(),
        villain_ranges: trim_cards(villain_ranges),
        board: trim_cards(board),
        dead_cards: trim_cards(dead_cards),
        mode: parse_mode(&mode)?,
        max_samples,
        seed,
        use_cache,
    };

    let response = range_relative_strength_native(request)
        .map_err(|err| PyRuntimeError::new_err(err.to_string()))?;
    range_strength_response_to_python(py, response)
}

#[pyfunction]
#[pyo3(signature = (
    hero_range,
    villain_ranges,
    board,
    starting_pot,
    effective_stack,
    hero_position = None,
    action_history = Vec::new(),
    tree_preset_id = None,
    rake = None,
    rake_cap = None,
    num_players = None,
    spot_id = None,
    legal_actions = Vec::new(),
    cache_policy = None,
    hero_confidence = None,
    state_confidence = None,
    use_cache = true,
    time_budget_ms = None,
    epsilon_target = None,
    hero_hand = None,
    sample_mixed = false,
    random_seed = None,
    bet_sizes = None,
    raise_sizes = None,
    turn_donk_sizes = None,
    river_donk_sizes = None,
    discount_schedule = None
))]
fn solve_spot_v2(
    py: Python<'_>,
    hero_range: String,
    villain_ranges: Vec<String>,
    board: Vec<String>,
    starting_pot: f64,
    effective_stack: f64,
    hero_position: Option<String>,
    action_history: Vec<String>,
    tree_preset_id: Option<String>,
    rake: Option<f64>,
    rake_cap: Option<f64>,
    num_players: Option<u32>,
    spot_id: Option<String>,
    legal_actions: Vec<String>,
    cache_policy: Option<String>,
    hero_confidence: Option<f64>,
    state_confidence: Option<f64>,
    use_cache: bool,
    time_budget_ms: Option<u64>,
    epsilon_target: Option<f64>,
    hero_hand: Option<String>,
    sample_mixed: bool,
    random_seed: Option<u64>,
    bet_sizes: Option<String>,
    raise_sizes: Option<String>,
    turn_donk_sizes: Option<String>,
    river_donk_sizes: Option<String>,
    discount_schedule: Option<String>,
) -> PyResult<Py<PyAny>> {
    let request = SolveRequestV2 {
        spot_id: normalize_optional_string(spot_id),
        hero_range,
        villain_ranges: trim_cards(villain_ranges),
        board: trim_cards(board),
        starting_pot: starting_pot as f32,
        effective_stack: effective_stack as f32,
        hero_position: normalize_optional_string(hero_position),
        action_history: trim_cards(action_history),
        tree_preset_id: normalize_optional_string(tree_preset_id)
            .map(TreePresetId::from)
            .unwrap_or_default(),
        rake: rake.unwrap_or(0.0) as f32,
        rake_cap: rake_cap.unwrap_or(0.0) as f32,
        num_players: num_players.unwrap_or(2) as u8,
        legal_actions: action_options_from_names(legal_actions),
        cache_policy: parse_cache_policy(cache_policy.as_deref()),
        hero_confidence: hero_confidence.map(|value| value as f32),
        state_confidence: state_confidence.map(|value| value as f32),
        range_model_version: RangeModelVersion::BoardAwareV2,
        use_cache,
        time_budget_ms,
        epsilon_target: epsilon_target.map(|value| value as f32),
        hero_hand: normalize_optional_string(hero_hand),
        sample_mixed,
        random_seed,
        bet_size_spec: if bet_sizes.is_some()
            || raise_sizes.is_some()
            || turn_donk_sizes.is_some()
            || river_donk_sizes.is_some()
        {
            let mut spec = BetSizeSpec::default();
            if let Some(value) = normalize_optional_string(bet_sizes) {
                spec.bet_sizes = value;
            }
            if let Some(value) = normalize_optional_string(raise_sizes) {
                spec.raise_sizes = value;
            }
            if let Some(value) = normalize_optional_string(turn_donk_sizes) {
                spec.turn_donk_sizes = value;
            }
            if let Some(value) = normalize_optional_string(river_donk_sizes) {
                spec.river_donk_sizes = value;
            }
            Some(spec)
        } else {
            None
        },
        compress_tree: true,
        discount_schedule: normalize_optional_string(discount_schedule),
    };
    let started = Instant::now();
    let mut response =
        solve_spot_v2_native(request).map_err(|err| PyRuntimeError::new_err(err.to_string()))?;
    response.elapsed_ms = started.elapsed().as_millis() as u64;
    solve_spot_v2_response_to_python(py, response)
}

#[pyfunction]
#[pyo3(signature = (
    oop_range,
    ip_range,
    board,
    starting_pot,
    effective_stack,
    hero_is_oop,
    max_iterations = 200,
    policy_action = None,
    bet_sizes = None
))]
fn measure_best_response_gap(
    py: Python<'_>,
    oop_range: String,
    ip_range: String,
    board: Vec<String>,
    starting_pot: f64,
    effective_stack: f64,
    hero_is_oop: bool,
    max_iterations: u32,
    policy_action: Option<String>,
    bet_sizes: Option<String>,
) -> PyResult<Py<PyAny>> {
    let request = BestResponseRequest {
        oop_range,
        ip_range,
        board: trim_cards(board),
        starting_pot: starting_pot as f32,
        effective_stack: effective_stack as f32,
        hero_is_oop,
        max_iterations,
        bet_sizes: normalize_optional_string(bet_sizes),
        policy_action: normalize_optional_string(policy_action),
    };

    let response = measure_best_response_gap_native(request)
        .map_err(|err| PyRuntimeError::new_err(err.to_string()))?;

    let result = PyDict::new(py);
    result.set_item("policy_action", response.policy_action.as_deref())?;
    result.set_item("policy_ev", response.policy_ev)?;
    result.set_item("mes_ev", response.mes_ev)?;
    result.set_item("best_response_gap", response.best_response_gap)?;
    result.set_item("exploitability", response.exploitability)?;
    result.set_item("actions", action_list_to_python(py, response.actions)?)?;
    Ok(result.into())
}

#[pyfunction]
#[pyo3(signature = (
    task,
    prompt = None,
    provider_mode = None,
    model = None,
    base_url = None,
    enabled = false,
    temperature = None,
    max_output_tokens = None,
    streaming = None,
    spot_summary = None
))]
fn llm_assist_stub(
    py: Python<'_>,
    task: String,
    prompt: Option<String>,
    provider_mode: Option<String>,
    model: Option<String>,
    base_url: Option<String>,
    enabled: bool,
    temperature: Option<f64>,
    max_output_tokens: Option<u32>,
    streaming: Option<bool>,
    spot_summary: Option<String>,
) -> PyResult<Py<PyAny>> {
    let config = LlmConfig {
        enabled,
        provider_mode: parse_provider_mode(provider_mode.as_deref()),
        base_url: normalize_optional_string(base_url),
        api_key_ref: None,
        model: normalize_optional_string(model),
        temperature: temperature.unwrap_or(0.2) as f32,
        max_output_tokens: max_output_tokens.unwrap_or(512),
        streaming: streaming.unwrap_or(false),
        roles_enabled: Vec::new(),
        context_scopes_enabled: Vec::new(),
        privacy_mode: if enabled {
            LlmPrivacyMode::RedactedRemote
        } else {
            LlmPrivacyMode::StrictLocal
        },
    };
    let mut metadata = BTreeMap::new();
    if let Some(spot_summary) = normalize_optional_string(spot_summary) {
        metadata.insert("spot_summary".to_string(), truncate_for_log(&spot_summary));
    }

    let started = Instant::now();
    let mut response = llm_assist_stub_response(
        parse_llm_task(&task),
        prompt.as_deref(),
        &config,
        vec![LlmContextScope::Ui],
        metadata,
    );
    response.latency_ms = started.elapsed().as_millis() as u64;
    llm_assist_response_to_python(py, response)
}

fn trim_cards(values: Vec<String>) -> Vec<String> {
    values
        .into_iter()
        .map(|value| value.trim().to_string())
        .collect()
}

fn normalize_optional_string(value: Option<String>) -> Option<String> {
    value.and_then(|value| {
        let trimmed = value.trim().to_string();
        if trimmed.is_empty() {
            None
        } else {
            Some(trimmed)
        }
    })
}

fn parse_mode(mode: &str) -> PyResult<EquityMode> {
    match mode.trim().to_ascii_lowercase().as_str() {
        "" | "auto" => Ok(EquityMode::Auto),
        "exact" => Ok(EquityMode::Exact),
        "monte_carlo" | "montecarlo" | "monte-carlo" => Ok(EquityMode::MonteCarlo),
        value => Err(PyValueError::new_err(format!(
            "unsupported mode '{value}', expected auto|exact|monte_carlo"
        ))),
    }
}

fn solve_response_to_python(py: Python<'_>, response: SolveResponse) -> PyResult<Py<PyAny>> {
    let result = PyDict::new(py);
    result.set_item("recommended_action", response.recommended_action)?;
    result.set_item("hero_ev", response.hero_ev)?;
    result.set_item("exploitability", response.exploitability)?;
    result.set_item("cache_hit", response.cache_hit)?;
    result.set_item("elapsed_ms", response.elapsed_ms)?;
    result.set_item("actions", action_list_to_python(py, response.actions)?)?;
    Ok(result.into())
}

fn equity_response_to_python(py: Python<'_>, response: EquityResponse) -> PyResult<Py<PyAny>> {
    let result = PyDict::new(py);
    result.set_item("equity", response.equity)?;
    result.set_item("win_rate", response.win_rate)?;
    result.set_item("tie_rate", response.tie_rate)?;
    result.set_item("mode_used", response.mode_used)?;
    result.set_item("samples", response.samples)?;
    result.set_item("cache_hit", response.cache_hit)?;
    result.set_item("elapsed_ms", response.elapsed_ms)?;
    result.set_item(
        "winner_types",
        winner_types_to_python(py, response.winner_types)?,
    )?;
    Ok(result.into())
}

fn range_strength_response_to_python(
    py: Python<'_>,
    response: RangeStrengthResponse,
) -> PyResult<Py<PyAny>> {
    let result = PyDict::new(py);
    result.set_item("relative_strength", response.relative_strength)?;
    result.set_item("hero_equity", response.hero_equity)?;
    result.set_item("range_average_equity", response.range_average_equity)?;
    result.set_item("weighted_percentile", response.weighted_percentile)?;
    result.set_item("combos_ranked", response.combos_ranked)?;
    result.set_item("mode_used", response.mode_used)?;
    result.set_item("elapsed_ms", response.elapsed_ms)?;
    Ok(result.into())
}

fn solve_spot_v2_response_to_python(
    py: Python<'_>,
    response: SolveResponseV2,
) -> PyResult<Py<PyAny>> {
    let result = PyDict::new(py);
    result.set_item("chosen_action", response.chosen_action)?;
    result.set_item("actions", solve_actions_v2_to_python(py, response.actions)?)?;
    result.set_item("hero_ev", response.hero_ev)?;
    result.set_item("exploitability", response.exploitability)?;
    result.set_item("backend", response.backend)?;
    result.set_item("cache_tier", cache_tier_name(response.cache_tier))?;
    result.set_item(
        "normalized_ranges",
        strings_to_python_list(py, response.normalized_ranges)?,
    )?;
    result.set_item("decision_confidence", response.decision_confidence)?;
    result.set_item("fallback_reason", response.fallback_reason)?;
    result.set_item("converged", response.converged)?;
    result.set_item("epsilon_target", response.epsilon_target)?;
    result.set_item("cache_hit", response.cache_hit)?;
    result.set_item("elapsed_ms", response.elapsed_ms)?;
    result.set_item("preset_id", response.preset_id.to_string())?;
    result.set_item("warnings", warning_list_to_python(py, response.warnings)?)?;
    result.set_item(
        "selection",
        response
            .metadata
            .get("selection")
            .cloned()
            .unwrap_or_else(|| "range_frequency".to_string()),
    )?;
    match response.metadata.get("sample_seed") {
        Some(seed_text) => match seed_text.parse::<u64>() {
            Ok(seed) => result.set_item("sample_seed", seed)?,
            Err(_) => result.set_item("sample_seed", py.None())?,
        },
        None => result.set_item("sample_seed", py.None())?,
    }
    Ok(result.into())
}

fn llm_assist_response_to_python(
    py: Python<'_>,
    response: LlmAssistResponse,
) -> PyResult<Py<PyAny>> {
    let result = PyDict::new(py);
    result.set_item("summary", response.summary)?;
    result.set_item(
        "recommendations",
        strings_to_python_list(py, response.recommendations)?,
    )?;
    result.set_item("warnings", warning_list_to_python(py, response.warnings)?)?;
    result.set_item("confidence", response.confidence)?;
    result.set_item(
        "used_context",
        llm_context_list_to_python(py, response.used_context)?,
    )?;
    result.set_item("latency_ms", response.latency_ms)?;
    result.set_item(
        "provider_metadata",
        map_to_python_dict(py, response.provider_metadata)?,
    )?;
    Ok(result.into())
}

fn solve_actions_v2_to_python(
    py: Python<'_>,
    actions: Vec<SolveActionV2>,
) -> PyResult<Bound<'_, PyList>> {
    let list = PyList::empty(py);
    for action in actions {
        let item = PyDict::new(py);
        item.set_item("name", action.name)?;
        item.set_item("label", action.label)?;
        item.set_item("size", action.size)?;
        item.set_item("frequency", action.frequency)?;
        item.set_item("ev", action.ev)?;
        item.set_item("is_recommended", action.is_recommended)?;
        list.append(item)?;
    }
    Ok(list)
}

fn strings_to_python_list(py: Python<'_>, values: Vec<String>) -> PyResult<Bound<'_, PyList>> {
    let list = PyList::empty(py);
    for value in values {
        list.append(value)?;
    }
    Ok(list)
}

fn map_to_python_dict(
    py: Python<'_>,
    values: BTreeMap<String, String>,
) -> PyResult<Bound<'_, PyDict>> {
    let result = PyDict::new(py);
    for (key, value) in values {
        result.set_item(key, value)?;
    }
    Ok(result)
}

fn truncate_for_log(value: &str) -> String {
    let value = value.trim();
    const MAX_LEN: usize = 120;
    if value.len() <= MAX_LEN {
        value.to_string()
    } else {
        let truncated: String = value.chars().take(MAX_LEN).collect();
        format!("{}...", truncated)
    }
}

fn warning_list_to_python(
    py: Python<'_>,
    warnings: Vec<DecisionWarning>,
) -> PyResult<Bound<'_, PyList>> {
    let list = PyList::empty(py);
    for warning in warnings {
        list.append(decision_warning_name(warning))?;
    }
    Ok(list)
}

fn llm_context_list_to_python(
    py: Python<'_>,
    contexts: Vec<LlmContextScope>,
) -> PyResult<Bound<'_, PyList>> {
    let list = PyList::empty(py);
    for context in contexts {
        list.append(llm_context_name(context))?;
    }
    Ok(list)
}

fn parse_provider_mode(mode: Option<&str>) -> LlmProviderMode {
    match mode.map(|value| value.trim().to_ascii_lowercase()) {
        Some(value) if value == "openai_compatible_remote" => {
            LlmProviderMode::OpenaiCompatibleRemote
        }
        Some(value) if value == "openai_compatible_local" => LlmProviderMode::OpenaiCompatibleLocal,
        _ => LlmProviderMode::Disabled,
    }
}

fn parse_cache_policy(policy: Option<&str>) -> CachePolicy {
    match policy.map(|value| value.trim().to_ascii_lowercase()) {
        Some(value) if value == "disabled" => CachePolicy::Disabled,
        Some(value) if value == "persistent" => CachePolicy::Persistent,
        _ => CachePolicy::Memory,
    }
}

fn action_options_from_names(values: Vec<String>) -> Vec<ActionOptionV2> {
    values
        .into_iter()
        .filter_map(|value| {
            let normalized = value.trim().to_string();
            if normalized.is_empty() {
                None
            } else {
                Some(ActionOptionV2 {
                    name: normalized.clone(),
                    label: normalized,
                    size: None,
                    available: true,
                    metadata: BTreeMap::new(),
                })
            }
        })
        .collect()
}

fn parse_llm_task(value: &str) -> LlmAssistTask {
    match value.trim().to_ascii_lowercase().as_str() {
        "line_compare" => LlmAssistTask::LineCompare,
        "decision_rationale" => LlmAssistTask::DecisionRationale,
        "ocr_diagnostic" => LlmAssistTask::OcrDiagnostic,
        "fallback_diagnostic" => LlmAssistTask::FallbackDiagnostic,
        "session_summary" => LlmAssistTask::SessionSummary,
        "strategy_review" => LlmAssistTask::StrategyReview,
        "replay_coach" => LlmAssistTask::ReplayCoach,
        _ => LlmAssistTask::SpotExplain,
    }
}

fn decision_warning_name(warning: DecisionWarning) -> &'static str {
    match warning {
        DecisionWarning::UnsupportedSpot => "unsupported_spot",
        DecisionWarning::ApproximateRanges => "approximate_ranges",
        DecisionWarning::MultiwayApproximation => "multiway_approximation",
        DecisionWarning::Timeout => "timeout",
        DecisionWarning::CacheMiss => "cache_miss",
        DecisionWarning::FallbackUsed => "fallback_used",
        DecisionWarning::OcrLowConfidence => "ocr_low_confidence",
        DecisionWarning::ModelUnavailable => "model_unavailable",
        DecisionWarning::ManualOverride => "manual_override",
        DecisionWarning::ConvergenceNotReached => "convergence_not_reached",
        DecisionWarning::Unknown => "unknown",
    }
}

fn cache_tier_name(tier: CacheTier) -> &'static str {
    match tier {
        CacheTier::None => "none",
        CacheTier::Memory => "memory",
        CacheTier::Disk => "disk",
    }
}

fn llm_context_name(scope: LlmContextScope) -> &'static str {
    match scope {
        LlmContextScope::Spot => "spot",
        LlmContextScope::Decision => "decision",
        LlmContextScope::Replay => "replay",
        LlmContextScope::Runtime => "runtime",
        LlmContextScope::Ui => "ui",
        LlmContextScope::Ocr => "ocr",
        LlmContextScope::Solver => "solver",
        LlmContextScope::Metrics => "metrics",
        LlmContextScope::Config => "config",
    }
}

fn action_list_to_python(
    py: Python<'_>,
    actions: Vec<postflop_solver::ActionDetail>,
) -> PyResult<Bound<'_, PyList>> {
    let list = PyList::empty(py);
    for action in actions {
        let item = PyDict::new(py);
        item.set_item("name", action.name)?;
        item.set_item("frequency", action.frequency)?;
        item.set_item("ev", action.ev)?;
        list.append(item)?;
    }
    Ok(list)
}

fn winner_types_to_python(
    py: Python<'_>,
    winner_types: Vec<WinnerTypeDetail>,
) -> PyResult<Bound<'_, PyDict>> {
    let result = PyDict::new(py);
    for winner_type in winner_types {
        result.set_item(winner_type.name, winner_type.frequency)?;
    }
    Ok(result)
}

/// Nom stable d'une bande de risque, tel qu'écrit dans le journal d'audit.
fn risk_band_name(band: RiskBand) -> &'static str {
    match band {
        RiskBand::Safe => "safe",
        RiskBand::Acceptable => "acceptable",
        RiskBand::Elevated => "elevated",
        RiskBand::Excessive => "excessive",
    }
}

/// Nom stable d'un motif d'arrêt de session.
fn stop_reason_name(reason: StopReason) -> &'static str {
    match reason {
        StopReason::MaxDuration => "max_duration",
        StopReason::StopLoss => "stop_loss",
        StopReason::StopWin => "stop_win",
        StopReason::DailyHands => "daily_hands",
    }
}

/// Risque de ruine cash — unités naturelles bb/100 et buy-ins (spec 004, §6).
#[pyfunction]
fn risk_of_ruin_cash(
    win_rate_bb_per_100: f64,
    sigma_bb_per_100: f64,
    roll_buyins: f64,
) -> PyResult<Option<f64>> {
    Ok(risk_of_ruin_cash_native(
        win_rate_bb_per_100 as f32,
        sigma_bb_per_100 as f32,
        roll_buyins as f32,
    )
    .map(f64::from))
}

/// Risque de ruine tournoi — ROI en fraction de BI, σ en BI, bankroll en BI.
#[pyfunction]
fn risk_of_ruin_mtt(roi: f64, sigma_bi: f64, roll_buyins: f64) -> PyResult<Option<f64>> {
    Ok(risk_of_ruin_mtt_native(roi as f32, sigma_bi as f32, roll_buyins as f32).map(f64::from))
}

/// Bankroll minimale (en BI) pour un RoR cible — inverse du RoR.
#[pyfunction]
fn bankroll_for_target_ror(
    edge_bi: f64,
    variance_bi2: f64,
    target_ror: f64,
) -> PyResult<Option<f64>> {
    Ok(
        bankroll_for_target_ror_native(edge_bi as f32, variance_bi2 as f32, target_ror as f32)
            .map(f64::from),
    )
}

/// P(profit) cash après `hands` mains — `Φ(WR·√(N/100)/σ)`.
#[pyfunction]
fn probability_of_profit_cash(
    win_rate_bb_per_100: f64,
    sigma_bb_per_100: f64,
    hands: u64,
) -> PyResult<Option<f64>> {
    Ok(probability_of_profit_cash_native(
        win_rate_bb_per_100 as f32,
        sigma_bb_per_100 as f32,
        hands,
    ))
}

/// P(profit) tournoi après `n_tournaments` tournois.
#[pyfunction]
fn probability_of_profit_mtt(roi: f64, sigma_bi: f64, n_tournaments: u64) -> PyResult<Option<f64>> {
    Ok(probability_of_profit_mtt_native(
        roi as f32,
        sigma_bi as f32,
        n_tournaments,
    ))
}

/// Fraction de Kelly optimale `edge/variance`, bornée à 1.
#[pyfunction]
fn kelly_fraction(edge_bi: f64, variance_bi2: f64) -> PyResult<Option<f64>> {
    Ok(kelly_fraction_native(edge_bi as f32, variance_bi2 as f32).map(f64::from))
}

/// Bande de risque qualitative d'un RoR : "safe", "acceptable", "elevated", "excessive".
#[pyfunction]
fn risk_band(ror: f64) -> PyResult<&'static str> {
    Ok(risk_band_name(risk_band_native(ror as f32)))
}

/// Évaluation complète d'un plan cash, renvoyée comme dict journalisable (spec 004).
#[pyfunction]
#[pyo3(signature = (win_rate_bb_per_100, sigma_bb_per_100, roll_buyins))]
fn assess_cash(
    py: Python<'_>,
    win_rate_bb_per_100: f64,
    sigma_bb_per_100: f64,
    roll_buyins: f64,
) -> PyResult<Py<PyAny>> {
    let a = assess_cash_native(
        win_rate_bb_per_100 as f32,
        sigma_bb_per_100 as f32,
        roll_buyins as f32,
    );
    let dict = PyDict::new(py);
    dict.set_item("format", "cash")?;
    dict.set_item("roll_buyins", a.roll_buyins)?;
    dict.set_item("ror", a.ror.map(f64::from))?;
    dict.set_item("risk_band", a.risk_band.map(risk_band_name))?;
    dict.set_item("kelly", a.kelly.map(f64::from))?;
    dict.set_item(
        "bankroll_for_1pct_ror",
        a.bankroll_for_1pct_ror.map(f64::from),
    )?;
    Ok(dict.into())
}

/// Verdict de session : `None` si la session continue, sinon le motif d'arrêt.
///
/// `max_hands_per_day = 0` désactive le plafond journalier.
#[pyfunction]
#[pyo3(signature = (
    hours_played,
    profit_loss_buyins,
    max_hours = 4.0,
    stop_loss_buyins = 3.0,
    stop_win_buyins = 10.0,
    hands_today = 0,
    max_hands_per_day = 0
))]
fn session_verdict(
    hours_played: f64,
    profit_loss_buyins: f64,
    max_hours: f64,
    stop_loss_buyins: f64,
    stop_win_buyins: f64,
    hands_today: u64,
    max_hands_per_day: u64,
) -> PyResult<Option<&'static str>> {
    let limits = SessionLimits {
        max_hours: max_hours as f32,
        stop_loss_buyins: stop_loss_buyins as f32,
        stop_win_buyins: stop_win_buyins as f32,
        max_hands_per_day,
    };
    Ok(
        match session_verdict_native(
            &limits,
            hours_played as f32,
            hands_today,
            profit_loss_buyins as f32,
        ) {
            SessionVerdict::Continue => None,
            SessionVerdict::Stop(reason) => Some(stop_reason_name(reason)),
        },
    )
}

/// Reserrement bayésien des ranges villain (spec 019).
#[pyfunction]
#[pyo3(signature = (base_range, action_history, street=None, board_texture=None, min_weight=0.35, board_tightening=true))]
fn strategy_update_range(
    base_range: &str,
    action_history: Vec<String>,
    street: Option<i64>,
    board_texture: Option<String>,
    min_weight: f64,
    board_tightening: bool,
) -> PyResult<String> {
    let config = RangeUpdateConfig {
        min_weight,
        board_tightening,
    };
    Ok(update_range_native(
        base_range,
        &action_history,
        street.map(|value| value as i32),
        board_texture.as_deref(),
        config,
    ))
}

/// Normalisation d'une action solveur vers une action légale (spec 019).
#[pyfunction]
fn strategy_normalize_action(
    action_name: Option<String>,
    legal_actions: Vec<String>,
) -> PyResult<String> {
    Ok(normalize_solver_action_native(
        action_name.as_deref(),
        &legal_actions,
    ))
}

/// Sélection GTO / exploitation (spec 019) : renvoie `(action, source)`.
#[pyfunction]
#[pyo3(signature = (legal_actions, gto_action, deviation_cap, exploit_confidence, ev_by_action))]
fn strategy_select_action(
    legal_actions: Vec<String>,
    gto_action: &str,
    deviation_cap: f64,
    exploit_confidence: f64,
    ev_by_action: Option<Vec<(String, f64)>>,
) -> PyResult<(String, String)> {
    let profile = ExploitProfile::from_values(Some(deviation_cap), Some(exploit_confidence));
    let selection =
        select_action_native(&legal_actions, gto_action, profile, ev_by_action.as_deref());
    Ok((selection.action, selection.source.to_string()))
}

/// Porte d'action : renvoie les codes de motif, dans l'ordre (spec 020).
#[pyfunction]
#[pyo3(signature = (action, bet_size, hero_cards_count, board, pot, street, legal_actions, in_hand, state_confidence, max_pot_allowed, present_coords))]
#[allow(clippy::too_many_arguments)]
fn strategy_action_gate(
    action: &str,
    bet_size: Option<f64>,
    hero_cards_count: usize,
    board: Vec<String>,
    pot: Option<f64>,
    street: &str,
    legal_actions: Vec<String>,
    in_hand: bool,
    state_confidence: f64,
    max_pot_allowed: f64,
    present_coords: Vec<String>,
) -> PyResult<Vec<String>> {
    Ok(evaluate_action_gate_native(&GateInput {
        action,
        bet_size,
        hero_cards_count,
        board: &board,
        pot,
        street,
        legal_actions: &legal_actions,
        in_hand,
        state_confidence,
        max_pot_allowed,
        present_coords: &present_coords,
    }))
}

/// Classification d'un état canonique : `[label, motif, motif, ...]` (spec 020).
#[pyfunction]
#[pyo3(signature = (board_len, street, hero_cards_count, pot, legal_action_count, action_buttons_count, state_confidence))]
#[allow(clippy::too_many_arguments)]
fn strategy_validate_state(
    board_len: usize,
    street: &str,
    hero_cards_count: usize,
    pot: f64,
    legal_action_count: usize,
    action_buttons_count: usize,
    state_confidence: f64,
) -> PyResult<Vec<String>> {
    let (label, reasons) = validate_state_native(
        board_len,
        street,
        hero_cards_count,
        pot,
        legal_action_count,
        action_buttons_count,
        state_confidence,
    );
    let mut out = vec![label];
    out.extend(reasons);
    Ok(out)
}

/// `.pot` chute sous 5 au changement de main (spec 020).
#[pyfunction]
fn strategy_is_possible_new_hand_pot(old_pot: f64, new_ocr_pot: f64) -> PyResult<bool> {
    Ok(is_possible_new_hand_pot_native(old_pot, new_ocr_pot))
}

/// Le board a raccourci : réinitialisation possible (spec 020).
#[pyfunction]
fn strategy_is_possible_board_reset(
    old_board: Vec<String>,
    new_board: Vec<String>,
) -> PyResult<bool> {
    Ok(is_possible_board_reset_native(&old_board, &new_board))
}

/// Les deux boards ne diffèrent que d'une carte (spec 020).
#[pyfunction]
fn strategy_is_same_hand_board_transition(
    old_board: Vec<String>,
    new_board: Vec<String>,
) -> PyResult<bool> {
    Ok(is_same_hand_board_transition_native(&old_board, &new_board))
}

/// Promotion de rue exigeant une confirmation multi-frame (spec 020).
#[pyfunction]
fn strategy_requires_multiframe_confirm(
    current_street: &str,
    candidate_street: &str,
    current_board: Vec<String>,
    new_board: Vec<String>,
) -> PyResult<bool> {
    Ok(requires_multiframe_street_confirmation_native(
        current_street,
        candidate_street,
        &current_board,
        &new_board,
    ))
}

/// Chute de stack assez grande pour exiger une seconde frame (spec 020).
#[pyfunction]
fn strategy_is_suspect_stack_drop(
    current_stack: f64,
    clean_stack: f64,
    pot: f64,
) -> PyResult<bool> {
    Ok(is_suspect_stack_drop_native(
        current_stack,
        clean_stack,
        pot,
    ))
}

/// Filtre les cartes fantômes selon la rue (spec 020).
#[pyfunction]
fn strategy_validate_board_cards(stage: &str, cards: Vec<String>) -> PyResult<Vec<String>> {
    Ok(validate_board_cards_native(stage, &cards))
}

/// Coordonnées requises par action (spec 020).
#[pyfunction]
fn strategy_required_coordinates(action_name: &str) -> PyResult<Vec<String>> {
    Ok(required_coordinates_for_action_native(action_name)
        .into_iter()
        .map(str::to_string)
        .collect())
}

#[pymodule]
fn postflop_solver_py(_py: Python<'_>, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(solve_spot, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_equity, m)?)?;
    m.add_function(wrap_pyfunction!(range_relative_strength, m)?)?;
    m.add_function(wrap_pyfunction!(solve_spot_v2, m)?)?;
    m.add_function(wrap_pyfunction!(measure_best_response_gap, m)?)?;
    m.add_function(wrap_pyfunction!(llm_assist_stub, m)?)?;
    // Spec 004 — moteur de bankroll et de risque (déterministe, sans état).
    m.add_function(wrap_pyfunction!(risk_of_ruin_cash, m)?)?;
    m.add_function(wrap_pyfunction!(risk_of_ruin_mtt, m)?)?;
    m.add_function(wrap_pyfunction!(bankroll_for_target_ror, m)?)?;
    m.add_function(wrap_pyfunction!(probability_of_profit_cash, m)?)?;
    m.add_function(wrap_pyfunction!(probability_of_profit_mtt, m)?)?;
    m.add_function(wrap_pyfunction!(kelly_fraction, m)?)?;
    m.add_function(wrap_pyfunction!(risk_band, m)?)?;
    m.add_function(wrap_pyfunction!(assess_cash, m)?)?;
    m.add_function(wrap_pyfunction!(session_verdict, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_update_range, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_normalize_action, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_select_action, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_action_gate, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_validate_state, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_is_possible_new_hand_pot, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_is_possible_board_reset, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_is_same_hand_board_transition, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_requires_multiframe_confirm, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_is_suspect_stack_drop, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_validate_board_cards, m)?)?;
    m.add_function(wrap_pyfunction!(strategy_required_coordinates, m)?)?;
    Ok(())
}
