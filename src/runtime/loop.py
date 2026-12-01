from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime

import numpy as np

from src.runtime.decision_pipeline import DecisionRequest, DecisionScheduler
from src.vision.models import decode_card_token
from src.vision.table_geometry import DEFAULT_RUNTIME_GEOMETRY, geometry_to_pixel_regions

logger = logging.getLogger("RuntimeLoop")


def _env_truthy(value) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


class RuntimeLoop:
    def __init__(self, controller, session_manager=None) -> None:
        object.__setattr__(self, "controller", controller)
        self.session_manager = session_manager

    def __setattr__(self, name: str, value) -> None:
        if name == "controller":
            object.__setattr__(self, name, value)
            return
        setattr(self.controller, name, value)

    def __getattr__(self, name: str):
        return getattr(self.controller, name)

    async def _maybe_session_micro_pause(self) -> None:
        """Rythme de session léger : pause probabiliste entre les mains (Phase 5)."""
        profile = getattr(getattr(self, "action_controller", None), "profile", None)
        if profile is None:
            return
        try:
            pause_s = profile.sample_session_micro_pause()
        except Exception as exc:
            logger.debug("Session rhythm indisponible : %s", exc)
            return
        if not pause_s or pause_s <= 0:
            return
        logger.info("SESSION_RHYTHM | micro-pause de %.1fs entre les mains.", pause_s)
        try:
            self._push_runtime_event("session", "micro_pause", duration_s=round(pause_s, 2))
        except Exception:
            pass
        await asyncio.sleep(pause_s)

    def _sync_session_bankroll(self) -> None:
        """Alimente le SessionManager depuis l'état réel de la table (spec 016).

        La bankroll suivie est le stack du héros : c'est la seule grandeur
        monétaire exposée par le runtime. Elle est initialisée au premier
        stack observé, puis mise à jour à chaque frame ; la grosse blinde
        vient de l'ActionController (résolution par site + titre de fenêtre).
        """
        session_manager = getattr(self, "session_manager", None)
        if session_manager is None:
            return
        tracker = getattr(self, "tracker", None)
        hero = None
        if tracker is not None:
            hero = next((p for p in tracker.players.values() if p.is_hero), None)
        hero_stack = float(getattr(hero, "current_stack", 0.0) or 0.0)
        if hero_stack <= 0.0:
            return
        try:
            big_blind = int(
                getattr(getattr(self, "action_controller", None), "resolve_big_blind", lambda: 0)()
                or 0
            )
        except Exception:
            big_blind = 0
        if big_blind <= 0:
            big_blind = 100  # repli neutre : 100 unités par cave
        if session_manager.starting_bankroll <= 0.0:
            session_manager.initialize_session(hero_stack, float(big_blind))
            logger.info(
                "SESSION | bankroll initialisée à %.2f (BB=%d, limites %.1fh / -%.1fBI / +%.1fBI)",
                hero_stack,
                big_blind,
                session_manager.limits.max_hours,
                session_manager.limits.stop_loss_buyins,
                session_manager.limits.stop_win_buyins,
            )
        else:
            session_manager.update_bankroll_from_state(hero_stack, float(big_blind))

    def _current_effective_stack(self) -> float:
        """Tapis effectif courant, avec repli sur le dernier état canonique résolu."""
        tracker = getattr(self, "tracker", None)
        try:
            if tracker is not None:
                stack = float(tracker.get_effective_stack() or 0.0)
                if stack > 0.0:
                    return stack
        except Exception as exc:
            logger.debug("Session limits: tapis effectif indisponible: %s", exc)

        snapshot = getattr(self, "last_canonical_spot_snapshot", None) or {}
        if not snapshot.get("hero_cards"):
            return 0.0
        try:
            for player in snapshot.get("players") or ():
                data = player if isinstance(player, dict) else dict(getattr(player, "__dict__", {}))
                if data.get("is_hero"):
                    return max(0.0, float(data.get("stack") or data.get("current_stack") or 0.0))
        except Exception as exc:
            logger.debug("Session limits: stack canonique indisponible: %s", exc)
        return 0.0

    def _hours_played(self) -> float:
        session_manager = getattr(self, "session_manager", None)
        start_time = getattr(session_manager, "start_time", None)
        if start_time is None:
            return 0.0
        return max(0.0, (datetime.now() - start_time).total_seconds() / 3600.0)

    def _check_session_limits(self) -> bool:
        """Disjoncteur de session (durée, plafond de mains, stop-loss, stop-win).

        Appelé après chaque main résolue ; ne bloque jamais la boucle de
        décision. Renvoie True si la session vient d'être arrêtée.
        """
        session_manager = getattr(self, "session_manager", None)
        if session_manager is None or not bool(getattr(session_manager, "is_active", True)):
            return False

        # Synchronise la bankroll de session depuis l'état réel (hors main :
        # pendant une main, le stack affiché baisse avec les mises engagées et
        # déclencherait un faux stop-loss).
        snapshot = getattr(self, "last_tracker_snapshot", None) or {}
        street = str(snapshot.get("street") or "").strip().upper()
        if not street or street == "IDLE":
            self._sync_session_bankroll()

        effective_stack = self._current_effective_stack()
        profit_loss_buyins = 0.0
        profit_loss_fn = getattr(session_manager, "_profit_loss_buyins", None)
        if callable(profit_loss_fn):
            try:
                profit_loss_buyins = float(profit_loss_fn())
            except Exception as exc:
                logger.debug("Session limits: profit/perte indisponible: %s", exc)
                profit_loss_buyins = 0.0

        try:
            should_stop = bool(
                session_manager.check_safety_limits(
                    hours_played=self._hours_played(),
                    profit_loss_buyins=profit_loss_buyins,
                    hands_today=int(getattr(session_manager, "hands_played", 0) or 0),
                )
            )
        except Exception as exc:
            logger.error("Session limits: échec de la vérification: %s", exc)
            return False

        if not should_stop:
            return False

        reason = getattr(session_manager, "shutdown_reason", "") or "limite de session atteinte"
        logger.info(
            "SESSION DISSOLUÉE — %s (effective_stack=%.2f, P/L=%.2f caves)",
            reason,
            effective_stack,
            profit_loss_buyins,
        )
        self._trigger_session_shutdown()
        return True

    def _trigger_session_shutdown(self) -> None:
        session_manager = getattr(self, "session_manager", None)
        reason = (
            getattr(session_manager, "shutdown_reason", "unknown") if session_manager else "unknown"
        )
        logger.error("🛑 DISJONCTEUR DE SESSION activé : %s", reason)
        self.is_running = False
        try:
            self._push_runtime_event("lifecycle", "session_stopped", reason=reason)
        except Exception:
            pass

    @staticmethod
    def _build_decision_spot_key(canonical_state, primary_villain, effective_stack) -> str:
        """Clé de spot pour le pipeline de décision (fraîcheur du clic, Phase 1.3)."""
        villain = getattr(primary_villain, "name", None) or str(primary_villain)
        parts = [
            str(getattr(canonical_state, "street", "")),
            str(round(float(getattr(canonical_state, "pot", 0.0) or 0.0), 2)),
            ",".join(str(c) for c in getattr(canonical_state, "hero_cards", ()) or ()),
            ",".join(str(c) for c in getattr(canonical_state, "board", ()) or ()),
            ",".join(str(a) for a in getattr(canonical_state, "legal_actions", ()) or ()),
            villain,
            str(round(float(effective_stack or 0.0), 2)),
        ]
        return "|".join(parts)

    async def _handle_decision_flow_result(self, flow_result) -> None:
        """Post-traitement partagé (séquentiel) d'un résultat de gate flow."""
        # Micro-pause de session : uniquement après une exécution confirmée
        # (settle ok), hors des gardes same_spot.
        execution_summary = dict(getattr(self, "last_decision_summary", {}) or {}).get(
            "execution", {}
        )
        if execution_summary.get("status") == "executed" and bool(
            (execution_summary.get("settle") or {}).get("settled")
        ):
            await self._maybe_session_micro_pause()

        gate_result = getattr(flow_result, "get", lambda *_a, **_k: None)("gate_result")
        if gate_result is not None and not getattr(gate_result, "allowed", False):
            logger.warning(
                "Action live bloquee par le gate: %s",
                getattr(gate_result, "to_dict", lambda: gate_result)(),
            )

    async def _on_parallel_decision_result(
        self, request: DecisionRequest, flow_result, decision_ms: float
    ) -> None:
        """Callback du worker parallèle (Phase 1) : mêmes effets que le chemin
        séquentiel + journal bout-en-bout."""
        await self._handle_decision_flow_result(flow_result)
        scheduler = getattr(self, "_decision_scheduler", None)
        if scheduler is not None:
            metrics = scheduler.metrics_snapshot()
            logger.debug(
                "DECISION_PIPELINE | spot=%s decision_ms=%.1f end_to_end_ms=%s "
                "published=%s processed=%s stale=%s frames_pending=%s",
                request.spot_key,
                decision_ms,
                metrics.get("end_to_end_ms"),
                metrics.get("published"),
                metrics.get("processed"),
                metrics.get("skipped_stale"),
                metrics.get("frames_during_decision"),
            )

    async def run(self):
        try:
            await self.db.connect()
        except Exception as e:
            logger.error(f"Echec de connexion DB: {e}")

        self._publish_runtime_bridge_state(force=True)
        self._start_runtime_api_process()
        self._push_runtime_event("lifecycle", "api_started", port=self.runtime_api_port)
        self._persist_runtime_metrics_snapshot(force=True)
        self._publish_runtime_bridge_state(force=True)

        capture_region = self._refresh_capture_region(force=True)
        self.camera.start(region=capture_region, hwnd=self.action_controller.hwnd)
        self.is_running = True

        # Phase 1 — pipeline de décision découplé : la boucle publie les spots
        # stabilisés dans une queue (maxsize=1, remplacement) et ne bloque
        # jamais sur le solve/lookup. POKER_SERIAL_DECISION=1 réactive
        # l'ancien comportement séquentiel (debug/A-B).
        self._decision_serial_mode = _env_truthy(os.getenv("POKER_SERIAL_DECISION", ""))
        self._decision_scheduler: DecisionScheduler | None = None
        flow_callable = getattr(self, "_run_decision_gate_flow", None)
        if not self._decision_serial_mode and callable(flow_callable):
            self._decision_scheduler = DecisionScheduler(
                flow_callable,
                max_decision_age_s=float(getattr(self, "_max_decision_age_s", 2.0) or 2.0),
                on_result=self._on_parallel_decision_result,
            )
            self._decision_scheduler.start()

        logger.info("SuperBot 2026 demarre. API Locale sur le port %s.", self.runtime_api_port)
        self._push_runtime_event("lifecycle", "bot_started")
        self._publish_runtime_bridge_state(force=True)

        try:
            while self.is_running:
                try:
                    loop_started_at = time.monotonic()
                    self._set_loop_stage("process_bridge_commands", publish=True)
                    self._process_bridge_commands()
                    # Disjoncteur de session (spec 016) : contrôlé en TÊTE de
                    # boucle, entre deux frames, pour qu'une limite de durée ou
                    # de mains s'applique aussi quand aucune main n'aboutit
                    # (debounce, frame stale, pause opérateur).
                    if self._check_session_limits():
                        break
                    if self._operator_action_mode() == "paused":
                        self._set_loop_stage("paused", publish=True)
                        # Reset de la dérive de fatigue pendant la pause opérateur.
                        profile = getattr(getattr(self, "action_controller", None), "profile", None)
                        if profile is not None:
                            try:
                                profile.reset_session_clock()
                            except Exception:
                                pass
                        self._publish_runtime_bridge_state()
                        await asyncio.sleep(0.1)
                        continue

                    self._set_loop_stage("capture_frame", publish=True)
                    self._refresh_capture_region()
                    frame = self.camera.get_latest_frame()
                    if frame is None:
                        self._publish_runtime_bridge_state()
                        await asyncio.sleep(0.01)
                        continue
                    if isinstance(frame, np.ndarray):
                        self.last_valid_frame = frame.copy()
                    frame_acquired_at = time.monotonic()
                    fast_pot_snapshot = {}
                    turn_probe_snapshot = {}
                    try:
                        pot_box = geometry_to_pixel_regions(frame, DEFAULT_RUNTIME_GEOMETRY).get(
                            "pot"
                        )
                        fast_pot_snapshot = self.frame_pipeline._read_live_pot_fast(
                            frame, tuple(int(value) for value in (pot_box or (0, 0, 0, 0)))
                        )
                    except Exception:
                        fast_pot_snapshot = {}
                    if fast_pot_snapshot:
                        self._update_fast_pot_snapshot(fast_pot_snapshot)
                    try:
                        probe = getattr(self, "pixel_probe", None)
                        turn_probe_snapshot = {
                            "is_our_turn": bool(probe and probe.is_our_turn(frame)),
                            "observed_at_monotonic": time.monotonic(),
                            "source": "FastPixelProbe",
                        }
                    except Exception:
                        turn_probe_snapshot = {
                            "is_our_turn": False,
                            "observed_at_monotonic": time.monotonic(),
                            "source": "FastPixelProbe",
                            "error": "probe_failed",
                        }
                    self._last_turn_probe_snapshot = dict(turn_probe_snapshot)

                    self._set_loop_stage("process_frame", publish=True)
                    detector_started_at = time.monotonic()
                    state = await self._process_frame(frame)
                    state_action_buttons = list(getattr(state, "action_buttons", []) or [])
                    state_hero_cards = list(getattr(state, "hero_cards", []) or [])

                    hitl = getattr(self, "hitl", None)
                    if hitl and not hitl.is_waiting_for_human:
                        action_labels = {
                            str(button.class_name or "").lower() for button in state_action_buttons
                        }
                        has_turn_layout = "fold_button" in action_labels and bool(
                            action_labels.intersection(
                                {
                                    "call_button",
                                    "check_button",
                                    "bet_button",
                                    "raise_button",
                                    "all_in_call_button",
                                }
                            )
                        )
                        probe_detects_turn = bool(turn_probe_snapshot.get("is_our_turn", False))
                        resolved_hero_cards = tuple(
                            card
                            for card in (
                                decode_card_token(button.class_name) for button in state_hero_cards
                            )
                            if card
                        )
                        # Seulement déclencher HITL si YOLO ET le Tracker ont perdu les cartes
                        tracker_has_cards = (
                            hasattr(self, "tracker")
                            and len(getattr(self.tracker, "hero_cards", [])) == 2
                        )
                        if (has_turn_layout or probe_detects_turn) and len(
                            resolved_hero_cards
                        ) != 2:
                            if not tracker_has_cards:
                                logger.warning(
                                    "HITL: C'est à notre tour, et aucune carte sauvée par le tracker ! Capture."
                                )
                                await hitl.request_intervention_async(
                                    frame,
                                    issue_type="yolo_failure",
                                    reason="Missing hero cards on actionable spot (CRITICAL)",
                                )
                            else:
                                hitl.record_anomaly_silently(
                                    frame,
                                    issue_type="yolo_failure",
                                    reason="Missing hero cards on actionable spot (RESCUED BY TRACKER)",
                                )

                    time_bank_btn = next(
                        (b for b in state_action_buttons if b.class_name == "time_bank_button"),
                        None,
                    )
                    if time_bank_btn:
                        logger.warning(
                            "TIME BANK ONSCREEN -> Clic auto securite pour acheter du temps."
                        )
                        await self.action_controller.click_at(
                            *(int(c) for c in time_bank_btn.center)
                        )
                        await asyncio.sleep(0.5)
                        continue

                    detector_ms = (time.monotonic() - detector_started_at) * 1000.0
                    self._set_loop_stage("convert_state", publish=True)
                    convert_started_at = time.monotonic()
                    observed_canonical_state = self._convert_state_for_tracker(state, frame)
                    if hasattr(observed_canonical_state, "metadata"):
                        observed_metadata = dict(
                            getattr(observed_canonical_state, "metadata", {}) or {}
                        )
                        observed_metadata["turn_probe"] = dict(turn_probe_snapshot)
                        if hasattr(observed_canonical_state, "to_tracker_payload") and hasattr(
                            observed_canonical_state, "spot_id"
                        ):
                            observed_canonical_state = observed_canonical_state.__class__(
                                spot_id=observed_canonical_state.spot_id,
                                street=observed_canonical_state.street,
                                pot=observed_canonical_state.pot,
                                board=observed_canonical_state.board,
                                hero_cards=observed_canonical_state.hero_cards,
                                players=observed_canonical_state.players,
                                legal_actions=observed_canonical_state.legal_actions,
                                action_buttons=observed_canonical_state.action_buttons,
                                state_confidence=observed_canonical_state.state_confidence,
                                metadata=observed_metadata,
                            )
                        elif hasattr(observed_canonical_state, "to_dict"):
                            observed_canonical_state.metadata = observed_metadata
                    convert_ms = (time.monotonic() - convert_started_at) * 1000.0
                    self.last_canonical_spot_snapshot = (
                        observed_canonical_state.to_dict()
                        if hasattr(observed_canonical_state, "to_dict")
                        else {}
                    )
                    tracker_data = (
                        observed_canonical_state.to_tracker_payload()
                        if hasattr(observed_canonical_state, "to_tracker_payload")
                        else {}
                    )
                    decision_ms = 0.0
                    stale_frame = False

                    self._set_loop_stage("tracker_update", publish=True)
                    tracker_started_at = time.monotonic()
                    await self.tracker.update_from_vision(tracker_data)
                    tracker_ms = (time.monotonic() - tracker_started_at) * 1000.0

                    self._set_loop_stage("build_snapshot", publish=True)
                    self.last_tracker_snapshot = self._build_tracker_snapshot(tracker_data)
                    canonical_state = self._build_resolved_runtime_state(observed_canonical_state)
                    if getattr(getattr(self, "observation_dataset", None), "enabled", False):
                        asyncio.create_task(
                            self._capture_observation_dataset_sample_async(
                                frame, observed_canonical_state, state
                            )
                        )
                    self._log_live_details(canonical_state, state)
                    self._record_runtime_transition(self.last_tracker_snapshot)
                    actionable_spot = len(canonical_state.hero_cards) == 2 and bool(
                        canonical_state.legal_actions
                    )

                    if actionable_spot:
                        # --- OCR Debouncing Logging & Checks ---
                        current_debounce_hash = hash(
                            (
                                canonical_state.street,
                                canonical_state.pot,
                                tuple(canonical_state.hero_cards),
                                tuple(canonical_state.board),
                                tuple(canonical_state.legal_actions),
                            )
                        )

                        _debounce_state_hash = getattr(self, "_debounce_state_hash", None)
                        _debounce_start_time = getattr(self, "_debounce_start_time", 0.0)

                        if _debounce_state_hash != current_debounce_hash:
                            self._debounce_state_hash = current_debounce_hash
                            self._debounce_start_time = time.monotonic()
                            logger.info("Debouncing: Nivellement OCR, attente de stabilite...")
                            self._publish_runtime_bridge_state()
                            await asyncio.sleep(
                                float(getattr(self, "_live_debounce_reset_sleep_s", 0.03) or 0.03)
                            )
                            continue

                        # Si l'etat n'a pas change depuis une courte fenetre, il est considere comme stable.
                        if time.monotonic() - _debounce_start_time < float(
                            getattr(self, "_live_debounce_stable_window_s", 0.12) or 0.12
                        ):
                            await asyncio.sleep(
                                float(getattr(self, "_live_debounce_poll_sleep_s", 0.02) or 0.02)
                            )
                            continue

                        self._set_loop_stage("decision_context", publish=True)
                        # Dernier point où la frame est encore fraîche : entrée de boucle
                        frame_age_s = max(0.0, time.monotonic() - frame_acquired_at)
                        capture_context_recently_changed = bool(
                            getattr(self, "_capture_context_recently_changed", lambda: False)()
                        )
                        if (
                            frame_age_s > self._max_live_frame_age_s
                            and not capture_context_recently_changed
                        ):
                            stale_frame = True
                            self._handle_stale_live_frame(canonical_state, frame_age_s)
                        else:
                            gate_tracker_snapshot = self._build_gate_tracker_snapshot(
                                canonical_state
                            )
                            self.last_tracker_snapshot = dict(gate_tracker_snapshot)
                            primary_villain, effective_stack = self._resolve_live_decision_context(
                                canonical_state
                            )

                            if primary_villain and effective_stack > 0:
                                self._set_loop_stage("decision_gate_flow", publish=True)
                                flow_kwargs = {
                                    "canonical_state": canonical_state,
                                    "state": state,
                                    "primary_villain": primary_villain,
                                    "effective_stack": effective_stack,
                                    "gate_tracker_snapshot": gate_tracker_snapshot,
                                    "frame_age_ms": frame_age_s * 1000.0,
                                }
                                if (
                                    self._decision_scheduler is not None
                                    and not self._decision_serial_mode
                                ):
                                    # Phase 1 — publication asynchrone : la boucle
                                    # repart immédiatement ingérer la frame suivante.
                                    spot_key = self._build_decision_spot_key(
                                        canonical_state, primary_villain, effective_stack
                                    )
                                    self._decision_scheduler.publish(
                                        DecisionRequest(
                                            spot_key=spot_key,
                                            enqueued_monotonic=time.monotonic(),
                                            payload=flow_kwargs,
                                        )
                                    )
                                    last = self._decision_scheduler.last_decision_ms
                                    decision_ms = float(last) if last is not None else 0.0
                                else:
                                    decision_started_at = time.monotonic()
                                    flow_result = await self._run_decision_gate_flow(**flow_kwargs)
                                    decision_ms = (time.monotonic() - decision_started_at) * 1000.0
                                    await self._handle_decision_flow_result(flow_result)
                            else:
                                self._clear_live_decision_summary(canonical_state)
                                self.last_decision_summary["execution"] = {
                                    "status": "idle",
                                    "reason": "decision_context_unavailable",
                                }
                                logger.warning(
                                    "DECISION | skipped reason=decision_context_unavailable street=%s hero=%s legal=%s",
                                    canonical_state.street,
                                    self._format_log_cards(canonical_state.hero_cards),
                                    self._format_log_list(canonical_state.legal_actions),
                                )
                    else:
                        self._clear_live_decision_summary(canonical_state)
                        if canonical_state.street == "IDLE":
                            self._clear_live_execution_guard()
                    self._persist_runtime_metrics_snapshot()
                    total_ms = (time.monotonic() - loop_started_at) * 1000.0
                    timing_reference_at = frame_acquired_at
                    frame_age_ms = max(0.0, (time.monotonic() - timing_reference_at) * 1000.0)
                    self._log_loop_timing(
                        canonical_state=canonical_state,
                        frame_age_ms=frame_age_ms,
                        detector_ms=detector_ms,
                        convert_ms=convert_ms,
                        decision_ms=decision_ms,
                        tracker_ms=tracker_ms,
                        total_ms=total_ms,
                        stale_frame=stale_frame,
                    )

                    self._set_loop_stage("publish_state", publish=True)
                    self._publish_runtime_bridge_state()
                    # Le disjoncteur est contrôlé en tête de boucle (spec 016) :
                    # une seule vérification par itération suffit, et il couvre
                    # aussi les itérations sans main résolue.
                    await asyncio.sleep(self._get_live_loop_sleep_interval(actionable_spot))

                except Exception as loop_err:
                    try:
                        import traceback as _tb_mod

                        loop_traceback = "".join(
                            _tb_mod.format_exception(
                                type(loop_err), loop_err, loop_err.__traceback__
                            )
                        )[-4000:]
                    except Exception:
                        loop_traceback = ""
                    loop_stage = str(getattr(self.controller, "_loop_stage", "") or "")
                    # _loop_stage est posé sur le contrôleur par _set_loop_stage ;
                    # lecture explicite (pas via le wrapper) pour figer l'attribution.
                    logger.error(
                        "Erreur mineure dans l'analyse: %s (stage=%s)",
                        loop_err,
                        loop_stage,
                    )
                    if loop_traceback:
                        logger.debug(
                            "loop_error traceback (stage=%s):\n%s", loop_stage, loop_traceback
                        )
                    self._push_incident(
                        "loop_error",
                        severity="error",
                        error=str(loop_err),
                        error_type=type(loop_err).__name__,
                        loop_stage=loop_stage,
                        traceback=loop_traceback,
                    )
                    self._push_runtime_event(
                        "error",
                        "loop_error",
                        error=str(loop_err),
                        error_type=type(loop_err).__name__,
                        loop_stage=loop_stage,
                    )
                    self._persist_runtime_metrics_snapshot(force=True)
                    self._publish_runtime_bridge_state(force=True)
                    await asyncio.sleep(1.0)

        except asyncio.CancelledError:
            logger.info("Fermeture demandee.")
        except Exception as e:
            logger.critical(f"Erreur FATALE: {e}")
            self._push_incident("fatal_error", severity="critical", error=str(e))
            self._push_runtime_event("error", "fatal_error", error=str(e))
            self._persist_runtime_metrics_snapshot(force=True)
            self._publish_runtime_bridge_state(force=True)
        finally:
            self.is_running = False
            scheduler = getattr(self, "_decision_scheduler", None)
            if scheduler is not None:
                await scheduler.stop()
            self._push_runtime_event("lifecycle", "bot_stopped")
            self._persist_runtime_metrics_snapshot(force=True)
            self._publish_runtime_bridge_state(force=True)
            self.camera.stop()
            self._stop_runtime_api_process()
            await self.db.close()
            logger.info("Arret complet effectue.")
