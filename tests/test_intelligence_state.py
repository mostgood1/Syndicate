from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import time

from flask import Flask

import pipeline.intelligence_state as intelligence_state_module
from syndicate.features.shared import refresh_state_store
from pipeline.intelligence_state import IntelligenceSnapshot
from pipeline.intelligence_state import IntelligenceStateService
from pipeline.intelligence_state import _payload_key
from syndicate.features.intelligence import candidate_identity_key
from syndicate.features.intelligence import collect_candidates_with_fallback_merge
from pipeline.intelligence_state import read_intelligence_board_state
from pipeline.intelligence_state import read_latest_intelligence_board_state
from pipeline.intelligence_state import write_intelligence_board_state
from pipeline.intelligence_state import write_latest_intelligence_state
from pipeline.intelligence_state import slice_intelligence_board_state_for_request
from syndicate.features.shared.refresh_state_store import KeyValuePayloadTooLarge
from syndicate.app import create_app
import syndicate.blueprints.intelligence as intelligence_module
from syndicate.blueprints.intelligence import intelligence_bp
from syndicate.blueprints.intelligence import intelligence_portfolio_event_api
from syndicate.blueprints.intelligence import intelligence_status_api
from syndicate.blueprints.intelligence import intelligence_query_api


class IntelligenceStateTests(unittest.TestCase):
    def test_start_queues_default_payload_when_persisted_snapshot_is_stale(self) -> None:
        service = IntelligenceStateService()
        stale_snapshot = IntelligenceSnapshot(
            key=_payload_key({"question": "top edges today", "date": "2026-06-29"}),
            payload={"question": "top edges today", "date": "2026-06-29"},
            response={"ok": True, "response": {"selected_date": "2026-06-29"}},
            computed_at="2026-06-29T12:00:00Z",
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[stale_snapshot.key] = stale_snapshot
        service._latest_key = stale_snapshot.key

        with patch.object(service, "_load_persisted_state_locked") as mocked_load, patch.object(
            service,
            "_background_loop",
            return_value=None,
        ), patch.object(service, "_enqueue_locked") as mocked_enqueue, patch.object(
            intelligence_state_module,
            "central_today_iso",
            return_value="2026-07-04",
        ):
            started = service.start()

        self.assertTrue(started)
        mocked_load.assert_called_once()
        mocked_enqueue.assert_called_once()
        self.assertEqual(mocked_enqueue.call_args.args[0]["date"], "2026-07-04")

    def test_read_latest_response_does_not_enqueue_work(self) -> None:
        service = IntelligenceStateService()
        snapshot = IntelligenceSnapshot(
            key="abc",
            payload={"question": "top edges today"},
            response={"ok": True, "response": {"recommendations": []}},
            # Fresh (not stale): this test is about the cache-hit path skipping
            # _enqueue_locked, not about staleness -- see
            # test_start_queues_default_payload_when_persisted_snapshot_is_stale
            # for that behavior.
            computed_at=intelligence_state_module._utc_now(),
            source_fingerprint="fingerprint-1",
        )
        service._snapshots["abc"] = snapshot
        service._latest_key = "abc"

        with patch.object(service, "_enqueue_locked") as mocked_enqueue:
            response = service.read_latest_response({"question": "top edges today"})

        self.assertEqual(response, {"ok": True, "response": {"recommendations": []}})
        mocked_enqueue.assert_not_called()

    def test_read_latest_response_does_not_fall_back_to_other_dates(self) -> None:
        service = IntelligenceStateService()
        snapshot = IntelligenceSnapshot(
            key=_payload_key({"question": "top edges today", "date": "2026-06-15"}),
            payload={"question": "top edges today", "date": "2026-06-15"},
            response={"ok": True, "response": {"selected_date": "2026-06-15", "recommendations": []}},
            # Fresh: this test is about date-mismatch rejection, not staleness
            # -- a stale snapshot would fall through to a real (unmocked) sync
            # attempt below instead of hitting the date check being tested.
            computed_at=intelligence_state_module._utc_now(),
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[snapshot.key] = snapshot
        service._latest_key = snapshot.key

        response = service.read_latest_response({"question": "top edges today", "date": "2026-06-17"})

        self.assertIsNone(response)

    def test_read_latest_response_rejects_dateless_latest_that_actually_computed_a_different_date(self) -> None:
        # Confirmed live 2026-07-27: the background loop's own recurring
        # "default" query payload carries no explicit "date" field (a
        # dateless payload is the legitimate "today" default -- see
        # _stale_snapshot_reason), but with look-ahead enabled that same
        # dateless cycle can internally resolve to TOMORROW's date instead
        # -- every sport's context_label read the next day while the stored
        # payload's own "date" field stayed unset. The old guard treated
        # "latest_date is None" as "matches any requested date", so this
        # look-ahead-shifted response silently stood in for an explicit
        # same-day request for hours, serving a WNBA-only board in place of
        # the correct all-sport one.
        service = IntelligenceStateService()
        snapshot = IntelligenceSnapshot(
            key=_payload_key({"question": "top edges today"}),
            payload={"question": "top edges today"},
            response={"ok": True, "response": {"selected_date": "2026-07-28", "recommendations": [{"sport": "WNBA"}]}},
            computed_at=intelligence_state_module._utc_now(),
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[snapshot.key] = snapshot
        service._latest_key = snapshot.key

        response = service.read_latest_response(
            {"question": "top edges today", "date": "2026-07-27"},
            force_refresh=False,
            allow_latest_fallback=False,
        )

        self.assertIsNone(response)

    def test_read_latest_response_still_serves_dateless_latest_that_really_computed_today(self) -> None:
        # Companion to the rejection test above: a dateless "default"
        # snapshot whose response genuinely represents today must still be
        # servable as the latest-key fallback -- the fix only closes the
        # loophole for a MISMATCHED real date, it must not break the common
        # (no look-ahead shift) case.
        service = IntelligenceStateService()
        snapshot = IntelligenceSnapshot(
            key=_payload_key({"question": "top edges today"}),
            payload={"question": "top edges today"},
            response={"ok": True, "response": {"selected_date": "2026-07-27", "recommendations": [{"sport": "MLB"}]}},
            computed_at=intelligence_state_module._utc_now(),
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[snapshot.key] = snapshot
        service._latest_key = snapshot.key

        response = service.read_latest_response(
            {"question": "top edges today", "date": "2026-07-27"},
            force_refresh=False,
            allow_latest_fallback=False,
        )

        self.assertIsNotNone(response)
        self.assertEqual(response.get("response", {}).get("selected_date"), "2026-07-27")

    def test_read_latest_response_rejects_a_direct_key_hit_whose_content_is_a_different_date(self) -> None:
        # Second half of the same bug: production measures central_today_iso()
        # == an explicit same-day request's own date on an ordinary day, so
        # the background loop's dateless "default" cycle and an explicit
        # "date": "2026-07-27" request normalize to the SAME cache key. If
        # that key's stored payload nominally says "2026-07-27" (matching)
        # but its response content actually represents 2026-07-28 (a
        # look-ahead-shifted compute that ran under a same-day key), the
        # payload-date check alone says "matches, serve it" -- only checking
        # the response's own real selected_date catches this. Confirmed live
        # 2026-07-27: this exact shape (direct key hit, matching payload
        # date, mismatched response date) is what kept serving MLB's board
        # as a WNBA-only, tomorrow-dated snapshot even after the latest_key
        # fallback guard above was deployed -- a direct hit never reaches
        # that fallback code at all.
        service = IntelligenceStateService()
        payload = {"question": "top edges today", "date": "2026-07-27"}
        snapshot = IntelligenceSnapshot(
            key=_payload_key(payload),
            payload=dict(payload),
            response={"ok": True, "response": {"selected_date": "2026-07-28", "recommendations": [{"sport": "WNBA"}]}},
            computed_at=intelligence_state_module._utc_now(),
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[snapshot.key] = snapshot
        service._latest_key = snapshot.key

        response = service.read_latest_response(dict(payload), force_refresh=False, allow_latest_fallback=False)

        self.assertIsNone(response)

    def test_read_latest_response_does_not_fall_back_to_other_sport(self) -> None:
        service = IntelligenceStateService()
        mlb_payload = {
            "question": "top edges today",
            "date": "2026-07-07",
            "mode": "recommendation",
            "sport": "mlb",
            "game_state": "all",
            "timing": "all",
            "limit": 5,
            "include_props": True,
            "include_games": True,
        }
        snapshot = IntelligenceSnapshot(
            key=_payload_key(mlb_payload),
            payload=dict(mlb_payload),
            response={
                "ok": True,
                "selected_date": "2026-07-07",
                "recommendations": [{"sport": "MLB", "name": "Play 1"}],
                "top_opportunities": [{"sport": "MLB", "name": "Play 1"}],
                "board_contract": {"cards": [{"sport": "mlb", "name": "Play 1"}]},
            },
            computed_at="2026-07-07T00:00:00Z",
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[snapshot.key] = snapshot
        service._latest_key = snapshot.key

        response = service.read_latest_response(
            {
                "question": "top edges today",
                "date": "2026-07-07",
                "mode": "recommendation",
                "sport": "wnba",
                "game_state": "all",
                "timing": "all",
                "limit": 5,
                "include_props": True,
                "include_games": True,
            },
            force_refresh=False,
            allow_latest_fallback=False,
        )

        self.assertIsNone(response)

    def test_read_latest_response_can_opt_into_latest_fallback(self) -> None:
        service = IntelligenceStateService()
        snapshot = {
            "key": _payload_key({"question": "top edges today", "date": "2026-06-15"}),
            "payload": {"question": "top edges today", "date": "2026-06-15"},
            "response": {
                "ok": True,
                "selected_date": "2026-06-15",
                "response": {"selected_date": "2026-06-15", "recommendations": [{"name": "Play 1"}]},
            },
            "computed_at": "2026-06-10T17:31:00Z",
            "source_fingerprint": "fingerprint-1",
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "reports" / "intelligence" / "query_state_cache.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            refresh_state_store.write_json_file(
                state_path,
                {
                    "latest_key": snapshot["key"],
                    "updated_at": "2026-06-10T17:31:00Z",
                    "snapshots": {snapshot["key"]: snapshot},
                },
            )

            with patch.object(intelligence_state_module, "STATE_PATH", state_path):
                response = service.read_latest_response(
                    {"question": "top edges today", "date": "2026-06-17"},
                    allow_latest_fallback=True,
                )

        self.assertIsNotNone(response)
        self.assertEqual(response.get("selected_date"), "2026-06-15")
        self.assertEqual(len(response.get("response", {}).get("recommendations", [])), 1)

    def test_board_snapshot_reader_skips_mismatched_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            fake_snapshot_path = Path(tmp_dir) / "reports" / "intelligence" / "board_snapshot.json"
            with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", fake_snapshot_path):
                refresh_state_store.write_json_file(
                    fake_snapshot_path,
                    {
                        "latest_key": "abc",
                        "updated_at": "2026-06-10T17:31:00Z",
                        "response": {
                            "ok": True,
                            "selected_date": "2026-06-15",
                            "top_opportunities": [{"name": "Play 1"}],
                            "analysis": {"recommendations": []},
                        },
                    },
                )

                response = intelligence_state_module.read_latest_intelligence_board_snapshot_response(
                    {"question": "top edges today", "date": "2026-06-17"}
                )

        self.assertIsNone(response)

    def test_board_snapshot_reader_falls_back_to_latest_non_empty_daily_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            reports_root = Path(tmp_dir) / "reports"
            current_snapshot_path = reports_root / "intelligence" / "board_snapshot.json"
            daily_snapshot_path = reports_root / "intelligence" / "board_snapshot_2026_07_04.json"
            refresh_state_store.write_json_file(
                current_snapshot_path,
                {
                    "latest_key": "today-key",
                    "updated_at": "2026-07-05T17:00:00Z",
                    "response": {
                        "ok": True,
                        "selected_date": "2026-07-05",
                        "top_opportunities": [],
                        "analysis": {"recommendations": []},
                    },
                },
            )
            refresh_state_store.write_json_file(
                daily_snapshot_path,
                {
                    "latest_key": "yesterday-key",
                    "updated_at": "2026-07-04T20:45:39Z",
                    "response": {
                        "ok": True,
                        "selected_date": "2026-07-04",
                        "top_opportunities": [{"name": "Play 1"}],
                        "analysis": {"recommendations": [{"name": "Play 1"}]},
                    },
                },
            )

            with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", current_snapshot_path):
                with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                    response = intelligence_module.read_latest_intelligence_state({"question": "top edges today", "date": "2026-07-05"})

        self.assertIsNotNone(response)
        self.assertGreaterEqual(len(response.get("top_opportunities") or []), 1)
        self.assertEqual(int(response.get("candidate_count") or 0), 1)
        self.assertEqual(response.get("state_last_updated"), "2026-07-04T20:45:39Z")

    def test_board_snapshot_reader_accepts_recommendations_only_daily_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            reports_root = Path(tmp_dir) / "reports"
            current_snapshot_path = reports_root / "intelligence" / "board_snapshot.json"
            daily_snapshot_path = reports_root / "intelligence" / "board_snapshot_2026_07_04.json"
            refresh_state_store.write_json_file(
                current_snapshot_path,
                {
                    "latest_key": "today-key",
                    "updated_at": "2026-07-05T17:00:00Z",
                    "response": {
                        "ok": True,
                        "selected_date": "2026-07-05",
                        "top_opportunities": [],
                        "analysis": {"recommendations": []},
                    },
                },
            )
            refresh_state_store.write_json_file(
                daily_snapshot_path,
                {
                    "latest_key": "yesterday-key",
                    "updated_at": "2026-07-04T20:45:39Z",
                    "response": {
                        "ok": True,
                        "selected_date": "2026-07-04",
                        "top_opportunities": [],
                        "recommendations": [{"name": "Play 1"}],
                        "analysis": {"recommendations": [{"name": "Play 1"}]},
                    },
                },
            )

            with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", current_snapshot_path):
                with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                    response = intelligence_module.read_latest_intelligence_state({"question": "top edges today", "date": "2026-07-05"})

        self.assertIsNotNone(response)
        self.assertGreaterEqual(len(response.get("top_opportunities") or []), 1)
        self.assertEqual(int(response.get("candidate_count") or 0), 1)
        self.assertEqual(response.get("state_last_updated"), "2026-07-04T20:45:39Z")

    def test_read_intelligence_state_prefers_daily_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            reports_root = Path(tmp_dir) / "reports"
            legacy_state_path = reports_root / "intelligence" / "intelligence_state.json"
            daily_state_path = reports_root / "intelligence" / "intelligence_state_2026_06_18.json"
            refresh_state_store.write_json_file(
                legacy_state_path,
                {"candidate_count": 1, "top_opportunities": [{"name": "Legacy Play"}]},
            )
            refresh_state_store.write_json_file(
                daily_state_path,
                {"candidate_count": 2, "top_opportunities": [{"name": "Daily Play 1"}, {"name": "Daily Play 2"}]},
            )

            with patch.object(intelligence_state_module, "INTELLIGENCE_STATE_PATH", legacy_state_path):
                with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                    response = intelligence_state_module.read_intelligence_state()

        self.assertIsNotNone(response)
        self.assertEqual(int(response.get("candidate_count") or 0), 2)
        self.assertEqual(response.get("top_opportunities", [])[0]["name"], "Daily Play 1")

    def test_source_state_fingerprint_changes_when_odds_history_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            manifest_path = reports_root / "manifests" / "mlb.json"
            odds_history_path = reports_root / "odds_control_plane" / "odds_history" / "mlb" / "2026-07-03.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            odds_history_path.parent.mkdir(parents=True, exist_ok=True)

            refresh_state_store.write_json_file(
                manifest_path,
                {
                    "sport": "mlb",
                    "last_updated": "2026-07-03T18:00:00Z",
                    "status": "ready",
                    "artifact_paths": [],
                },
            )
            refresh_state_store.write_json_file(
                odds_history_path,
                {
                    "sport": "mlb",
                    "date": "2026-07-03",
                    "updated_at": "2026-07-03T18:00:00Z",
                    "markets": {
                        "market-1": {
                            "last_line": 7.0,
                            "last_odds": -110,
                            "history": [{"current_line": 7.0, "last_odds": -110, "captured_at": "2026-07-03T18:00:00Z"}],
                        }
                    },
                },
            )

            status_payload = {
                "selected_date": "2026-07-03",
                "sports": [{"slug": "mlb", "name": "MLB", "active_today": True}],
            }

            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                with patch("syndicate.features.shared.odds_control_plane.reports_root", return_value=reports_root):
                    with patch("pipeline.intelligence_state.build_intelligence_status", return_value=status_payload):
                        first_service = IntelligenceStateService()
                        first_fingerprint = first_service._source_state_fingerprint("2026-07-03")

            refresh_state_store.write_json_file(
                odds_history_path,
                {
                    "sport": "mlb",
                    "date": "2026-07-03",
                    "updated_at": "2026-07-03T19:00:00Z",
                    "markets": {
                        "market-1": {
                            "last_line": 7.5,
                            "last_odds": -108,
                            "history": [{"current_line": 7.5, "last_odds": -108, "captured_at": "2026-07-03T19:00:00Z"}],
                        }
                    },
                },
            )

            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                with patch("syndicate.features.shared.odds_control_plane.reports_root", return_value=reports_root):
                    with patch("pipeline.intelligence_state.build_intelligence_status", return_value=status_payload):
                        second_service = IntelligenceStateService()
                        second_fingerprint = second_service._source_state_fingerprint("2026-07-03")

        self.assertNotEqual(first_fingerprint, second_fingerprint)

    def test_latest_available_intelligence_date_prefers_daily_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            reports_root = Path(tmp_dir) / "reports"
            daily_snapshot_path = reports_root / "intelligence" / "board_snapshot_2026_07_03.json"
            daily_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            refresh_state_store.write_json_file(
                daily_snapshot_path,
                {
                    "selected_date": "2026-07-03",
                    "response": {"selected_date": "2026-07-03"},
                },
            )

            with patch.object(intelligence_module, "reports_root", return_value=reports_root):
                with patch.object(intelligence_module, "load_artifact_manifests", return_value=[]):
                    latest_date = intelligence_module._latest_available_intelligence_date()

        self.assertEqual(latest_date, "2026-07-03")

    def test_latest_available_intelligence_date_prefers_worker_snapshot_metadata_over_manifest_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            reports_root = Path(tmp_dir) / "reports"
            board_snapshot_path = reports_root / "intelligence" / "board_snapshot.json"
            board_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            refresh_state_store.write_json_file(
                board_snapshot_path,
                {
                    "updated_at": "2026-07-03T21:30:22-05:00",
                    "response": {
                        "top_opportunities": [{"name": "Fresh Play"}],
                    },
                },
            )

            fake_manifest = type(
                "FakeManifest",
                (),
                {
                    "predictions": (),
                    "edges": (),
                    "recommendations": (),
                    "live_data": (),
                },
            )()

            with patch.object(intelligence_module, "reports_root", return_value=reports_root):
                with patch.object(intelligence_module, "load_artifact_manifests", return_value=[fake_manifest]):
                    latest_date = intelligence_module._latest_available_intelligence_date()

        self.assertEqual(latest_date, "2026-07-03")

    def test_read_latest_response_syncs_shared_backend_state(self) -> None:
        service = IntelligenceStateService()
        cached_response = {"ok": True, "response": {"recommendations": [{"name": "Play 1"}]}}

        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {
                "SYNDICATE_REFRESH_STATE_BACKEND": "keyvalue",
                "SYNDICATE_REFRESH_STATE_URL": "redis://example",
                "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports"),
            },
            clear=False,
        ):
            fake_state_path = Path(tmp_dir) / "reports" / "intelligence" / "query_state_cache.json"
            with patch.object(intelligence_state_module, "STATE_PATH", fake_state_path):
                with patch("syndicate.features.shared.refresh_state_store._get_keyvalue_client") as mocked_client_factory:
                    fake_client = type(
                        "FakeClient",
                        (),
                        {
                            "store": {},
                            "get": lambda self, key: self.store.get(key),
                            # `ex` is not optional decoration. `50a093b9`
                            # (2026-07-31, "Add TTL + reclaim sweep for the
                            # keyvalue backend") made
                            # refresh_state_store.write_json_file call
                            # client.set(key, value, ex=ttl_seconds) on every
                            # keyvalue-backed path. This fake's signature was
                            # never widened, so it raised TypeError inside
                            # _execute_keyvalue_operation -- which is not a
                            # ConnectionError/TimeoutError, so it is not
                            # retried, it is re-raised -- and this test had
                            # been red on a clean checkout ever since. The
                            # equivalent fake in
                            # tests/test_refresh_state_store.py:26 has taken
                            # `ex` since that commit; this inline one was
                            # missed. Accepted and deliberately IGNORED: this
                            # test covers the shared-backend sync path, and
                            # TTL/expiry semantics belong to
                            # test_refresh_state_store.py, not here.
                            "set": lambda self, key, value, ex=None: self.store.__setitem__(key, str(value)) or True,
                            "exists": lambda self, key: 1 if key in self.store else 0,
                        },
                    )()
                    mocked_client_factory.return_value = fake_client
                    refresh_state_store.write_json_file(
                        fake_state_path,
                        {
                            "latest_key": "abc",
                            "snapshots": {
                                "abc": {
                                    "key": "abc",
                                    "payload": {"question": "top edges today"},
                                    "response": cached_response,
                                    "computed_at": "2026-06-10T17:31:00Z",
                                    "source_fingerprint": "fingerprint-1",
                                }
                            },
                        },
                    )

                    response = service.read_latest_response({"question": "top edges today"})

        self.assertEqual(response, cached_response)

    def test_read_latest_response_avoids_forced_sync_when_force_refresh_is_false(self) -> None:
        service = IntelligenceStateService()

        with patch.object(service, "_sync_persisted_state_locked") as mocked_sync:
            response = service.read_latest_response({"question": "top edges today"}, force_refresh=False)

        self.assertIsNone(response)
        mocked_sync.assert_called_once_with(force=False)

    def test_query_endpoint_reads_cached_state_only(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        cached_response = {
            "ok": True,
            "last_updated": "2026-06-11T16:00:00Z",
            "candidate_pool": {"candidates": [{"name": "Play 1"}, {"name": "Play 2"}]},
            "top_opportunities": [{"name": "Play 1"}, {"name": "Play 2"}],
            "by_sport": {},
            "board_contract": {"schema": "intelligence_board_v1", "lane_counts": {"live": 1, "pregame": 0}, "active_lanes": ["live"], "cards": []},
            "analysis": {"recommendations": [{"name": "Play 1"}, {"name": "Play 2"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "top edges today", "force_refresh": True},
        ):
            # force_refresh=True only "reads cached state only" on the
            # Render-hosted branch (queues a background refresh, serves
            # cache immediately) -- on the non-hosted branch it triggers a
            # real synchronous recompute instead. Mock hosted=True so this
            # test actually exercises what its name says, instead of
            # accidentally running the full (very slow) live pipeline.
            with patch("syndicate.blueprints.intelligence._is_hosted_request", return_value=True), patch(
                "syndicate.blueprints.intelligence._safe_queue_intelligence_state_refresh"
            ), patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(cached_response)), patch(
                "syndicate.blueprints.intelligence._cached_intelligence_response_with_source",
                return_value=(dict(cached_response), "snapshot_read"),
            ):
                response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertIn("version", payload)
        self.assertIn("timestamp", payload)
        self.assertIn("response", payload)
        self.assertEqual(payload["state_last_updated"], "2026-06-11T16:00:00Z")
        self.assertEqual(payload["candidate_count"], 2)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache, no-store, must-revalidate")
        self.assertEqual(response.headers.get("Pragma"), "no-cache")
        self.assertEqual(response.headers.get("Expires"), "0")
        self.assertEqual(payload["response"]["analysis"]["recommendations"], [{"name": "Play 1"}, {"name": "Play 2"}])

    def test_status_endpoint_refreshes_stale_snapshot_for_requested_date(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        stale_response = {
            "ok": True,
            "analysis": {
                "recommendations": [{"name": "Stale Play"}],
                "evaluation_record": {
                    "artifact_metadata": {
                        "manifest_summary": {"selected_date": "2026-06-29", "sport": "all"},
                        "selected_date": "2026-06-29",
                    }
                },
            },
            "top_opportunities": [{"name": "Stale Play"}],
        }
        fresh_response = {
            "ok": True,
            "selected_date": "2026-07-04",
            "analysis": {"recommendations": [{"name": "Fresh Play"}]},
            "top_opportunities": [{"name": "Fresh Play"}],
        }

        with app.test_request_context("/api/intelligence/status?date=2026-07-04", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", side_effect=[dict(stale_response), dict(fresh_response)]), patch(
                "syndicate.blueprints.intelligence.queue_intelligence_state_refresh"
            ) as mocked_queue:
                response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"]["selected_date"], "2026-07-04")
        self.assertEqual(payload["top_opportunities"][0]["name"], "Fresh Play")
        mocked_queue.assert_called_once()

    def test_status_endpoint_uses_default_board_payload_shape(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        captured_payloads: list[dict[str, object]] = []

        def _fake_read_latest_intelligence_state(payload: dict[str, object] | None = None) -> dict[str, object]:
            captured_payloads.append(dict(payload or {}))
            return {
                "ok": True,
                "selected_date": "2026-07-05",
                "candidate_count": 1,
                "top_opportunities": [{"name": "Fresh Play"}],
                "analysis": {"recommendations": [{"name": "Fresh Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
            }

        with app.test_request_context("/api/intelligence/status?date=2026-07-05", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", side_effect=_fake_read_latest_intelligence_state):
                with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(captured_payloads)
        self.assertEqual(captured_payloads[0].get("question"), "top edges today")
        self.assertEqual(captured_payloads[0].get("mode"), "recommendation")
        self.assertEqual(payload["status"]["top_opportunities"][0]["name"], "Fresh Play")
        mocked_queue.assert_not_called()

    def test_response_selected_date_reads_nested_evaluation_metadata(self) -> None:
        payload = {
            "analysis": {
                "evaluation_record": {
                    "artifact_metadata": {
                        "manifest_summary": {"selected_date": "2026-06-29"},
                    }
                }
            }
        }

        self.assertEqual(intelligence_module._response_selected_date(payload), "2026-06-29")

    def test_query_endpoint_queues_refresh_when_default_cache_is_empty(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        computed_response = {
            "ok": True,
            "candidate_count": 5,
            "state_last_updated": "2026-07-04T20:37:13Z",
            "top_opportunities": [{"name": "Computed Play"}],
            "by_sport": {"mlb": [{"name": "Computed Play"}]},
            "analysis": {
                "recommendations": [{"name": "Computed Play"}],
                "picks": [{"name": "Computed Play"}],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "top edges today", "force_refresh": False},
        ):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=None):
                with patch("syndicate.blueprints.intelligence.launch_refresh_run") as mocked_launch:
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        # A completely empty cache legitimately triggers more than one
        # internal queue attempt (initial-compute path + empty-response
        # fallback path) -- what matters is that a refresh gets queued at
        # all, not the exact call count.
        self.assertGreaterEqual(mocked_queue.call_count, 1)
        mocked_launch.assert_not_called()
        self.assertIn("version", payload)
        self.assertIn("timestamp", payload)
        self.assertIn("response", payload)
        self.assertEqual(payload["response"]["top_opportunities"], [])
        self.assertEqual(payload["response"]["analysis"]["recommendations"], [])
        self.assertEqual(payload["response"]["analysis"]["portfolio"], {})
        self.assertEqual(payload["debug_source"], "snapshot_read")

    def test_query_endpoint_returns_empty_default_response_when_default_cache_exists_but_is_empty(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        computed_response = {
            "ok": True,
            "candidate_count": 5,
            "state_last_updated": "2026-07-04T20:37:13Z",
            "top_opportunities": [{"name": "Computed Play"}],
            "by_sport": {"mlb": [{"name": "Computed Play"}]},
            "analysis": {
                "recommendations": [{"name": "Computed Play"}],
                "picks": [{"name": "Computed Play"}],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "top edges today", "force_refresh": False},
        ):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict({"ok": True, "top_opportunities": [], "by_sport": {}, "analysis": {"recommendations": [], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []}})):
                with patch("syndicate.blueprints.intelligence.launch_refresh_run") as mocked_launch:
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        # A completely empty cache legitimately triggers more than one
        # internal queue attempt (initial-compute path + empty-response
        # fallback path) -- what matters is that a refresh gets queued at
        # all, not the exact call count.
        self.assertGreaterEqual(mocked_queue.call_count, 1)
        mocked_launch.assert_not_called()
        self.assertIn("version", payload)
        self.assertIn("timestamp", payload)
        self.assertIn("response", payload)
        self.assertEqual(payload["response"]["top_opportunities"], [])
        self.assertEqual(payload["response"]["analysis"]["recommendations"], [])
        self.assertEqual(payload["response"]["analysis"]["portfolio"], {})
        self.assertEqual(payload["debug_source"], "snapshot_read")

    def test_query_endpoint_returns_queued_response_when_default_cache_is_empty(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        computed_response = {
            "ok": True,
            "candidate_count": 5,
            "state_last_updated": "2026-07-04T20:37:13Z",
            "top_opportunities": [{"name": "Computed Play"}],
            "by_sport": {"mlb": [{"name": "Computed Play"}]},
            "analysis": {
                "recommendations": [{"name": "Computed Play"}],
                "picks": [{"name": "Computed Play"}],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "top edges today", "force_refresh": False},
        ):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict({"ok": True, "top_opportunities": [], "by_sport": {}, "analysis": {"recommendations": [], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []}})):
                with patch("syndicate.blueprints.intelligence.launch_refresh_run") as mocked_launch:
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        # See test_query_endpoint_queues_refresh_when_default_cache_is_empty:
        # an empty-content cache legitimately triggers more than one internal
        # queue attempt -- what matters is that a refresh gets queued at all.
        self.assertGreaterEqual(mocked_queue.call_count, 1)
        mocked_launch.assert_not_called()
        self.assertEqual(payload["response"]["top_opportunities"], [])
        self.assertEqual(payload["response"]["analysis"]["recommendations"], [])
        self.assertTrue(payload["response"].get("queued"))
        self.assertEqual(payload["debug_source"], "snapshot_read")

    def test_run_intelligence_uses_render_refresh_profile_defaults(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        with app.test_request_context("/intelligence/run", method="GET"):
            with patch("syndicate.blueprints.intelligence._latest_available_intelligence_date", return_value="2026-06-22"), patch(
                "syndicate.blueprints.intelligence.launch_refresh_run"
            ) as mocked_launch, patch(
                "syndicate.blueprints.intelligence.queue_intelligence_state_refresh"
            ) as mocked_queue:
                mocked_launch.return_value = {"ok": True, "state": "pending_external"}
                response = intelligence_module.run_intelligence()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["launched"])
        mocked_launch.assert_called_once()
        launch_kwargs = mocked_launch.call_args.kwargs
        self.assertIsNone(launch_kwargs["mode"])
        self.assertIsNone(launch_kwargs["phase"])
        self.assertIsNone(launch_kwargs["regions"])
        self.assertIsNone(launch_kwargs["execution_mode"])
        self.assertIsNone(launch_kwargs["skip_mirror"])
        mocked_queue.assert_called_once()

    def test_query_endpoint_exposes_line_move_tracking_fields(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        cached_response = {
            "ok": True,
            "candidate_pool": {
                "candidate_count": 1,
                "candidates": [
                    {
                        "name": "Play 1",
                        "movement": {"line_delta": 0.5, "trend": "up"},
                        "movement_history": [
                            {"line": 6.5, "timestamp": "2026-06-11T16:00:00Z"},
                            {"line": 7.0, "timestamp": "2026-06-11T16:05:00Z"},
                        ],
                    }
                ],
            },
            "top_opportunities": [{"name": "Play 1", "movement": {"line_delta": 0.5, "trend": "up"}}],
            "by_sport": {},
            "analysis": {"recommendations": [{"name": "Play 1", "movement": {"line_delta": 0.5, "trend": "up"}}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "top edges today", "force_refresh": False},
        ):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(cached_response)):
                with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                    response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["line_moves_tracked"], 1)
        mocked_queue.assert_not_called()
        self.assertEqual(payload["line_move_history_count"], 2)
        self.assertEqual(payload["line_move_source_count"], 1)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        self.assertEqual(payload["response"]["top_opportunities"][0]["name"], "Play 1")
        self.assertEqual(payload["response"]["analysis"]["recommendations"][0]["name"], "Play 1")
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            state_path = reports_root / "intelligence" / "intelligence_state.json"
            board_snapshot_path = reports_root / "intelligence" / "board_snapshot.json"
            history_path = reports_root / "intelligence" / "intelligence_state_history.jsonl"
            daily_state_path = reports_root / "intelligence" / "intelligence_state_2026_06_18.json"
            daily_board_snapshot_path = reports_root / "intelligence" / "board_snapshot_2026_06_18.json"
            daily_history_path = reports_root / "intelligence" / "intelligence_state_history_2026_06_18.jsonl"
            state_payload = {
                "ok": True,
                "top_opportunities": [{"name": "Play 1"}, {"name": "Play 2"}],
                "by_sport": {"mlb": [{"name": "Play 1"}]},
                "analysis": {"recommendations": [{"name": "Play 1"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
            }

            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                with patch.object(intelligence_state_module, "central_today_iso", return_value="2026-06-18"):
                    with patch.object(intelligence_state_module, "INTELLIGENCE_STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path), patch.object(intelligence_state_module, "INTELLIGENCE_HISTORY_PATH", history_path):
                        with patch("builtins.print") as mocked_print:
                            written = intelligence_state_module.write_intelligence_state(dict(state_payload))
                            loaded = intelligence_state_module.read_intelligence_state()
                            self.assertTrue(state_path.exists())
                            self.assertTrue(board_snapshot_path.exists())
                            self.assertTrue(history_path.exists())
                            self.assertTrue(daily_state_path.exists())
                            self.assertTrue(daily_board_snapshot_path.exists())
                            self.assertTrue(daily_history_path.exists())

            self.assertIsInstance(written, dict)
            self.assertIsInstance(loaded, dict)
            self.assertEqual(int(loaded.get("candidate_count") or 0), 2)
            self.assertEqual(int(written.get("candidate_count") or 0), 2)
            self.assertEqual(history_path.read_text(encoding="utf-8").strip().count("\n") + 1, 1)
            self.assertEqual(daily_history_path.read_text(encoding="utf-8").strip().count("\n") + 1, 1)
            self.assertGreaterEqual(mocked_print.call_count, 2)

    def test_state_compute_backfills_empty_engine_recommendations_from_top_opportunities(self) -> None:
        service = IntelligenceStateService()

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 1,
            "candidate_pools": {},
            "global_pool": [{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}],
            "candidates": [{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}],
        }
        analysis_result = {
            "ok": True,
            "headline": "The Syndicate brief",
            "recommendations": [],
            "picks": [],
            "top_live_opportunities": [],
            "portfolio": {},
            "parlays": [],
        }

        with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
            with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                with patch(
                    "pipeline.intelligence_state._balanced_recommendation_order",
                    return_value=[
                        {"name": "Play 1", "sport_slug": "mlb", "market": "Hits", "score": 91.0},
                        {"name": "Play 2", "sport_slug": "nba", "market": "Points", "score": 89.0},
                        {"name": "Play 3", "sport_slug": "wnba", "market": "Assists", "score": 87.0},
                    ],
                ):
                    with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                        response = service._compute_response({"question": "top edges today", "date": "2026-06-15", "limit": 1}, force_refresh=True)

        self.assertEqual(response["top_opportunities"][0]["name"], "Play 1")
        self.assertEqual(response["analysis"]["recommendations"][0]["name"], "Play 1")
        self.assertEqual(response["analysis"]["picks"][0]["name"], "Play 1")
        self.assertEqual(response["analysis"]["top_live_opportunities"][0]["name"], "Play 1")
        self.assertEqual(response["board_contract"]["recommendation_count"], 3)
        self.assertEqual(response["board_contract"]["schema"], "intelligence_board_v1")

    def test_compute_response_never_rolls_over_for_an_explicit_date(self) -> None:
        # #94 follow-up. Confirmed live 2026-07-27: an explicit date=today
        # web request (force_refresh -> _compute_intelligence_response ->
        # this function) got silently served WNBA-only, tomorrow-dated
        # content on a single transient empty read for today. See the
        # matching fix/test for _compute_board_publication_response --
        # this is the OTHER copy of the same rollover trigger, used by the
        # synchronous/query compute path rather than the background loop.
        service = IntelligenceStateService()
        today = "2026-06-15"
        tomorrow = "2026-06-16"

        def fake_build_pool(selected_date: str, source_fingerprint: str) -> dict:
            count = 0 if selected_date == today else 3
            candidates = [
                {"name": f"Play {i}", "sport_slug": "mlb", "market": "Hits", "score": 5.0, "confidence": 0.5, "updated_at": "2026-06-16T12:00:00Z"}
                for i in range(count)
            ]
            return {
                "selected_date": selected_date,
                "source_fingerprint": source_fingerprint,
                "candidate_count": count,
                "candidate_pools": {},
                "global_pool": candidates,
                "candidates": candidates,
            }

        analysis_result = {"ok": True, "headline": "The Syndicate brief", "recommendations": [], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []}

        with patch.object(intelligence_state_module, "central_today_iso", return_value=today):
            with patch.object(intelligence_state_module, "_next_supported_intelligence_date", return_value=tomorrow):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    with patch.object(service, "_build_candidate_pool", side_effect=fake_build_pool) as mocked_pool:
                        with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                            response = service._compute_response({"question": "top edges today", "date": today, "limit": 5}, force_refresh=True)

        self.assertEqual(response["candidate_count"], 0)
        self.assertEqual(response["selected_date"], today)
        called_dates = [call.args[0] for call in mocked_pool.call_args_list]
        self.assertEqual(called_dates, [today])
        self.assertNotIn(tomorrow, called_dates)

    def test_state_compute_persists_board_snapshot_artifact(self) -> None:
        service = IntelligenceStateService()

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 1,
            "candidate_pools": {},
            "global_pool": [{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}],
            "candidates": [{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}],
        }
        analysis_result = {
            "ok": True,
            "headline": "The Syndicate brief",
            "recommendations": [],
            "picks": [],
            "top_live_opportunities": [],
            "portfolio": {},
            "parlays": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                        with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=[{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}]):
                            with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                                response = service._compute_response({"question": "top edges today", "date": "2026-06-15"}, force_refresh=True)
                self.assertTrue(board_snapshot_path.exists())
                board_snapshot = json.loads(board_snapshot_path.read_text(encoding="utf-8"))
                self.assertEqual(board_snapshot["board_contract"]["schema"], "intelligence_board_v1")
                self.assertEqual(board_snapshot["response"]["board_contract"]["schema"], "intelligence_board_v1")

    def test_compute_response_caps_unbounded_default_candidate_count(self) -> None:
        # Confirmed live 2026-08-02: an unbounded default (no explicit
        # `limit` in the request) response on a real 380-candidate Sunday
        # slate serialized to ~30MB, blowing past both the keyvalue write
        # ceiling (8MB) and the artifact-publish fallback's own effective
        # limit (~19.6MB) -- every persistence attempt failed, freezing the
        # shared board for 3+ hours despite refresh-worker computing a
        # correct, fresh board every cycle the whole time. Locks in that the
        # unbounded case is capped (both the flat list and each by_sport
        # bucket) while candidate_count still reports the true total -- an
        # explicit limit (see the sibling test with limit=1 above) is
        # untouched by this.
        service = IntelligenceStateService()
        mlb_candidates = [{"name": f"MLB Play {i}", "sport_slug": "mlb", "market": "Hits"} for i in range(220)]
        wnba_candidates = [{"name": f"WNBA Play {i}", "sport_slug": "wnba", "market": "Points"} for i in range(80)]
        all_candidates = mlb_candidates + wnba_candidates

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": len(all_candidates),
            "candidate_pools": {},
            "global_pool": all_candidates,
            "candidates": all_candidates,
        }
        analysis_result = {"ok": True, "headline": "The Syndicate brief", "recommendations": [], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []}

        with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
            with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=list(all_candidates)):
                    with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                        response = service._compute_response({"question": "top edges today", "date": "2026-06-15"}, force_refresh=True)

        self.assertEqual(response["candidate_count"], 300)
        self.assertEqual(len(response["top_opportunities"]), 150)
        self.assertEqual(len(response["recommendations"]), 150)
        self.assertEqual(len(response["by_sport"]["mlb"]), 60)
        self.assertEqual(len(response["by_sport"]["wnba"]), 60)

    def test_compute_board_publication_response_caps_unbounded_default_candidate_count(self) -> None:
        # Same defect, other copy of the duplicated construction logic (the
        # background loop's own publish path, not the on-demand query path
        # covered above).
        service = IntelligenceStateService()
        mlb_candidates = [{"name": f"MLB Play {i}", "sport_slug": "mlb", "market": "Hits"} for i in range(220)]
        wnba_candidates = [{"name": f"WNBA Play {i}", "sport_slug": "wnba", "market": "Points"} for i in range(80)]
        all_candidates = mlb_candidates + wnba_candidates

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": len(all_candidates),
            "candidate_pools": {},
            "global_pool": all_candidates,
            "candidates": all_candidates,
        }

        with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
            with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=list(all_candidates)):
                    response = service._compute_board_publication_response({"question": "top edges today", "date": "2026-06-15"})

        self.assertEqual(response["candidate_count"], 300)
        self.assertEqual(len(response["top_opportunities"]), 150)
        self.assertEqual(len(response["recommendations"]), 150)
        self.assertEqual(len(response["by_sport"]["mlb"]), 60)
        self.assertEqual(len(response["by_sport"]["wnba"]), 60)

    def test_default_candidate_cap_is_env_tunable(self) -> None:
        service = IntelligenceStateService()
        all_candidates = [{"name": f"Play {i}", "sport_slug": "mlb", "market": "Hits"} for i in range(50)]
        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": len(all_candidates),
            "candidate_pools": {},
            "global_pool": all_candidates,
            "candidates": all_candidates,
        }
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_DEFAULT_CANDIDATE_CAP": "10"}):
            with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                    with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=list(all_candidates)):
                        response = service._compute_board_publication_response({"question": "top edges today", "date": "2026-06-15"})
        self.assertEqual(len(response["top_opportunities"]), 10)

    def test_write_latest_intelligence_state_falls_back_to_artifact_when_board_snapshot_too_large(self) -> None:
        # #105 follow-up, confirmed live 2026-07-27: unlike the compact state
        # payload two writes above (which already goes through
        # _write_state_payload's keyvalue-too-large fallback, per #43), the
        # board_snapshot write called write_json_file directly with no
        # fallback at all. A genuinely rich board (84 candidates, 10.18MB
        # serialized) hit the keyvalue ceiling here, raised uncaught, and
        # _background_loop's generic exception handler discarded the whole
        # cycle as run_failed -- even though the compact state payload had
        # already been persisted successfully moments earlier. This test
        # fails against the pre-fix source: KeyValuePayloadTooLarge escapes
        # write_latest_intelligence_state instead of being absorbed by the
        # artifact-publish fallback.
        state = {
            "ok": True,
            "top_opportunities": [{"name": "Play 1"}],
            "recommendations": [{"name": "Play 1"}],
            "by_sport": {"mlb": [{"name": "Play 1"}]},
            "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "Play 1"}]},
            "analysis": None,
            "portfolio": {},
            "parlays": [],
            "selected_date": "2026-06-15",
            "candidate_count": 1,
        }

        def fake_write_json_file(path, payload):
            if Path(path).name == "board_snapshot.json":
                raise KeyValuePayloadTooLarge("Refusing keyvalue write for board_snapshot.json: too large")

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            history_path = temp_root / "intelligence" / "intelligence_state_history.jsonl"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(
                intelligence_state_module, "INTELLIGENCE_HISTORY_PATH", history_path
            ), patch.object(
                intelligence_state_module, "reports_root", return_value=temp_root
            ), patch.object(
                intelligence_state_module, "central_today_iso", return_value="2026-06-15"
            ), patch.object(intelligence_state_module, "write_json_file", side_effect=fake_write_json_file), patch(
                "syndicate.features.shared.artifact_publisher.publish_hot_artifact", return_value=True
            ) as mocked_publish:
                # Must not raise -- that is the whole bug.
                result = write_latest_intelligence_state(dict(state))

        self.assertIsNotNone(result)
        mocked_publish.assert_any_call(board_snapshot_path)

    def test_write_latest_intelligence_state_refuses_to_persist_sport_scoped_response(self) -> None:
        # A response for a specific sport (e.g. a user on the intelligence
        # page with one sport tab selected, or the per-tab force_refresh
        # queued at blueprints/intelligence.py:1843-1847) has
        # top_opportunities/recommendations filtered to that sport by
        # _compute_board_publication_response, but candidate_count still
        # reflects the FULL pool -- so it looks "healthy" to every other
        # guard in this function. Before this fix, write_latest_intelligence_
        # state persisted it anyway, silently replacing the real combined
        # board (and today's dated file, read ahead of the global fallback)
        # with a single-sport slice for every reader. Confirmed live as the
        # WNBA-only board serve in todo.md #6.
        state = {
            "ok": True,
            "top_opportunities": [{"name": "WNBA Play 1"}],
            "recommendations": [{"name": "WNBA Play 1"}],
            "by_sport": {"wnba": [{"name": "WNBA Play 1"}]},
            "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "WNBA Play 1"}]},
            "analysis": None,
            "portfolio": {},
            "parlays": [],
            "selected_date": "2026-06-15",
            "requested_sport": "wnba",
            "candidate_count": 68,
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            history_path = temp_root / "intelligence" / "intelligence_state_history.jsonl"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(
                intelligence_state_module, "INTELLIGENCE_HISTORY_PATH", history_path
            ), patch.object(
                intelligence_state_module, "reports_root", return_value=temp_root
            ), patch.object(intelligence_state_module, "central_today_iso", return_value="2026-06-15"):
                result = write_latest_intelligence_state(dict(state))

            self.assertIsNotNone(result)
            self.assertFalse(state_path.exists())
            self.assertFalse(board_snapshot_path.exists())
            self.assertFalse(history_path.exists())

    def test_write_latest_intelligence_state_persists_unfiltered_response(self) -> None:
        # Sibling of the sport-scoped-refusal test above: an "all" (or
        # unlabeled, for backward compatibility with existing callers/tests)
        # response must still persist exactly as before this fix.
        state = {
            "ok": True,
            "top_opportunities": [{"name": "Play 1"}],
            "recommendations": [{"name": "Play 1"}],
            "by_sport": {"mlb": [{"name": "Play 1"}]},
            "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "Play 1"}]},
            "analysis": None,
            "portfolio": {},
            "parlays": [],
            "selected_date": "2026-06-15",
            "requested_sport": "all",
            "candidate_count": 1,
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            history_path = temp_root / "intelligence" / "intelligence_state_history.jsonl"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(
                intelligence_state_module, "INTELLIGENCE_HISTORY_PATH", history_path
            ), patch.object(
                intelligence_state_module, "reports_root", return_value=temp_root
            ), patch.object(intelligence_state_module, "central_today_iso", return_value="2026-06-15"):
                result = write_latest_intelligence_state(dict(state))

            self.assertIsNotNone(result)
            self.assertTrue(board_snapshot_path.exists())

    def test_state_compute_persists_freshness_metadata_on_board_snapshot(self) -> None:
        service = IntelligenceStateService()

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 1,
            "candidate_pools": {},
            "global_pool": [{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}],
            "candidates": [{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}],
        }
        analysis_result = {
            "ok": True,
            "headline": "The Syndicate brief",
            "recommendations": [],
            "picks": [],
            "top_live_opportunities": [],
            "portfolio": {},
            "parlays": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                        with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=[{"name": "Play 1", "sport_slug": "mlb", "market": "Hits"}]):
                            with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                                service._compute_response({"question": "top edges today", "date": "2026-06-15"}, force_refresh=True)

                board_snapshot = json.loads(board_snapshot_path.read_text(encoding="utf-8"))
                self.assertIn("state_meta", board_snapshot)
                self.assertEqual(board_snapshot["state_meta"]["freshness_status"], "fresh")
                self.assertEqual(board_snapshot["response"]["state_meta"]["freshness_status"], "fresh")

                legacy_snapshot_path = temp_root / "legacy_board_snapshot.json"
                refresh_state_store.write_json_file(
                    legacy_snapshot_path,
                    {
                        "latest_key": "legacy-key",
                        "updated_at": "2026-06-15T20:00:00Z",
                        "response": {
                            "ok": True,
                            "selected_date": "2026-06-15",
                            "top_opportunities": [{"name": "Play 1"}],
                            "analysis": {"recommendations": []},
                        },
                    },
                )

                # read_latest_intelligence_board_snapshot_response resolves its
                # read path via _intelligence_state_read_path, which also globs
                # today's REAL daily-suffixed snapshots under reports_root() --
                # unpatched, that leaks this sandbox's actual accumulated
                # reports/intelligence/ data ahead of the legacy fixture below.
                # Point reports_root at the temp dir too so only the legacy
                # fixture we just wrote is visible.
                with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", legacy_snapshot_path), patch.object(intelligence_state_module, "reports_root", return_value=temp_root):
                    legacy_response = intelligence_state_module.read_latest_intelligence_board_snapshot_response({"question": "top edges today", "date": "2026-06-15"})

        self.assertIsNotNone(legacy_response)
        self.assertIn("state_meta", legacy_response)
        # `#564`. This asserted "fresh" until 2026-08-26, and it was asserting a
        # BUG: the fixture above is stamped 2026-06-15T20:00:00Z and is read
        # months later, so "fresh" was never a property of this snapshot -- it
        # was `read_combined_intelligence_response` hard-coding
        # `{"age_seconds": 0.0, "is_fresh": True}` regardless of what it had
        # just read. That is the defect behind the reported symptom (a board
        # frozen ~20 minutes while still presenting as current), and this
        # assertion is what made it look intentional.
        #
        # Now derived from the artifact's own stamp, so an ancient fixture reads
        # stale. Deterministic, not clock-flaky: 2026-06-15 is fixed and only
        # recedes further from any future run date.
        self.assertEqual(legacy_response["state_meta"]["freshness_status"], "stale")
        self.assertIs(legacy_response["state_meta"]["is_fresh"], False)
        self.assertGreater(legacy_response["state_meta"]["age_seconds"], 86400)
        self.assertEqual(legacy_response["state_last_updated"], "2026-06-15T20:00:00Z")

        # BOTH DIRECTIONS. Without a fresh case, the assertions above would pass
        # just as happily on a function that hard-coded "stale" -- which is the
        # same class of defect as the one they replaced, pointing the other way.
        # 2s, not 30s: this read path's SLA is 30 SECONDS (not the combined
        # board's 900), so a 30s-old stamp lands exactly on the boundary and
        # reads stale by a rounding margin. Measured 30.99s > 30 on the first
        # attempt at this test. The assertions below check age AGAINST the
        # reported SLA rather than against a literal, so a future SLA change
        # cannot make this pass for the wrong reason.
        recent_stamp = (
            datetime.now(timezone.utc) - timedelta(seconds=2)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as fresh_dir:
            fresh_root = Path(fresh_dir)
            fresh_snapshot_path = fresh_root / "legacy_board_snapshot.json"
            refresh_state_store.write_json_file(
                fresh_snapshot_path,
                {
                    "latest_key": "legacy-key",
                    "updated_at": recent_stamp,
                    "response": {
                        "ok": True,
                        "selected_date": "2026-06-15",
                        "top_opportunities": [{"name": "Play 1"}],
                        "analysis": {"recommendations": []},
                    },
                },
            )
            with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", fresh_snapshot_path), patch.object(intelligence_state_module, "reports_root", return_value=fresh_root):
                fresh_response = intelligence_state_module.read_latest_intelligence_board_snapshot_response(
                    {"question": "top edges today", "date": "2026-06-15"}
                )

        self.assertIsNotNone(fresh_response)
        fresh_meta = fresh_response["state_meta"]
        self.assertLess(fresh_meta["age_seconds"], fresh_meta["freshness_sla_seconds"])
        self.assertEqual(fresh_meta["freshness_status"], "fresh")
        self.assertIs(fresh_meta["is_fresh"], True)

    def test_queue_refresh_persists_pending_payloads_for_worker_reload(self) -> None:
        service = IntelligenceStateService()

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                queued_key = service.queue_refresh({"question": "top edges today", "date": "2026-06-15", "sport": "mlb"})
                persisted_payload = json.loads(state_path.read_text(encoding="utf-8"))

                self.assertIn("watched_payloads", persisted_payload)
                self.assertIn("pending_keys", persisted_payload)
                self.assertIn(queued_key, persisted_payload["watched_payloads"])
                self.assertIn(queued_key, persisted_payload["pending_keys"])

                reloaded_service = IntelligenceStateService()
                with patch.object(intelligence_state_module, "STATE_PATH", state_path):
                    reloaded_service._load_persisted_state_locked(force=True)

                self.assertIn(queued_key, reloaded_service._watched_payloads)
                self.assertIn(queued_key, reloaded_service._pending_keys)

    def test_queue_board_state_refresh_persists_for_cross_process_pickup(self) -> None:
        # Confirmed live 2026-07-22: web (which queues on real requests) and
        # refresh-worker (whose _background_loop actually drains and writes)
        # are separate processes with separate IntelligenceStateService
        # instances -- queuing in one process's memory never reached the
        # other's until this was persisted through the same shared
        # STATE_PATH store _sync_persisted_queue_locked already re-reads
        # every iteration, mirroring queue_refresh's existing behavior above.
        service = IntelligenceStateService()

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                queued_date = service.queue_board_state_refresh("2026-06-15")
                persisted_payload = json.loads(state_path.read_text(encoding="utf-8"))

                self.assertIn("watched_board_dates", persisted_payload)
                self.assertEqual(persisted_payload["watched_board_dates"].get(queued_date), queued_date)

                # A second, independent instance (standing in for the other
                # process) must pick this up via a plain reload, exactly
                # like the payload-keyed queue already does.
                other_process_service = IntelligenceStateService()
                with patch.object(intelligence_state_module, "STATE_PATH", state_path):
                    other_process_service._load_persisted_state_locked(force=True)

                self.assertIn(queued_date, other_process_service._watched_board_dates)

    def test_sync_persisted_queue_locked_picks_up_board_dates_queued_by_another_process(self) -> None:
        service = IntelligenceStateService()

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                other_process_service = IntelligenceStateService()
                other_process_service.queue_board_state_refresh("2026-06-20")

                self.assertEqual(list(service._watched_board_dates), [])
                service._sync_persisted_queue_locked()

                self.assertIn("2026-06-20", service._watched_board_dates)

    def test_drain_one_watched_board_date_persists_pop_to_avoid_resurrection(self) -> None:
        # Without this, the next _sync_persisted_queue_locked() call (top of
        # every _background_loop iteration) would re-read the still-stale
        # persisted copy and put the just-drained date right back, redraining
        # the same date forever.
        service = IntelligenceStateService()

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                service.queue_board_state_refresh("2026-06-15")
                with patch.object(service, "_build_intelligence_board_state", return_value={"selected_date": "2026-06-15", "candidate_count": 0, "covered_sports": [], "by_sport": {}, "ranked_all": []}):
                    with patch("pipeline.intelligence_state.write_intelligence_board_state"):
                        service._drain_one_watched_board_date()

                self.assertEqual(list(service._watched_board_dates), [])
                persisted_payload = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertEqual(persisted_payload.get("watched_board_dates"), {})

    def test_drain_one_watched_board_date_async_runs_sync_version_off_the_main_thread(self) -> None:
        # Confirmed live 2026-07-22: _build_intelligence_board_state
        # (sport="all", no limit) ran past 10 minutes for a single date.
        # Calling it inline in _background_loop blocked that same loop's
        # legacy queue processing -- the thing that keeps the real,
        # currently-served board fresh -- for that whole duration. This
        # must run off the main thread so no duration, however long, can
        # ever block anything else.
        service = IntelligenceStateService()
        call_completed = threading.Event()

        def fake_drain() -> None:
            call_completed.set()

        with patch.object(service, "_drain_one_watched_board_date", side_effect=fake_drain) as mocked_drain:
            main_thread = threading.current_thread()
            service._drain_one_watched_board_date_async()
            self.assertTrue(call_completed.wait(timeout=2.0), "async drain never ran")

        mocked_drain.assert_called_once()
        self.assertIsNotNone(service._board_state_drain_thread)
        self.assertNotEqual(service._board_state_drain_thread, main_thread)

    def test_drain_one_watched_board_date_async_skips_when_already_running(self) -> None:
        service = IntelligenceStateService()
        drain_may_finish = threading.Event()
        drain_started = threading.Event()

        def slow_drain() -> None:
            drain_started.set()
            drain_may_finish.wait(timeout=2.0)

        with patch.object(service, "_drain_one_watched_board_date", side_effect=slow_drain) as mocked_drain:
            service._drain_one_watched_board_date_async()
            self.assertTrue(drain_started.wait(timeout=2.0), "first drain never started")
            # A second call while the first is still running (blocked on
            # drain_may_finish) must not launch a second thread -- only one
            # canonical build should ever be in flight at a time.
            service._drain_one_watched_board_date_async()
            drain_may_finish.set()
            service._board_state_drain_thread.join(timeout=2.0)

        mocked_drain.assert_called_once()

    def test_board_publication_response_skips_full_intelligence_pipeline(self) -> None:
        service = IntelligenceStateService()

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 2,
            "candidate_pools": {},
            "global_pool": [
                {"name": "Play B", "sport_slug": "mlb", "market": "Hits", "score": 4.5, "confidence": 0.2, "updated_at": "2026-06-15T20:00:00Z", "odds": -110},
                {"name": "Play A", "sport_slug": "mlb", "market": "Hits", "score": 6.2, "confidence": 0.9, "updated_at": "2026-06-15T18:00:00Z", "odds": -110},
            ],
            "candidates": [
                {"name": "Play B", "sport_slug": "mlb", "market": "Hits", "score": 4.5, "confidence": 0.2, "updated_at": "2026-06-15T20:00:00Z", "odds": -110},
                {"name": "Play A", "sport_slug": "mlb", "market": "Hits", "score": 6.2, "confidence": 0.9, "updated_at": "2026-06-15T18:00:00Z", "odds": -110},
            ],
        }

        with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
            with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                response = service._compute_board_publication_response({"question": "top edges today", "date": "2026-06-15", "limit": 1})

        self.assertTrue(response["ok"])
        self.assertEqual(response["candidate_count"], 2)
        self.assertEqual(len(response["top_opportunities"]), 1)
        self.assertEqual(response["top_opportunities"][0]["name"], "Play A")
        self.assertEqual(response["recommendations"][0]["name"], "Play A")
        self.assertIsNone(response["analysis"])
        self.assertIn("board_contract", response)
        self.assertEqual(response["board_contract"]["schema"], "intelligence_board_v1")
        self.assertTrue(response["state_last_updated"])
        self.assertEqual(response["state_last_updated"], response["snapshot_generated_at"])

    def test_board_publication_response_includes_source_fingerprint(self) -> None:
        # maybe_record_board_state_to_evaluation_ledger's legacy call site
        # (_background_loop's pending_keys drain) reads source_fingerprint
        # straight off this response instead of recomputing it -- must be
        # present, and must reflect a rollover's substituted date/fingerprint
        # if one fires (covered by the rollover-specific tests elsewhere in
        # this file), not the originally-requested one.
        service = IntelligenceStateService()
        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 1,
            "candidate_pools": {},
            "global_pool": [{"name": "Play A", "sport_slug": "mlb", "market": "Hits", "score": 6.2}],
            "candidates": [{"name": "Play A", "sport_slug": "mlb", "market": "Hits", "score": 6.2}],
        }

        with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
            with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                response = service._compute_board_publication_response({"question": "top edges today", "date": "2026-06-15"})

        self.assertEqual(response["source_fingerprint"], "fingerprint-1")

    def test_board_publication_never_rolls_over_for_a_dateless_payload_either(self) -> None:
        # #94 follow-up. Superseded scenario: this file used to have two
        # tests asserting rollover DID fire, both driven by a payload that
        # explicitly set "date": today. That was never actually the
        # "dateless default" case its own docstrings claimed to cover --
        # with no "date" key at all, selected_date resolves to None (see
        # _compute_board_publication_response's own resolution line), and
        # None can never equal central_today_iso()'s string return, so the
        # rollover trigger's condition was structurally unreachable for a
        # truly dateless payload even before this session's fix. Confirmed
        # live 2026-07-27 that the trigger DID fire for an EXPLICIT
        # date=today request instead (see
        # test_board_publication_never_rolls_over_for_an_explicit_date) --
        # that was the real, reachable bug. This test documents that a
        # genuinely dateless payload was -- and remains -- a no-op for this
        # trigger, so no caller can ever hit it.
        service = IntelligenceStateService()
        today = "2026-06-15"
        tomorrow = "2026-06-16"

        def fake_build_pool(selected_date: str, source_fingerprint: str) -> dict:
            count = 0 if selected_date == today else 3
            candidates = [
                {"name": f"Play {i}", "sport_slug": "mlb", "market": "Hits", "score": 5.0, "confidence": 0.5, "updated_at": "2026-06-16T12:00:00Z"}
                for i in range(count)
            ]
            return {
                "selected_date": selected_date,
                "source_fingerprint": source_fingerprint,
                "candidate_count": count,
                "candidate_pools": {},
                "global_pool": candidates,
                "candidates": candidates,
            }

        with patch.object(intelligence_state_module, "central_today_iso", return_value=today):
            with patch.object(intelligence_state_module, "_next_supported_intelligence_date", return_value=tomorrow):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    with patch.object(service, "_build_candidate_pool", side_effect=fake_build_pool) as mocked_pool:
                        response = service._compute_board_publication_response({"question": "top edges today", "limit": 5})

        # selected_date=None resolves against fake_build_pool as "not today"
        # (None != today), so the pool itself is non-empty here -- rollover
        # is never even consulted, and only one build call happens.
        self.assertEqual(response["candidate_count"], 3)
        self.assertIsNone(response["selected_date"])
        called_dates = [call.args[0] for call in mocked_pool.call_args_list]
        self.assertEqual(called_dates, [None])

    def test_board_publication_never_rolls_over_for_an_explicit_date(self) -> None:
        # #94 follow-up. Confirmed live 2026-07-27: an EXPLICIT date=today
        # request (typed by the caller, e.g. via the API) got silently
        # substituted with tomorrow's WNBA-only content on a single
        # transient empty read for today -- rollover used to fire for ANY
        # payload whose date resolved to today, whether the caller typed
        # that date on purpose or it was the dateless default. An explicit
        # request must get exactly what it asked for, even if that's
        # honestly empty; only a genuinely dateless payload may roll over.
        service = IntelligenceStateService()
        today = "2026-06-15"
        tomorrow = "2026-06-16"

        def fake_build_pool(selected_date: str, source_fingerprint: str) -> dict:
            count = 0 if selected_date == today else 3
            candidates = [
                {"name": f"Play {i}", "sport_slug": "mlb", "market": "Hits", "score": 5.0, "confidence": 0.5, "updated_at": "2026-06-16T12:00:00Z"}
                for i in range(count)
            ]
            return {
                "selected_date": selected_date,
                "source_fingerprint": source_fingerprint,
                "candidate_count": count,
                "candidate_pools": {},
                "global_pool": candidates,
                "candidates": candidates,
            }

        with patch.object(intelligence_state_module, "central_today_iso", return_value=today):
            with patch.object(intelligence_state_module, "_next_supported_intelligence_date", return_value=tomorrow):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    with patch.object(service, "_build_candidate_pool", side_effect=fake_build_pool) as mocked_pool:
                        response = service._compute_board_publication_response({"question": "top edges today", "date": today, "limit": 5})

        self.assertEqual(response["candidate_count"], 0)
        self.assertEqual(response["selected_date"], today)
        # today's pool is the ONLY one built -- tomorrow's richer pool is
        # never even probed, since rollover never triggers for this payload.
        called_dates = [call.args[0] for call in mocked_pool.call_args_list]
        self.assertEqual(called_dates, [today])
        self.assertNotIn(tomorrow, called_dates)

    def test_background_loop_consumes_persisted_queue_payloads(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 0

        # sport deliberately "all", not a specific sport: this test is about
        # queue/persist mechanics (does a queued payload get consumed,
        # cached, and promoted to _latest_key), not sport-scoping semantics.
        # A sport-scoped payload is now correctly refused promotion (see
        # test_background_loop_never_promotes_a_sport_scoped_payload_to_latest_key
        # below) and would fail the assertion below for that unrelated reason.
        payload = {"question": "top edges today", "date": "2026-06-15", "sport": "all"}
        normalized = service._normalize_payload(payload)
        queued_key = _payload_key(normalized)

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            persisted_state = {
                "latest_key": None,
                "updated_at": "2026-06-15T20:00:00Z",
                "watched_payloads": {queued_key: normalized},
                "pending_keys": {queued_key: normalized},
                "snapshots": {},
            }
            refresh_state_store.write_json_file(state_path, persisted_state)

            # #93 follow-up: central_today_iso pinned to this payload's own
            # date, and _ensure_default_board_window_watched no-opped -- this
            # test is about queue/persist mechanics, not the board-window
            # watch set (covered separately by EnsureDefaultBoardWindowWatchedTests).
            # Without pinning, the real wall-clock date makes "2026-06-15"
            # look stale to _watched_payload_eviction_reason's point-of-use
            # check, which silently drops it and (pre-#93-follow-up, with
            # nothing else in the queue) hangs this test forever instead of
            # failing loudly.
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(intelligence_state_module, "central_today_iso", return_value="2026-06-15"), patch.object(
                service, "_ensure_default_board_window_watched"
            ):
                board_state = {
                    "ok": True,
                    "top_opportunities": [{"name": "Play 1"}],
                    "recommendations": [{"name": "Play 1"}],
                    "by_sport": {"mlb": [{"name": "Play 1"}]},
                    "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "Play 1"}]},
                    "analysis": None,
                    "portfolio": {},
                    "parlays": [],
                    "selected_date": "2026-06-15",
                    "state_last_updated": "2026-06-15T20:00:00Z",
                    "last_updated": "2026-06-15T20:00:00Z",
                    "snapshot_generated_at": "2026-06-15T20:00:00Z",
                    "candidate_count": 1,
                }

                def fake_write_latest_intelligence_state(state: dict[str, object]) -> dict[str, object]:
                    service._stop.set()
                    return dict(state)

                with patch.object(service, "_compute_board_publication_response", return_value=dict(board_state)) as mocked_board_publish:
                    with patch("pipeline.intelligence_state.run_intelligence_pipeline", side_effect=AssertionError("full intelligence pipeline should not run during board-only publication")) as mocked_pipeline:
                        with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=fake_write_latest_intelligence_state) as mocked_write:
                            service._background_loop()

        mocked_board_publish.assert_called_once_with(normalized)
        mocked_pipeline.assert_not_called()
        mocked_write.assert_called_once()
        self.assertIn(queued_key, service._snapshots)
        self.assertEqual(service._latest_key, queued_key)

    def test_background_loop_never_promotes_a_sport_scoped_payload_to_latest_key(self) -> None:
        # Sibling of the mechanics test above, isolating the specific bug:
        # a queued payload for one sport (e.g. a user's single-sport tab on
        # the intelligence page) must never become self._latest_key, even
        # when its response reports a non-zero candidate_count -- that count
        # reflects the full pool, not the sport-filtered top_opportunities/
        # recommendations _compute_board_publication_response actually
        # returns for it. self._latest_key drives both
        # write_latest_intelligence_state's global-file writes and
        # _persist_locked's own board_snapshot write; promoting it here would
        # replace the real combined board with a single-sport slice for
        # every reader. Fails against the pre-fix source (service._latest_key
        # would equal queued_key).
        service = IntelligenceStateService()
        service._interval_seconds = 0

        payload = {"question": "top edges today", "date": "2026-06-15", "sport": "wnba"}
        normalized = service._normalize_payload(payload)
        queued_key = _payload_key(normalized)

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            persisted_state = {
                "latest_key": None,
                "updated_at": "2026-06-15T20:00:00Z",
                "watched_payloads": {queued_key: normalized},
                "pending_keys": {queued_key: normalized},
                "snapshots": {},
            }
            refresh_state_store.write_json_file(state_path, persisted_state)

            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(intelligence_state_module, "central_today_iso", return_value="2026-06-15"), patch.object(
                service, "_ensure_default_board_window_watched"
            ):
                board_state = {
                    "ok": True,
                    "top_opportunities": [{"name": "WNBA Play 1"}],
                    "recommendations": [{"name": "WNBA Play 1"}],
                    "by_sport": {"wnba": [{"name": "WNBA Play 1"}]},
                    "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "WNBA Play 1"}]},
                    "analysis": None,
                    "portfolio": {},
                    "parlays": [],
                    "selected_date": "2026-06-15",
                    "requested_sport": "wnba",
                    "state_last_updated": "2026-06-15T20:00:00Z",
                    "last_updated": "2026-06-15T20:00:00Z",
                    "snapshot_generated_at": "2026-06-15T20:00:00Z",
                    "candidate_count": 68,
                }

                def fake_write_latest_intelligence_state(state: dict[str, object]) -> dict[str, object]:
                    service._stop.set()
                    return dict(state)

                with patch.object(service, "_compute_board_publication_response", return_value=dict(board_state)):
                    with patch("pipeline.intelligence_state.run_intelligence_pipeline", side_effect=AssertionError("full intelligence pipeline should not run during board-only publication")):
                        with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=fake_write_latest_intelligence_state):
                            service._background_loop()

        self.assertIn(queued_key, service._snapshots)
        self.assertIsNone(service._latest_key)

    def test_background_loop_stores_rolled_over_response_under_its_own_date_not_the_requested_one(self) -> None:
        # #93. _compute_board_publication_response's rollover path (see
        # test_board_publication_rolls_over_when_next_day_has_more_candidates)
        # returns a response for a DIFFERENT date than the payload it was
        # asked to compute, but never told this caller. Before this fix, the
        # snapshot always got filed under _payload_key(payload_to_process)
        # -- the ORIGINAL "today" request -- so a rolled-over response
        # silently overwrote the one slot every plain "today" request reads
        # with tomorrow's content. Confirmed live 2026-07-27: this is what
        # kept serving a WNBA-only, 2026-07-28 response for an explicit
        # date=2026-07-27 request even after the read-side date guards were
        # deployed -- those correctly refused to serve it, but nothing
        # valid was ever left to fall back to, since every rollover cycle
        # clobbered the only "today" snapshot in existence.
        service = IntelligenceStateService()
        service._interval_seconds = 0

        today = "2026-07-27"
        tomorrow = "2026-07-28"
        payload = {"question": "top edges today", "date": today}
        normalized = service._normalize_payload(payload)
        today_key = _payload_key(normalized)
        tomorrow_key = _payload_key({**normalized, "date": tomorrow})

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            persisted_state = {
                "latest_key": None,
                "updated_at": "2026-07-27T20:00:00Z",
                "watched_payloads": {today_key: normalized},
                "pending_keys": {today_key: normalized},
                "snapshots": {},
            }
            refresh_state_store.write_json_file(state_path, persisted_state)

            # central_today_iso pinned (not left to coincide with the real
            # wall-clock date) and _ensure_default_board_window_watched
            # no-opped -- this test is isolated to the rollover-key fix,
            # not Phase 1's board-window watch set.
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(intelligence_state_module, "central_today_iso", return_value=today), patch.object(
                service, "_ensure_default_board_window_watched"
            ):
                rolled_over_response = {
                    "ok": True,
                    "top_opportunities": [{"sport": "WNBA"}],
                    "recommendations": [{"sport": "WNBA"}],
                    "by_sport": {"wnba": [{"sport": "WNBA"}]},
                    "board_contract": {"schema": "intelligence_board_v1", "cards": [{"sport": "WNBA"}]},
                    "analysis": None,
                    "portfolio": {},
                    "parlays": [],
                    "selected_date": tomorrow,
                    "state_last_updated": "2026-07-27T20:00:00Z",
                    "last_updated": "2026-07-27T20:00:00Z",
                    "snapshot_generated_at": "2026-07-27T20:00:00Z",
                    "candidate_count": 1,
                }

                def fake_write_latest_intelligence_state(state: dict[str, object]) -> dict[str, object]:
                    service._stop.set()
                    return dict(state)

                with patch.object(service, "_compute_board_publication_response", return_value=dict(rolled_over_response)):
                    with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=fake_write_latest_intelligence_state):
                        service._background_loop()

        self.assertNotIn(today_key, service._snapshots)
        self.assertIn(tomorrow_key, service._snapshots)
        # self._latest_key must NOT be promoted to a rolled-over, non-today
        # snapshot -- a further hardening added after this test's first cut
        # (see LATEST_KEY_PROMOTION_SKIPPED_NON_TODAY): promoting it here
        # would reintroduce the exact ambiguity this whole fix exists to
        # remove, just via self._latest_key instead of the storage key. A
        # rolled-over date is only ever reachable through its own key.
        self.assertIsNone(service._latest_key)
        self.assertEqual(service._snapshots[tomorrow_key].payload.get("date"), tomorrow)

    def test_background_loop_does_not_overwrite_a_good_snapshot_with_an_empty_recompute(self) -> None:
        # #100 follow-up, confirmed live 2026-07-27: the existing
        # SNAPSHOT_UPDATE_SKIPPED_AFTER_FAILURE guard (see the rollover test
        # above and its sibling for the raised-exception case) only fired
        # when the compute call itself raised (run_failed). A cycle that
        # completes WITHOUT raising but legitimately computes zero
        # candidates -- observed right after a concurrent deploy restarted
        # refresh-worker, before its own artifact/cache state had caught up
        # -- was not run_failed, so it silently overwrote a real 6-candidate
        # snapshot with an empty one, and self._latest_key followed it (its
        # own guard's `self._latest_key == snapshot.key` clause is trivially
        # true for the persistent "today" key on every recompute). This test
        # fails against the pre-fix source: run it there and the snapshot
        # comes back empty.
        service = IntelligenceStateService()
        service._interval_seconds = 0

        today = "2026-07-27"
        payload = {"question": "top edges today", "date": today}
        normalized = service._normalize_payload(payload)
        today_key = _payload_key(normalized)

        good_response = {
            "ok": True,
            "top_opportunities": [{"sport": "MLB"}] * 6,
            "recommendations": [{"sport": "MLB"}] * 6,
            "by_sport": {"mlb": [{"sport": "MLB"}] * 6},
            "board_contract": {"schema": "intelligence_board_v1", "cards": [{"sport": "MLB"}] * 6},
            "analysis": None,
            "portfolio": {},
            "parlays": [],
            "selected_date": today,
            "state_last_updated": "2026-07-27T19:35:01-05:00",
            "last_updated": "2026-07-27T19:35:01-05:00",
            "snapshot_generated_at": "2026-07-27T19:35:01-05:00",
            "candidate_count": 6,
        }
        service._snapshots[today_key] = IntelligenceSnapshot(
            key=today_key,
            payload=normalized,
            response=dict(good_response),
            computed_at="2026-07-27T19:35:01-05:00",
            source_fingerprint="",
        )
        service._latest_key = today_key

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            persisted_state = {
                "latest_key": today_key,
                "updated_at": "2026-07-27T19:35:01-05:00",
                "watched_payloads": {today_key: normalized},
                "pending_keys": {today_key: normalized},
                "snapshots": {today_key: dict(good_response)},
            }
            refresh_state_store.write_json_file(state_path, persisted_state)

            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(intelligence_state_module, "central_today_iso", return_value=today), patch.object(
                service, "_ensure_default_board_window_watched"
            ):
                empty_response = {
                    "ok": True,
                    "top_opportunities": [],
                    "recommendations": [],
                    "by_sport": {},
                    "board_contract": {"schema": "intelligence_board_v1", "cards": []},
                    "analysis": None,
                    "portfolio": {},
                    "parlays": [],
                    "selected_date": today,
                    "state_last_updated": "2026-07-28T00:59:00Z",
                    "last_updated": "2026-07-28T00:59:00Z",
                    "snapshot_generated_at": "2026-07-28T00:59:00Z",
                    "candidate_count": 0,
                }

                def fake_write_latest_intelligence_state(state: dict[str, object]) -> dict[str, object]:
                    service._stop.set()
                    return dict(state)

                with patch.object(service, "_compute_board_publication_response", return_value=dict(empty_response)):
                    with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=fake_write_latest_intelligence_state):
                        service._background_loop()

        self.assertEqual(service._latest_key, today_key)
        self.assertEqual(service._snapshots[today_key].response.get("candidate_count"), 6)
        self.assertEqual(len(service._snapshots[today_key].response.get("by_sport", {}).get("mlb", [])), 6)

    def test_state_compute_promotes_candidate_pool_when_ranking_returns_empty(self) -> None:
        service = IntelligenceStateService()

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 3,
            "candidate_pools": {},
            "global_pool": [
                {"name": "Play B", "sport_slug": "mlb", "market": "Hits", "score": 4.5, "confidence": 0.2, "updated_at": "2026-06-15T20:00:00Z"},
                {"name": "Play A", "sport_slug": "mlb", "market": "Hits", "confidence": 0.9, "updated_at": "2026-06-15T18:00:00Z"},
                {"name": "Play C", "sport_slug": "mlb", "market": "Hits", "updated_at": "2026-06-15T22:00:00Z"},
            ],
            "candidates": [
                {"name": "Play B", "sport_slug": "mlb", "market": "Hits", "score": 4.5, "confidence": 0.2, "updated_at": "2026-06-15T20:00:00Z"},
                {"name": "Play A", "sport_slug": "mlb", "market": "Hits", "confidence": 0.9, "updated_at": "2026-06-15T18:00:00Z"},
                {"name": "Play C", "sport_slug": "mlb", "market": "Hits", "updated_at": "2026-06-15T22:00:00Z"},
            ],
        }
        analysis_result = {
            "ok": True,
            "headline": "The Syndicate brief",
            "recommendations": [],
            "picks": [],
            "top_live_opportunities": [],
            "portfolio": {},
            "parlays": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                        with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=[]):
                            with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                                response = service._compute_response({"question": "top edges today", "date": "2026-06-15"}, force_refresh=True)

                self.assertGreater(response["candidate_count"], 0)
                self.assertEqual(response["candidate_count"], 3)
                self.assertEqual([item["name"] for item in response["top_opportunities"]], ["Play B", "Play A", "Play C"])
                self.assertEqual(response["analysis"]["recommendations"][0]["name"], "Play B")
                self.assertTrue(state_path.exists())
                self.assertTrue(board_snapshot_path.exists())
                reloaded = intelligence_state_module.read_latest_intelligence_state_response({"question": "top edges today", "date": "2026-06-15"}, force_refresh=True)
                self.assertIsInstance(reloaded, dict)
                self.assertEqual(int(reloaded.get("candidate_count") or 0), 3)
                self.assertEqual([item["name"] for item in (reloaded.get("top_opportunities") or [])], ["Play B", "Play A", "Play C"])

    def test_state_compute_normalizes_wnba_alias_candidates_before_ranking(self) -> None:
        service = IntelligenceStateService()

        candidate_pool = {
            "selected_date": "2026-06-15",
            "source_fingerprint": "fingerprint-wnba-1",
            "candidate_count": 1,
            "candidate_pools": {},
            "global_pool": [
                {
                    "sport": "WNBA",
                    "candidate_type": "prop",
                    "player": "Player A",
                    "market_type": "Assists",
                    "pick": "Over 7.5",
                    "odds_current": "55.6%",
                    "score": "55.6%",
                    "updated_at": "2026-06-15T20:00:00Z",
                }
            ],
            "candidates": [
                {
                    "sport": "WNBA",
                    "candidate_type": "prop",
                    "player": "Player A",
                    "market_type": "Assists",
                    "pick": "Over 7.5",
                    "odds_current": "55.6%",
                    "score": "55.6%",
                    "updated_at": "2026-06-15T20:00:00Z",
                }
            ],
        }
        analysis_result = {
            "ok": True,
            "headline": "The Syndicate brief",
            "recommendations": [],
            "picks": [],
            "top_live_opportunities": [],
            "portfolio": {},
            "parlays": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-wnba-1"):
                    with patch.object(service, "_build_candidate_pool", return_value=dict(candidate_pool)):
                        with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=[]):
                            with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value=dict(analysis_result)):
                                response = service._compute_response({"question": "top edges today", "date": "2026-06-15"}, force_refresh=True)

            self.assertEqual(response["candidate_count"], 1)
            self.assertEqual(len(response["top_opportunities"]), 1)
            self.assertEqual(response["top_opportunities"][0]["sport_slug"], "wnba")
            self.assertEqual(response["top_opportunities"][0]["entity"], "Player A")
            self.assertEqual(response["top_opportunities"][0]["market"], "Assists")
            self.assertEqual(response["analysis"]["recommendations"][0]["sport_slug"], "wnba")
            self.assertTrue(state_path.exists())
            self.assertTrue(board_snapshot_path.exists())

    def test_cached_intelligence_response_stays_on_fallback_when_cache_is_empty(self) -> None:
        payload = {"question": "top edges today", "date": "2026-06-15"}
        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None):
                cached_response, source = intelligence_module._cached_intelligence_response_with_source(payload)

        self.assertEqual(source, "fallback")
        self.assertIsNone(cached_response)

    def test_cached_intelligence_response_prefers_worker_state_over_board_snapshot(self) -> None:
        payload = {"question": "top edges today", "date": "2026-07-04"}
        worker_response = {
            "ok": True,
            "selected_date": "2026-07-04",
            "last_updated": "2026-07-04T18:40:54Z",
            "top_opportunities": [{"name": "Fresh Play"}],
            "analysis": {"recommendations": [{"name": "Fresh Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }
        board_snapshot_response = {
            "ok": True,
            "selected_date": "2026-06-29",
            "last_updated": "2026-06-29T20:40:54Z",
            "top_opportunities": [{"name": "Stale Play"}],
            "analysis": {"recommendations": [{"name": "Stale Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        with patch("syndicate.blueprints.intelligence._response_needs_refresh", return_value=False):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=dict(worker_response)):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(board_snapshot_response)):
                    cached_response, source = intelligence_module._cached_intelligence_response_with_source(payload)

        self.assertEqual(source, "worker")
        self.assertEqual(cached_response.get("selected_date"), "2026-07-04")
        self.assertEqual(cached_response.get("top_opportunities", [])[0]["name"], "Fresh Play")

    def test_read_latest_intelligence_state_prefers_worker_state_over_board_snapshot(self) -> None:
        worker_response = {
            "ok": True,
            "selected_date": "2026-07-04",
            "last_updated": "2026-07-04T18:40:54Z",
            "top_opportunities": [{"name": "Fresh Play"}],
            "analysis": {"recommendations": [{"name": "Fresh Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }
        board_snapshot_response = {
            "ok": True,
            "selected_date": "2026-06-29",
            "last_updated": "2026-06-29T20:40:54Z",
            "top_opportunities": [{"name": "Stale Play"}],
            "analysis": {"recommendations": [{"name": "Stale Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=dict(worker_response)):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(board_snapshot_response)):
                response = intelligence_module.read_latest_intelligence_state({"date": "2026-07-04"})

        self.assertEqual(response.get("selected_date"), "2026-07-04")
        self.assertEqual(response.get("top_opportunities", [])[0]["name"], "Fresh Play")

    def test_intelligence_home_renders_initial_board_shell(self) -> None:
        app = create_app()
        app.testing = True

        with app.test_client() as client:
            with patch("syndicate.blueprints.intelligence._cached_intelligence_response_with_source", return_value=(None, "fallback")):
                with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                    response = client.get("/intelligence")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        # Markers updated for the rewritten Betting Board UI (command bar /
        # filters / blotter / portfolio page) -- the old card-shell copy
        # ("Initial board", "Decision lanes", intelligence-hero/-lane__intro
        # classes) no longer exists in this template.
        self.assertIn("Betting Board", html)
        self.assertIn("Board snapshot", html)
        self.assertIn("board-toolbar", html)
        self.assertIn("board-empty", html)
        self.assertIn("/api/intelligence/query", html)
        self.assertNotIn("/api/syndicate/query", html)
        self.assertNotIn("/syndicate?question=", html)
        self.assertNotIn("powers Ask", html)
        mocked_queue.assert_called_once()

    def test_intelligence_home_honors_explicit_date_query_param(self) -> None:
        app = create_app()
        app.testing = True

        with app.test_client() as client:
            with patch("syndicate.blueprints.intelligence._cached_intelligence_response_with_source", return_value=(None, "fallback")):
                with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                    response = client.get("/intelligence?date=2026-06-13")

        self.assertEqual(response.status_code, 200)
        mocked_queue.assert_called_once()
        queued_payload = mocked_queue.call_args.args[0]
        self.assertEqual(queued_payload["date"], "2026-06-13")

    def test_intelligence_home_queues_refresh_when_cached_board_snapshot_is_stale(self) -> None:
        app = create_app()
        app.testing = True

        stale_response = {
            "ok": True,
            "selected_date": "2026-06-16",
            "last_updated": "2026-06-16T19:13:08Z",
            "top_opportunities": [{"name": "Stale Play"}],
            "by_sport": {},
            "analysis": {"recommendations": [{"name": "Stale Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        with app.test_client() as client:
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(stale_response)):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None):
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = client.get("/intelligence?date=2026-06-17")

        self.assertEqual(response.status_code, 200)
        mocked_queue.assert_called_once()

    def test_intelligence_home_shows_last_good_board_while_stale_same_date_refresh_queues(self) -> None:
        # A same-date pregame board that's simply old (e.g. a redeploy's
        # cold-start compute hasn't finished yet) should still render --
        # showing nothing while that catches up is worse UX than a slightly
        # stale board, and a refresh is queued regardless.
        aged_last_updated = (datetime.now(timezone.utc) - timedelta(seconds=600)).isoformat().replace("+00:00", "Z")
        aged_response = {
            "ok": True,
            "selected_date": "2026-06-17",
            "last_updated": aged_last_updated,
            "top_opportunities": [{"name": "Aged But Real Play"}],
            "by_sport": {},
            "analysis": {"recommendations": [{"name": "Aged But Real Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        app = create_app()
        app.testing = True

        with app.test_client() as client:
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(aged_response)):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None):
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = client.get("/intelligence?date=2026-06-17")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Aged But Real Play", html)
        mocked_queue.assert_called_once()

    def test_intelligence_home_forces_state_reload_before_cache_selection(self) -> None:
        app = create_app()
        app.testing = True

        expected_payload = {
            "question": "top edges today",
            "date": "2026-06-17",
            "mode": "recommendation",
            "sport": "all",
            "game_state": "all",
            "timing": "all",
            "include_props": True,
            "include_games": True,
            "force_refresh": True,
        }

        with app.test_client() as client:
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None) as mocked_board_snapshot:
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None) as mocked_state_response:
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = client.get("/intelligence?date=2026-06-17")

        self.assertEqual(response.status_code, 200)
        mocked_board_snapshot.assert_called_once_with(expected_payload, force_refresh=True)
        # The plain state-cache read deliberately does NOT force reload or
        # fall back to a stale latest snapshot here -- only the board
        # snapshot read (checked first, above) is forced; this read is a
        # cheap secondary check against the in-memory cache only.
        mocked_state_response.assert_called_once_with(expected_payload, force_refresh=False, allow_latest_fallback=False)
        mocked_queue.assert_called_once()

    def test_intelligence_home_computes_render_fallback_when_cache_is_missing(self) -> None:
        app = create_app()
        app.testing = True

        empty_cached_response = {
            "ok": True,
            "top_opportunities": [],
            "by_sport": {},
            "analysis": {
                "recommendations": [],
                "picks": [],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_client() as client:
            with patch.dict(os.environ, {"SYNDICATE_HOSTED": "true"}, clear=False):
                with patch("syndicate.blueprints.intelligence._cached_intelligence_response_with_source", return_value=(dict(empty_cached_response), "worker")):
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = client.get("/intelligence?date=2026-06-17")

        self.assertEqual(response.status_code, 200)
        mocked_queue.assert_called_once()

    def test_intelligence_home_suppresses_live_snapshot_missing_hydration(self) -> None:
        app = create_app()
        app.testing = True

        stale_live_response = {
            "ok": True,
            "selected_date": "2026-06-17",
            "top_opportunities": [
                {
                    "name": "Live Play",
                    "event_id": "evt-1",
                    "is_live": True,
                    "status_display": "Live",
                    "status_context": "In Progress",
                    "movement_history": [{"timestamp": "2026-06-17T17:15:00Z"}],
                }
            ],
            "by_sport": {},
            "analysis": {
                "recommendations": [
                    {
                        "name": "Live Play",
                        "event_id": "evt-1",
                        "is_live": True,
                        "status_display": "Live",
                        "status_context": "In Progress",
                        "movement_history": [{"timestamp": "2026-06-17T17:15:00Z"}],
                    }
                ],
                "top_live_opportunities": [],
                "picks": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_client() as client:
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(stale_live_response)):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None):
                    with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh") as mocked_queue:
                        response = client.get("/intelligence?date=2026-06-17")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertNotIn("Live Play", html)
        mocked_queue.assert_called_once()

    def test_query_endpoint_returns_empty_board_when_cached_live_snapshot_is_missing_hydration(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        stale_live_response = {
            "ok": True,
            "selected_date": "2026-06-17",
            "top_opportunities": [
                {
                    "name": "Live Play",
                    "event_id": "evt-1",
                    "is_live": True,
                    "status_display": "Live",
                    "status_context": "In Progress",
                    "movement_history": [{"timestamp": "2026-06-17T17:15:00Z"}],
                }
            ],
            "by_sport": {},
            "analysis": {
                "recommendations": [
                    {
                        "name": "Live Play",
                        "event_id": "evt-1",
                        "is_live": True,
                        "status_display": "Live",
                        "status_context": "In Progress",
                        "movement_history": [{"timestamp": "2026-06-17T17:15:00Z"}],
                    }
                ],
                "top_live_opportunities": [],
                "picks": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "top edges today", "date": "2026-06-17"},
        ):
            with patch(
                "syndicate.blueprints.intelligence.read_latest_intelligence_state",
                return_value={
                    "ok": True,
                    "top_opportunities": [{"name": "Live Play", "movement": {"line_delta": 0.5, "trend": "up"}}],
                    "by_sport": {},
                    "analysis": {
                        "recommendations": [
                            {
                                "name": "Live Play",
                                "event_id": "evt-1",
                                "is_live": True,
                                "status_display": "Live",
                                "status_context": "In Progress",
                                "movement_history": [{"timestamp": "2026-06-17T17:15:00Z"}],
                            }
                        ],
                        "top_live_opportunities": [],
                        "picks": [],
                        "portfolio": {},
                        "parlays": [],
                    },
                },
            ):
                response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(payload["response"]["top_opportunities"]), 1)
        self.assertEqual(payload["response"]["top_opportunities"][0]["name"], "Live Play")
        self.assertEqual(payload["response"]["analysis"]["recommendations"][0]["name"], "Live Play")
        self.assertEqual(payload["debug_source"], "snapshot_read")

    def test_query_endpoint_preserves_recommendation_history_from_engine_response(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        engine_response = {
            "ok": True,
            "headline": "The Syndicate brief",
            "selected_date": "2026-06-13",
            "board_contract": {"schema": "intelligence_board_v1", "lane_counts": {"live": 1, "pregame": 0}, "active_lanes": ["live"], "cards": []},
            "recommendation_history": {"history_status": "available", "sample_size": 4, "settled_count": 3},
            "portfolio_tracking": {"open_exposure": 0.12, "risk_level": "low", "wager_count": 1},
            "portfolio_events": {"event_count": 2, "added_count": 1, "removed_count": 1, "adjusted_count": 0},
            "portfolio_event_records": [{"portfolio_event_id": "evt_1", "record_type": "portfolio_event"}],
            "recommendations": [],
            "parlays": [],
            "top_opportunities": [{"name": "Jayson Tatum Over 28.5"}],
            "by_sport": {},
        }

        with app.test_request_context(
            "/api/intelligence/query",
            method="POST",
            json={"question": "Analyze Jayson Tatum tonight", "date": "2026-06-13"},
        ):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(engine_response)):
                response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertIn("response", payload)
        self.assertEqual(payload["response"]["recommendation_history"]["history_status"], "available")
        self.assertEqual(payload["response"]["portfolio_tracking"]["risk_level"], "low")
        self.assertEqual(payload["response"]["portfolio_events"]["event_count"], 2)
        self.assertEqual(payload["response"]["portfolio_event_records"][0]["portfolio_event_id"], "evt_1")
        self.assertEqual(payload["response"]["board_contract"]["schema"], "intelligence_board_v1")

    def test_query_endpoint_uses_combined_response_when_no_date_and_flag_enabled(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        combined_response = {
            "ok": True,
            "selected_date": None,
            "dates_covered": ["2026-07-27", "2026-07-28"],
            "top_opportunities": [{"name": "Combined Play"}],
            "recommendations": [{"name": "Combined Play"}],
            "by_sport": {"mlb": [{"name": "Combined Play"}]},
            "candidate_count": 1,
        }

        with app.test_request_context("/api/intelligence/query", method="POST", json={"question": "top edges today"}):
            with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_COMBINED_BOARD_DEFAULT": "true"}, clear=False):
                with patch(
                    "syndicate.blueprints.intelligence.read_combined_intelligence_response",
                    return_value=dict(combined_response),
                ) as mocked_combined:
                    response = intelligence_query_api()

        mocked_combined.assert_called_once()
        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertIsNone(payload["selected_date"])
        self.assertEqual(payload["dates_covered"], ["2026-07-27", "2026-07-28"])
        self.assertEqual(payload["response"]["top_opportunities"][0]["name"], "Combined Play")

    def test_query_endpoint_uses_combined_response_for_explicit_date_when_flag_enabled(self) -> None:
        # Real bug found live 2026-07-28: an explicit date used to always
        # bypass the combined reader (see the deleted
        # test_query_endpoint_never_uses_combined_response_when_date_explicit,
        # which encoded that as a guarantee) and fall to the older
        # snapshot_read/board_snapshot cascade instead -- which is a
        # DIFFERENT, independently-computed candidate pool, not just a
        # differently-filtered view of the same one. Confirmed via matching
        # production API calls: the identical nominal "today" query returned
        # 72 candidates with no date vs. 54 with an explicit date=today. The
        # combined reader already takes a `dates` list for exactly this case
        # -- windowed to one date -- so an explicit date now stays on this
        # path (with the flag on) instead of triggering a second, divergent
        # computation of "today's board."
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        combined_response = {
            "ok": True,
            "selected_date": None,
            "dates_covered": ["2026-07-27"],
            "top_opportunities": [{"name": "Combined Play"}],
            "recommendations": [{"name": "Combined Play"}],
            "by_sport": {"mlb": [{"name": "Combined Play"}]},
            "candidate_count": 1,
        }

        with app.test_request_context(
            "/api/intelligence/query", method="POST", json={"question": "top edges today", "date": "2026-07-27"}
        ):
            with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_COMBINED_BOARD_DEFAULT": "true"}, clear=False):
                with patch(
                    "syndicate.blueprints.intelligence.read_combined_intelligence_response",
                    return_value=dict(combined_response),
                ) as mocked_combined:
                    response = intelligence_query_api()

        mocked_combined.assert_called_once_with(dates=["2026-07-27"], sport="all", limit=None)
        payload = response.get_json()
        self.assertIsNotNone(payload)
        # The explicit date the caller asked for must come back on the
        # response, not None -- #113/#114 wired intelligence.html's
        # board-freshness-chip and #board-date input sync off this exact
        # field, so a None here for an explicit-date request silently
        # un-fixes both of those.
        self.assertEqual(payload["selected_date"], "2026-07-27")
        self.assertEqual(payload["response"]["top_opportunities"][0]["name"], "Combined Play")

    def test_query_endpoint_default_unchanged_when_combined_flag_disabled(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        engine_response = {
            "ok": True,
            "selected_date": "2026-07-27",
            "top_opportunities": [{"name": "Today Play"}],
            "recommendations": [{"name": "Today Play"}],
            "by_sport": {"mlb": [{"name": "Today Play"}]},
        }

        with app.test_request_context("/api/intelligence/query", method="POST", json={"question": "top edges today"}):
            os.environ.pop("SYNDICATE_INTELLIGENCE_COMBINED_BOARD_DEFAULT", None)
            with patch(
                "syndicate.blueprints.intelligence.read_combined_intelligence_response",
                side_effect=AssertionError("combined reader must not be called when the flag is off"),
            ):
                # DATE ROT, fixed by pinning rather than by re-dating the
                # fixture. This test had been red on a clean checkout since
                # 2026-07-29 and would have rotted again on any fresh
                # hardcoded date.
                #
                # The request is the DATELESS default question, which
                # _normalize_default_query_payload stamps with
                # central_today_iso(). Once real "today" drifted past the
                # fixture's 2026-07-27, the non-combined cascade below did
                # exactly what it is written to do: _response_needs_refresh
                # rejected the cached response on request-date != response-date,
                # and _stale_within_threshold (max_age_days=2) then refused it
                # as a stale fallback too, so the route correctly served
                # _empty_default_intelligence_response() and
                # top_opportunities came back []. That cascade is deliberate
                # -- serving a settled slate from weeks ago as "today's board"
                # is the misleading-display bug it exists to prevent -- so the
                # source is right and the fixture was wrong.
                #
                # Pinning "today" to the fixture's own date keeps this test on
                # the branch it is actually about (flag off -> default path,
                # combined reader never called) instead of silently
                # re-measuring the staleness cascade, which has its own tests.
                # central_today_iso is imported into the blueprint's namespace
                # (syndicate/blueprints/intelligence.py:38), so this is the
                # one name the route resolves through.
                with patch("syndicate.blueprints.intelligence.central_today_iso", return_value="2026-07-27"):
                    with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(engine_response)):
                        response = intelligence_query_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(payload["response"]["top_opportunities"][0]["name"], "Today Play")

    def test_home_route_uses_combined_response_when_no_date_and_flag_enabled(self) -> None:
        app = create_app()
        combined_response = {
            "ok": True,
            "selected_date": None,
            "top_opportunities": [{"name": "Combined Play"}],
            "recommendations": [{"name": "Combined Play"}],
            "by_sport": {"mlb": [{"name": "Combined Play"}]},
        }
        with app.test_client() as client:
            with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_COMBINED_BOARD_DEFAULT": "true"}, clear=False):
                with patch(
                    "syndicate.blueprints.intelligence.read_combined_intelligence_response",
                    return_value=dict(combined_response),
                ) as mocked_combined:
                    response = client.get("/intelligence")
        mocked_combined.assert_called_once()
        self.assertEqual(response.status_code, 200)

    def test_home_route_explicit_date_query_param_uses_combined_response_when_flag_enabled(self) -> None:
        # Same fix as test_query_endpoint_uses_combined_response_for_explicit_date_when_flag_enabled,
        # applied to the SSR page route -- it had the identical
        # not-explicit-date gate and the identical bug.
        app = create_app()
        combined_response = {
            "ok": True,
            "selected_date": None,
            "top_opportunities": [{"name": "Combined Play"}],
            "recommendations": [{"name": "Combined Play"}],
            "by_sport": {"mlb": [{"name": "Combined Play"}]},
        }
        with app.test_client() as client:
            with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_COMBINED_BOARD_DEFAULT": "true"}, clear=False):
                with patch(
                    "syndicate.blueprints.intelligence.read_combined_intelligence_response",
                    return_value=dict(combined_response),
                ) as mocked_combined:
                    response = client.get("/intelligence?date=2026-07-27")
        mocked_combined.assert_called_once_with(dates=["2026-07-27"], sport="all")
        self.assertEqual(response.status_code, 200)

    def test_portfolio_event_endpoint_records_manual_event_bundle(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        bundle = {
            "schema_version": 1,
            "prediction": {"prediction_id": "pred_123"},
            "recommendations": [],
            "artifact_metadata": {},
            "portfolio_tracking": {"open_exposure": 0.25, "risk_level": "medium", "wager_count": 1},
            "portfolio_events": {"event_count": 1, "added_count": 1, "removed_count": 0, "adjusted_count": 0},
            "portfolio_event_records": [{"portfolio_event_id": "evt_123", "prediction_id": "pred_123", "recommendation_id": "rec_123", "record_type": "portfolio_event"}],
            "history": {"history_status": "empty", "sample_size": 0},
        }

        with app.test_request_context(
            "/api/intelligence/portfolio-event",
            method="POST",
            json={
                "question": "manual add",
                "selected_date": "2026-06-13",
                "portfolio_event": {"action": "add", "status": "open", "name": "Boston Celtics", "market": "points", "prediction_id": "pred_123", "recommendation_id": "rec_123"},
            },
        ):
            with patch("syndicate.blueprints.intelligence.build_intelligence_evaluation_bundle", return_value=dict(bundle)) as mocked_build:
                response = intelligence_portfolio_event_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["ok"], True)
        self.assertEqual(payload["portfolio_event"]["action"], "add")
        self.assertEqual(payload["portfolio_event"]["prediction_id"], "pred_123")
        self.assertEqual(payload["portfolio_event"]["recommendation_id"], "rec_123")
        self.assertEqual(payload["portfolio_events"]["event_count"], 1)
        self.assertEqual(payload["portfolio_event_records"][0]["portfolio_event_id"], "evt_123")
        self.assertEqual(payload["portfolio_event_records"][0]["prediction_id"], "pred_123")
        self.assertEqual(payload["portfolio_event_records"][0]["recommendation_id"], "rec_123")
        mocked_build.assert_called_once()

    def test_status_endpoint_falls_back_to_empty_status_when_snapshot_is_missing(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value={}) as mocked_read:
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        self.assertEqual((payload.get("status") or {}).get("board_contract", {}).get("schema"), "intelligence_board_v1")
        self.assertEqual((payload.get("status") or {}).get("top_opportunities"), [])
        self.assertGreaterEqual(mocked_read.call_count, 2)
        first_payload = mocked_read.call_args_list[0].args[0]
        self.assertEqual(first_payload.get("question"), "top edges today")
        self.assertEqual(first_payload.get("mode"), "recommendation")
        self.assertEqual(first_payload.get("date"), "2026-06-10")

    def test_status_endpoint_defaults_to_today_when_missing(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        with app.test_request_context("/api/intelligence/status", method="GET"):
            with patch("syndicate.blueprints.intelligence.central_today_iso", return_value="2026-07-04"):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value={}) as mocked_read:
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        # An empty read_latest_intelligence_state combined with a real
        # (unmocked) board-snapshot read that also has no board content for
        # this fixture drives intelligence_status_api() into its final
        # fallback branch, which re-reads read_latest_intelligence_state a
        # third time -- 2 is the minimum, not an exact count. Matches the
        # assertGreaterEqual pattern already used by the sibling test above.
        self.assertGreaterEqual(mocked_read.call_count, 2)
        first_payload = mocked_read.call_args_list[0].args[0]
        self.assertEqual(first_payload.get("question"), "top edges today")
        self.assertEqual(first_payload.get("mode"), "recommendation")
        self.assertEqual(first_payload.get("date"), "2026-07-04")

    def test_status_endpoint_uses_latest_board_snapshot_when_state_is_date_mismatched(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        latest_snapshot = {
            "ok": True,
            "top_opportunities": [{"name": "Play 1"}],
            "by_sport": {"mlb": [{"name": "Play 1"}]},
            "analysis": {
                "recommendations": [{"name": "Play 1"}],
                "top_live_opportunities": [{"name": "Play 1"}],
                "portfolio": {},
                "parlays": [],
            },
            "board_contract": {"schema": "intelligence_board_v1", "top_overall": [], "by_sport": {}, "live": [], "pregame": [], "portfolio": {}, "parlays": []},
        }

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value={}):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(latest_snapshot)) as mocked_snapshot:
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["candidate_count"], 1)
        self.assertEqual((payload.get("status") or {}).get("top_opportunities", [])[0]["name"], "Play 1")
        mocked_snapshot.assert_called_once()

    def test_status_endpoint_single_copy_switch(self) -> None:
        """SYNDICATE_INTELLIGENCE_STATUS_SINGLE_COPY: board served once under `status`; absent = off = old shape."""
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)
        snapshot = {
            "ok": True,
            "candidate_count": 1,
            "top_opportunities": [{"name": "Play 1"}],
            "by_sport": {"mlb": [{"name": "Play 1"}]},
            "analysis": {"recommendations": [{"name": "Play 1"}], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
            "board_contract": {"schema": "intelligence_board_v1", "top_overall": [], "by_sport": {}, "live": [], "pregame": [], "portfolio": {}, "parlays": []},
        }

        def serve(env_value):
            env = {k: v for k, v in os.environ.items() if k != "SYNDICATE_INTELLIGENCE_STATUS_SINGLE_COPY"}
            if env_value is not None:
                env["SYNDICATE_INTELLIGENCE_STATUS_SINGLE_COPY"] = env_value
            with patch.dict(os.environ, env, clear=True):
                with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
                    with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value={}):
                        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(snapshot)):
                            response = intelligence_status_api()
            return response.get_data(), response.get_json()

        absent_body, absent = serve(None)
        off_body, _ = serve("0")
        on_body, on = serve("1")
        # Reachability: the switch changes the output, and off is the absent shape byte for byte.
        self.assertEqual(absent_body, off_body)
        self.assertNotEqual(absent_body, on_body)
        self.assertIn("top_opportunities", absent)
        self.assertNotIn("status_single_copy", absent)
        # On: every dict/list leaves the top level, scalars stay, the nested copy is whole.
        self.assertTrue(on["status_single_copy"])
        for key in ("top_opportunities", "by_sport", "analysis", "board_contract"):
            self.assertNotIn(key, on)
            self.assertIn(key, on["status"])
        self.assertEqual(on["status"]["top_opportunities"][0]["name"], "Play 1")
        self.assertEqual(on["debug_source"], "snapshot_read")
        self.assertLess(len(on_body), len(absent_body))

    def test_status_endpoint_prefers_board_snapshot_when_state_is_empty(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        empty_state = {
            "ok": True,
            "candidate_count": 0,
            "top_opportunities": [],
            "analysis": {
                "recommendations": [],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
                "movement": {},
            },
            "board_contract": {"schema": "intelligence_board_v1", "top_overall": [], "by_sport": {}, "live": [], "pregame": [], "portfolio": {}, "parlays": []},
        }
        board_snapshot = {
            "ok": True,
            "candidate_count": 19,
            "top_opportunities": [{"name": f"Play {index}"} for index in range(1, 20)],
            "recommendations": [{"name": f"Play {index}"} for index in range(1, 20)],
            "analysis": {
                "recommendations": [{"name": f"Play {index}"} for index in range(1, 20)],
                "top_live_opportunities": [{"name": f"Play {index}"} for index in range(1, 20)],
                "portfolio": {},
                "parlays": [],
            },
            "board_contract": {"schema": "intelligence_board_v1", "top_overall": [{"name": "Play 1"}], "by_sport": {}, "live": [], "pregame": [], "portfolio": {}, "parlays": []},
        }

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", side_effect=[dict(empty_state), dict(empty_state)]):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(board_snapshot)):
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["candidate_count"], 19)
        self.assertEqual(len((payload.get("status") or {}).get("top_opportunities", [])), 19)
        self.assertEqual((payload.get("status") or {}).get("top_opportunities", [])[0]["name"], "Play 1")

    def test_status_endpoint_includes_state_debug_fields(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        state_response = {
            "ok": True,
            "last_updated": "2026-06-11T16:05:00Z",
            "candidate_pool": {"candidates": [{"name": "Play 1"}]},
        }
        board_response = {
            "ok": True,
            "last_updated": "2026-06-11T16:05:00Z",
            "candidate_pool": {"candidates": [{"name": "Play 1"}]},
        }

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(state_response)):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(payload["state_last_updated"], "2026-06-11T16:05:00Z")
        self.assertEqual(payload["candidate_count"], 1)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache, no-store, must-revalidate")
        self.assertEqual(response.headers.get("Pragma"), "no-cache")
        self.assertEqual(response.headers.get("Expires"), "0")

    def test_status_endpoint_hydrates_opportunities_from_analysis_only_state(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        analysis_only_state = {
            "ok": True,
            "analysis": {
                "recommendations": [{"name": "Play 1"}],
                "picks": [],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
            },
        }

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=dict(analysis_only_state)):
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual((payload.get("status") or {}).get("top_opportunities", [])[0]["name"], "Play 1")
        self.assertEqual(payload["candidate_count"], 1)
        self.assertEqual(payload["debug_source"], "snapshot_read")

    def test_status_endpoint_forces_state_snapshot_reload(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        state_response = {
            "ok": True,
            "last_updated": "2026-06-11T16:05:00Z",
            "candidate_pool": {"candidates": [{"name": "Play 1"}]},
        }

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(state_response)) as mocked_state_response:
                response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        self.assertGreaterEqual(mocked_state_response.call_count, 2)
        first_payload = mocked_state_response.call_args_list[0].args[0]
        self.assertEqual(first_payload.get("question"), "top edges today")
        self.assertEqual(first_payload.get("mode"), "recommendation")
        self.assertEqual(first_payload.get("date"), "2026-06-10")
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache, no-store, must-revalidate")
        self.assertEqual(response.headers.get("Pragma"), "no-cache")
        self.assertEqual(response.headers.get("Expires"), "0")

    def test_status_endpoint_does_not_compute_when_snapshot_is_missing(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value={}):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(payload["debug_source"], "snapshot_read")
        self.assertEqual((payload.get("status") or {}).get("candidate_count", 0), 0)
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache, no-store, must-revalidate")
        self.assertEqual(response.headers.get("Pragma"), "no-cache")
        self.assertEqual(response.headers.get("Expires"), "0")

    def test_status_endpoint_preserves_board_trace_metadata(self) -> None:
        app = Flask(__name__)
        app.register_blueprint(intelligence_bp)

        state_response = {
            "ok": True,
            "last_updated": "2026-06-11T16:05:00Z",
            "top_opportunities": [
                {
                    "name": "Aaron Judge Over 1.5 Hits",
                    "sport": "mlb",
                    "sport_slug": "mlb",
                    "market": "Hits",
                    "score": 91.0,
                    "provenance": {
                        "source": "reports/intelligence/query_state_cache.json",
                        "source_id": "cand_123",
                        "selected_date": "2026-06-25",
                    },
                    "sport_context": {"matchup": "NYY at BOS"},
                }
            ],
            "analysis": {"recommendations": []},
            "board_contract": {
                "schema": "intelligence_board_v1",
                "cards": [
                    {
                        "name": "Aaron Judge Over 1.5 Hits",
                        "sport": "mlb",
                        "sport_slug": "mlb",
                        "market": "Hits",
                        "trace_path": "reports/intelligence/query_state_cache.json",
                        "trace": {
                            "source": "reports/intelligence/query_state_cache.json",
                            "source_id": "cand_123",
                            "selected_date": "2026-06-25",
                            "matchup": "NYY at BOS",
                        },
                    }
                ],
            },
        }

        with app.test_request_context("/api/intelligence/status?date=2026-06-10", method="GET"):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state", return_value=dict(state_response)):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=dict(state_response)):
                    response = intelligence_status_api()

        payload = response.get_json()
        self.assertIsNotNone(payload)
        board_contract = (payload or {}).get("status", {}).get("board_contract", {})
        self.assertEqual((board_contract.get("cards") or [])[0].get("trace_path"), "reports/intelligence/query_state_cache.json")
        self.assertEqual((board_contract.get("cards") or [])[0].get("trace", {}).get("source_id"), "cand_123")

    def test_board_snapshot_promotes_board_contract_cards_into_visible_opportunities(self) -> None:
        snapshot = {
            "updated_at": "2026-06-11T16:05:00Z",
            "response": {
                "board_contract": {
                    "schema": "intelligence_board_v1",
                    "cards": [
                        {
                            "name": "Live Play",
                            "sport": "nba",
                            "sport_slug": "nba",
                            "market": "points",
                            "line": 28.5,
                            "odds": "-110",
                            "projected": 30.1,
                            "live_projection": 31.2,
                            "is_live": True,
                            "status_display": "Live",
                            "status_context": "In Progress",
                        },
                        {
                            "name": "Pregame Play",
                            "sport": "wnba",
                            "sport_slug": "wnba",
                            "market": "assists",
                            "line": 5.5,
                            "odds": "+104",
                            "projected": 6.1,
                            "is_live": False,
                            "status_display": "7:10 PM CT",
                            "status_context": "Scheduled",
                        },
                    ],
                    "lane_counts": {"live": 1, "pregame": 1, "archived": 0},
                    "active_lanes": ["live", "pregame"],
                }
            },
        }

        with patch("pipeline.intelligence_state.read_json_file", return_value=dict(snapshot)):
            promoted = intelligence_state_module.read_latest_intelligence_board_snapshot_response({"date": "2026-06-11"})

        self.assertIsNotNone(promoted)
        self.assertEqual(len(promoted.get("top_opportunities") or []), 2)
        self.assertEqual((promoted.get("top_opportunities") or [])[0].get("name"), "Live Play")
        self.assertEqual(len(promoted.get("recommendations") or []), 2)
        self.assertEqual(len(promoted.get("top_live_opportunities") or []), 1)
        self.assertEqual((promoted.get("top_live_opportunities") or [])[0].get("name"), "Live Play")
        self.assertEqual(sorted(promoted.get("by_sport") or {}), ["nba", "wnba"])

    def test_status_exposes_freshness_sla_fields(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 30
        current_timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        snapshot = IntelligenceSnapshot(
            key="abc",
            payload={"question": "top edges today"},
            response={"ok": True},
            computed_at=current_timestamp,
            source_fingerprint="fingerprint-1",
        )
        service._snapshots[snapshot.key] = snapshot
        service._latest_key = snapshot.key

        with patch.object(service, "_sync_persisted_state_locked") as mocked_sync:
            status = service.status()

        mocked_sync.assert_called_once()
        self.assertIn("latestSnapshotAgeSeconds", status)
        self.assertIn("freshnessSlaSeconds", status)
        self.assertIn("freshnessStatus", status)
        self.assertIn("isFresh", status)
        self.assertEqual(status["freshnessSlaSeconds"], 30)
        self.assertEqual(status["freshnessStatus"], "fresh")
        self.assertTrue(status["isFresh"])

    def test_debug_state_fields_prefers_worker_state_meta_timestamp(self) -> None:
        payload = {
            "last_updated": "2026-06-29T20:40:54-05:00",
            "state_meta": {"computed_at": "2026-07-04T21:00:00Z"},
            "candidate_count": 38,
        }

        fields = intelligence_module._debug_state_fields(payload, source="snapshot_read")

        self.assertEqual(fields["state_last_updated"], "2026-07-04T21:00:00Z")
        self.assertEqual(fields["debug_source"], "snapshot_read")

    def test_status_page_renders_coverage_html_instead_of_redirecting(self) -> None:
        """REPLACES test_status_page_redirects_to_api_status `[user decision,
        2026-09-09]`.

        The redirect it pinned was a real defect wearing a passing test. Its
        target, `/api/intelligence/status`, serves the intelligence BOARD
        STATE -- not coverage -- so the board's "Data coverage" pill sent
        people to unrendered JSON that answered a different question, and
        `intelligence_status.html` sat orphaned with no caller for three
        months.

        The route now reads a worker-published artifact. It still must never
        BUILD one: `build_intelligence_status()` is the call recorded in this
        module as exceeding a 2GB service on its own. That guarantee is tested
        in `tests/test_coverage_report_artifact.py`, which sabotages the
        builder and requires the page to render anyway.

        Uses create_app() rather than a bare Flask(__name__): the blueprint
        renders a template now, and a bare app rooted at the tests package
        resolves no template folder.
        """
        from syndicate.app import create_app

        app = create_app()
        app.testing = True
        response = app.test_client().get("/intelligence/status?date=2026-06-10")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["Content-Type"])
        self.assertIn("The Syndicate data coverage page", response.get_data(as_text=True))

    def test_default_intelligence_query_does_not_use_stale_latest_board_snapshot_fallback(self) -> None:
        response_payload = {
            "ok": True,
            "selected_date": "2026-07-02",
            "top_opportunities": [{"name": "Fallback Play", "sport_slug": "mlb", "market": "Hits"}],
            "by_sport": {"mlb": [{"name": "Fallback Play", "sport_slug": "mlb", "market": "Hits"}]},
            "analysis": {"recommendations": [{"name": "Fallback Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
            "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "Fallback Play"}]},
        }

        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", side_effect=[None, dict(response_payload)]):
            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None):
                cached_response, source = intelligence_module._cached_intelligence_response_with_source(
                    {"question": "top edges today", "date": "2026-07-03"},
                    force_refresh=False,
                )

        self.assertIsNone(cached_response)
        self.assertEqual(source, "fallback")

    def test_compute_response_reuses_source_cache_until_state_changes(self) -> None:
        service = IntelligenceStateService()
        payload = {"question": "top edges today", "date": "2026-06-10", "limit": 5}
        app = Flask(__name__)

        base_status = {
            "selected_date": "2026-06-10",
            "tracked_summary": {"tracked_ok": 1, "tracked_total": 1},
            "advanced_summary": {"tracked_ok": 1, "tracked_total": 1},
            "readiness_gate": {"ok": True},
            "sports": [
                {
                    "slug": "mlb",
                    "name": "MLB",
                    "context_label": "2026-06-10",
                    "data_health": "ready",
                    "active_today": True,
                    "tracked_ready": True,
                    "advanced_ready": True,
                    "advanced_gate": {"ready": True},
                    "data_warnings": [],
                    "artifacts": [{"label": "Live lens report", "path": "reports/intelligence/example.json", "exists": True, "tracked": True, "inside_repo": True}],
                    "advanced_inputs": [],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            manifests_root = reports_root / "manifests"
            manifests_root.mkdir(parents=True, exist_ok=True)
            manifest_path = manifests_root / "mlb.json"
            manifest_path.write_text(
                '{"sport":"mlb","last_updated":"2026-06-10T10:00:00Z","artifact_paths":["reports/intelligence/example.json"],"status":"complete"}',
                encoding="utf-8",
            )

            with app.app_context():
                with patch("pipeline.intelligence_state.reports_root", return_value=reports_root):
                    with patch("pipeline.intelligence_state.build_intelligence_status", return_value=base_status):
                        with patch.object(service, "_build_candidate_pool", return_value={"candidate_count": 1, "candidate_pools": {"mlb": [{"candidate_id": "cand-1", "name": "Play 1", "sport": "MLB", "market": "Hits", "score": 91.0}]}, "global_pool": [{"candidate_id": "cand-1", "name": "Play 1", "sport": "MLB", "market": "Hits", "score": 91.0}], "candidates": [{"candidate_id": "cand-1", "name": "Play 1", "sport": "MLB", "market": "Hits", "score": 91.0}]}):
                            with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=[{"name": "Play 1", "sport": "MLB", "market": "Hits", "score": 91.0}]) as mocked_rank:
                                with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value={"headline": "Test", "recommendations": []}) as mocked_pipeline:
                                    with patch("pipeline.intelligence_state.logger.info") as mocked_logger:
                                        first = service._compute_response(payload)
                                        second = service._compute_response(payload)
                                        manifest_path.write_text(
                                            '{"sport":"mlb","last_updated":"2026-06-10T10:05:00Z","artifact_paths":["reports/intelligence/example.json","reports/intelligence/extra.json"],"status":"complete"}',
                                            encoding="utf-8",
                                        )
                                        third = service._compute_response(payload)

        self.assertEqual(first, second)
        self.assertEqual(first["top_opportunities"], third["top_opportunities"])
        self.assertIn("candidate_pool", first)
        self.assertEqual(first["candidate_pool"]["candidate_count"], 1)
        self.assertEqual(set(first["candidate_pool"]["candidate_pools"].keys()), {"mlb"})
        self.assertEqual(first["candidate_pool"]["global_pool"], first["candidate_pool"]["candidates"])
        self.assertEqual(first["candidate_pool"]["candidates"][0]["candidate_id"], second["candidate_pool"]["candidates"][0]["candidate_id"])
        self.assertEqual(first["candidate_pool"]["candidates"][0]["candidate_id"], third["candidate_pool"]["candidates"][0]["candidate_id"])
        logged_stages = []
        for call in mocked_logger.call_args_list:
            try:
                payload_log = json.loads(call.args[0])
            except Exception:
                continue
            if isinstance(payload_log, dict) and payload_log.get("stage"):
                logged_stages.append(payload_log["stage"])
        self.assertIn("data_ingestion", logged_stages)
        self.assertIn("candidate_scoring", logged_stages)
        self.assertIn("response_building", logged_stages)
        self.assertIn("request_total", logged_stages)
        self.assertEqual(mocked_pipeline.call_count, 2)

    def test_persist_locked_writes_dated_board_snapshot_for_wnba_only_response(self) -> None:
        service = IntelligenceStateService()

        response = {
            "ok": True,
            "selected_date": "2026-07-12",
            "state_last_updated": "2026-07-12T20:00:00Z",
            "last_updated": "2026-07-12T20:00:00Z",
            "snapshot_generated_at": "2026-07-12T20:00:00Z",
            "candidate_count": 6,
            "top_opportunities": [
                {"name": f"WNBA Play {index}", "sport": "wnba", "sport_slug": "wnba"}
                for index in range(1, 7)
            ],
            "recommendations": [
                {"name": f"WNBA Play {index}", "sport": "wnba", "sport_slug": "wnba"}
                for index in range(1, 7)
            ],
            "by_sport": {
                "wnba": [
                    {"name": f"WNBA Play {index}", "sport": "wnba", "sport_slug": "wnba"}
                    for index in range(1, 7)
                ]
            },
            "analysis": {
                "recommendations": [
                    {"name": f"WNBA Play {index}", "sport": "wnba", "sport_slug": "wnba"}
                    for index in range(1, 7)
                ],
                "picks": [],
                "top_live_opportunities": [],
                "portfolio": {},
                "parlays": [],
            },
            "board_contract": {
                "schema": "intelligence_board_v1",
                "cards": [
                    {"name": f"WNBA Play {index}", "sport": "wnba", "sport_slug": "wnba"}
                    for index in range(1, 7)
                ],
            },
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            state_path = reports_root / "intelligence" / "query_state_cache.json"
            board_snapshot_path = reports_root / "intelligence" / "board_snapshot.json"
            daily_board_snapshot_path = reports_root / "intelligence" / "board_snapshot_2026_07_12.json"
            service._snapshots["wnba-key"] = IntelligenceSnapshot(
                key="wnba-key",
                payload={"question": "top edges today", "date": "2026-07-12"},
                response=dict(response),
                computed_at="2026-07-12T20:00:00Z",
                source_fingerprint="fingerprint-wnba-1",
            )
            service._latest_key = "wnba-key"

            with patch("pipeline.intelligence_state.reports_root", return_value=reports_root):
                with patch.object(intelligence_state_module, "STATE_PATH", state_path):
                    with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                        # The daily-suffixed filename is keyed off the actual
                        # current day (_intelligence_state_daily_suffix ->
                        # central_today_iso()), not the response's own
                        # selected_date -- it's a rotation boundary, not a
                        # per-response label. Mock it to match so the dated
                        # path below is deterministic.
                        with patch.object(intelligence_state_module, "central_today_iso", return_value="2026-07-12"):
                            service._persist_locked()

            self.assertTrue(state_path.exists())
            self.assertTrue(board_snapshot_path.exists())
            self.assertTrue(daily_board_snapshot_path.exists())

            written_daily_snapshot = refresh_state_store.read_json_file(daily_board_snapshot_path)
            self.assertIsInstance(written_daily_snapshot, dict)
            self.assertEqual(written_daily_snapshot.get("selected_date"), "2026-07-12")
            self.assertEqual(int(written_daily_snapshot.get("candidate_count") or 0), 6)
            self.assertEqual(int((written_daily_snapshot.get("response") or {}).get("candidate_count") or 0), 6)
            self.assertEqual(sorted((written_daily_snapshot.get("response") or {}).get("by_sport") or {}), ["wnba"])

    def test_persist_locked_does_not_clobber_shared_state_when_local_snapshots_empty(self) -> None:
        # A freshly booted process (a deploy, or gunicorn respawning a
        # crashed/timed-out worker) starts with empty self._snapshots and
        # calls _persist_locked() as part of start()'s boot-time enqueue.
        # Confirmed in production: this wiped a perfectly good board the
        # instant any worker restarted, because the write unconditionally
        # serialized this process's own (empty) view over the shared
        # STATE_PATH another process (refresh-worker) had just populated.
        service = IntelligenceStateService()
        # This process has nothing locally -- the scenario under test.
        self.assertEqual(service._snapshots, {})
        service._latest_key = None

        existing_response = {
            "ok": True,
            "selected_date": "2026-07-24",
            "candidate_count": 161,
            "top_opportunities": [{"name": "Real Play", "sport": "mlb", "sport_slug": "mlb"}],
            "by_sport": {"mlb": [{"name": "Real Play", "sport": "mlb", "sport_slug": "mlb"}]},
            "analysis": {"recommendations": [], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }
        existing_state_payload = {
            "latest_key": "mlb-key",
            "updated_at": "2026-07-24T20:11:59Z",
            "watched_payloads": {},
            "pending_keys": {},
            "watched_board_dates": {},
            "snapshots": {
                "mlb-key": {
                    "key": "mlb-key",
                    "payload": {"question": "top edges today", "date": "2026-07-24"},
                    "response": existing_response,
                    "computed_at": "2026-07-24T20:11:59Z",
                    "source_fingerprint": "fingerprint-mlb-1",
                }
            },
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            state_path = reports_root / "intelligence" / "query_state_cache.json"
            board_snapshot_path = reports_root / "intelligence" / "board_snapshot.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(existing_state_payload), encoding="utf-8")

            with patch("pipeline.intelligence_state.reports_root", return_value=reports_root):
                with patch.object(intelligence_state_module, "STATE_PATH", state_path):
                    with patch.object(intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path):
                        service._persist_locked()

            written_state = refresh_state_store.read_json_file(state_path)
            self.assertIsInstance(written_state, dict)
            self.assertEqual(written_state.get("latest_key"), "mlb-key")
            self.assertIn("mlb-key", written_state.get("snapshots") or {})
            self.assertEqual(
                (written_state.get("snapshots") or {}).get("mlb-key", {}).get("response", {}).get("candidate_count"),
                161,
            )

            # The preserved snapshot should also still make it through to
            # the board_snapshot pointer file -- not just STATE_PATH.
            written_board_snapshot = refresh_state_store.read_json_file(board_snapshot_path)
            self.assertIsInstance(written_board_snapshot, dict)
            self.assertEqual(written_board_snapshot.get("latest_key"), "mlb-key")

    def test_available_sport_manifests_reads_shared_manifest_without_local_file(self) -> None:
        service = IntelligenceStateService()
        status = {
            "sports": [
                {
                    "slug": "mlb",
                    "name": "MLB",
                    "context_label": "2026-07-04",
                    "data_health": "ready",
                    "active_today": True,
                    "tracked_ready": True,
                    "advanced_ready": True,
                    "advanced_gate": {"ready": True},
                    "data_warnings": [],
                    "artifacts": [],
                    "advanced_inputs": [],
                }
            ]
        }
        manifest = {
            "sport": "mlb",
            "last_updated": "2026-07-04T00:00:00Z",
            "artifact_paths": ["reports/manifests/mlb.json"],
            "status": "complete",
        }

        with patch("pipeline.intelligence_state.build_intelligence_status", return_value=status):
            with patch("pipeline.intelligence_state.read_json_file", return_value=dict(manifest)):
                with patch.object(service, "_artifact_signature", return_value={"path": "reports/manifests/mlb.json", "exists": False, "size": None, "mtime_ns": None}):
                    manifests = service._available_sport_manifests("2026-07-04")

        self.assertIn("mlb", manifests)
        self.assertEqual(manifests["mlb"]["sport"], "mlb")

    def test_compute_response_recomputes_when_cached_snapshot_is_stale(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 1
        payload = {"question": "top edges today", "date": "2026-06-10", "limit": 5}
        normalized = service._normalize_payload(payload)
        snapshot_key = _payload_key(normalized)

        service._snapshots[snapshot_key] = IntelligenceSnapshot(
            key=snapshot_key,
            payload=dict(normalized),
            response={"ok": True, "top_opportunities": [], "by_sport": {}, "analysis": {}},
            computed_at="2026-06-10T00:00:00Z",
            source_fingerprint="fingerprint-1",
        )
        service._latest_key = snapshot_key

        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            manifests_root = reports_root / "manifests"
            manifests_root.mkdir(parents=True, exist_ok=True)
            (manifests_root / "mlb.json").write_text(
                '{"sport":"mlb","last_updated":"2026-06-10T10:00:00Z","artifact_paths":["reports/intelligence/example.json"],"status":"complete"}',
                encoding="utf-8",
            )

            with patch("pipeline.intelligence_state.reports_root", return_value=reports_root):
                with patch("pipeline.intelligence_state.build_intelligence_status", return_value={"selected_date": "2026-06-10", "sports": []}):
                    # `collect_all_recommendations` until 2026-08-26, which had
                    # not been on this path for some time: `intelligence_state`
                    # imports `collect_candidates_with_fallback_merge` (line 32)
                    # and has ZERO references to `collect_all_recommendations`.
                    # So the mock never fired, `call_count` was 0, and the test
                    # was RED on main -- reporting "the board does not recompute
                    # when stale", which is the exact symptom under
                    # investigation on 2026-08-25/26 and cost a detour to
                    # exonerate. The recompute was working the whole time: the
                    # two assertions ABOVE the failing one (`ok`, and
                    # `candidate_pool` present -- a key the cached snapshot does
                    # not carry) only pass on a real recompute.
                    #
                    # Patched at `pipeline.intelligence_state.<name>`, not at the
                    # defining module: the name is bound at import there, so
                    # patching the source module would miss it exactly as the
                    # old target did.
                    with patch("pipeline.intelligence_state.collect_candidates_with_fallback_merge", return_value=[{"name": "Play 1", "sport": "MLB", "sport_slug": "mlb", "market": "Hits", "score": 91.0}]) as mocked_collect:
                        with patch("pipeline.intelligence_state._balanced_recommendation_order", return_value=[{"name": "Play 1", "sport": "MLB", "market": "Hits", "score": 91.0}]) as mocked_rank:
                            with patch("pipeline.intelligence_state.run_routed_intelligence_pipeline", return_value={"headline": "Test", "recommendations": []}) as mocked_pipeline:
                                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                                    with patch.object(service, "_persist_locked", return_value=None):
                                        response = service._compute_response(payload)

        self.assertTrue(response.get("ok"))
        self.assertIn("candidate_pool", response)
        self.assertGreaterEqual(mocked_collect.call_count, 1)
        self.assertGreaterEqual(mocked_rank.call_count, 1)
        self.assertGreaterEqual(mocked_pipeline.call_count, 1)

    def test_background_refresh_recomputes_when_snapshot_fingerprint_matches(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 0
        # #93 follow-up. "limit" removed: _watched_payload_eviction_reason
        # treats any watched payload carrying one as stale_limit ("no real
        # caller sends one anymore" -- see its own docstring), which drops
        # this payload at the point-of-use check before it ever reaches
        # _compute_board_publication_response, regardless of date. That
        # eviction rule predates this session's board-redesign work; this
        # test's payload shape was simply never updated for it, and would
        # hang forever pre-#93-follow-up (nothing else queued to fall back
        # to) rather than fail loudly.
        payload = {"question": "top edges today", "date": "2026-06-10"}
        normalized = service._normalize_payload(payload)
        snapshot_key = _payload_key(normalized)

        service._pending_keys[snapshot_key] = normalized
        service._snapshots[snapshot_key] = IntelligenceSnapshot(
            key=snapshot_key,
            payload=dict(normalized),
            response={"ok": True},
            computed_at="2026-06-10T00:00:00Z",
            source_fingerprint="fingerprint-1",
        )
        service._latest_key = snapshot_key

        service._persist_locked = lambda: None

        def fake_write_latest_intelligence_state(state: dict[str, object], logger_info) -> dict[str, object]:
            service._stop.set()
            logger_info("STATE WRITTEN", extra={"written": True, "candidate_count": 0})
            return dict(state)

        # _background_loop calls _compute_board_publication_response, not
        # run_routed_intelligence_pipeline directly (that's only reachable
        # via _compute_response's synchronous/query path) -- mocking it here
        # keeps this test focused on the loop's queue/persist mechanics
        # rather than candidate-building internals, which are covered
        # separately.
        board_response = {"ok": True, "top_opportunities": [], "by_sport": {}, "analysis": None}
        with patch.object(service, "_compute_board_publication_response", return_value=board_response) as mocked_compute:
            with patch.object(service, "_sync_persisted_queue_locked"), patch.object(
                service, "_ensure_default_board_window_watched"
            ), patch.object(intelligence_state_module, "central_today_iso", return_value="2026-06-10"):
                with patch("pipeline.intelligence_state.logger.info") as mocked_logger_info:
                    with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=lambda state: fake_write_latest_intelligence_state(state, mocked_logger_info)) as mocked_write:
                        service._background_loop()

        mocked_compute.assert_called_once_with(normalized)
        mocked_write.assert_called_once()
        mocked_logger_info.assert_any_call("WORKER RUN", extra={"payload_key": snapshot_key})
        mocked_logger_info.assert_any_call("STATE WRITTEN", extra={"written": True, "candidate_count": 0})

    # #288. `test_build_candidate_pool_skips_sports_without_manifests` lived
    # here and was REMOVED rather than repaired, because it asserted nothing.
    # It patched `syndicate.features.intelligence.collect_all_recommendations`,
    # which pipeline/intelligence_state.py does not reference anywhere -- so the
    # patch was a no-op, the count it produced came from whatever real
    # git-tracked mirror data sat in data/mlb_source/.../2026-06-10/ on the
    # machine running it, and its NBA arm returned 0 for want of NBA data on
    # that date rather than for want of a manifest. Deleting the manifest gate
    # entirely did not change its result.
    #
    # DO NOT restore it by updating the expected constant -- that re-freezes a
    # test measuring the wrong thing. The gate's real contract is pinned in
    # tests/test_candidate_pool_manifest_gate.py, which goes through the real
    # _available_sport_manifests, reads nothing from data/, and is verified by
    # mutation to FAIL when the gate is removed.

    def test_build_candidate_pool_aborts_early_when_memory_critical(self) -> None:
        # Production confirmed: this background thread's memory can spike
        # 350-450MB within a single stage transition, fast enough that the
        # container hits its 2GB OOM limit before print-based diagnostics
        # even reach the log collector. The guard checks real cgroup
        # headroom before each expensive stage and bails to an empty (never
        # cached) pool the moment it's unsafe, rather than letting the OS
        # kill the whole process.
        service = IntelligenceStateService()
        with patch(
            "syndicate.features.shared.memory_observability.memory_headroom_snapshot",
            return_value={"current_mb": 1700.0, "max_mb": 2048.0, "headroom_mb": 348.0, "min_required_mb": 900.0, "sufficient": False},
        ), patch("syndicate.features.shared.artifact_publisher.pull_hot_artifacts") as mocked_pull:
            pool = service._build_candidate_pool("2026-06-10", "fingerprint-1")

        self.assertEqual(pool["candidate_count"], 0)
        self.assertEqual(pool["candidate_pools"], {})
        self.assertEqual(pool["global_pool"], [])
        # Aborted at the very first checkpoint, before any real work started.
        mocked_pull.assert_not_called()
        # Never cached -- a later, healthier cycle must not be poisoned by this one.
        cache_key = service._candidate_pool_key("2026-06-10", "fingerprint-1")
        self.assertNotIn(cache_key, service._candidate_pools)

    def test_memory_guard_floor_covers_the_overview_stage_it_guards(self) -> None:
        # A circuit breaker whose floor is smaller than the stage it protects
        # is not a circuit breaker. The floor sat at 900MB -- sized for a 2GB
        # container and a 350-450MB stage -- while the stage immediately after
        # the guard (build_intelligence_overview, force_refresh=True,
        # skip_game_hydration=False) transiently peaks ~1.9GB on the 4GiB
        # refresh-worker. Measured 2026-08-07 during a 21-kill OOM loop: the
        # guard cleared at 2223MB container / 1873MB headroom, and the very
        # next stage took the container to 4096.0MB and was SIGKILLed.
        #
        # Pinned so the floor cannot drift back below the cost it exists to
        # cover without this failing and forcing a fresh measurement.
        from pipeline import intelligence_state as intelligence_state_module

        floor_mb = intelligence_state_module._MIN_SAFE_MEMORY_HEADROOM_BYTES / (1024 * 1024)
        measured_overview_peak_mb = 1873.0
        self.assertGreaterEqual(floor_mb, measured_overview_peak_mb)

    def test_build_candidate_pool_does_not_embed_full_odds_history_payload(self) -> None:
        # Confirmed in production as the dominant memory driver once
        # odds-history grew ~100x: this used to load AND embed the entire
        # sport odds-history payload a THIRD time per sport purely to stash
        # it wholesale on the pool -- nothing downstream ever read it back.
        # The other two loads are still legitimate and distinct: one feeds
        # odds_history_by_sport into candidate generation
        # (_odds_history_payloads_by_sport, keyed off context_label), the
        # other attaches small per-candidate odds_history slices after
        # candidates exist (keyed off the manifest/selected_date shard) --
        # so 2 calls per sport is the correct post-fix count, not 1.
        #
        # NOT HERMETIC UNTIL 2026-08-13 -- this is the SECOND instance of the
        # `#288` defect, and it is the reason this test had been red on a
        # clean checkout. See the `#288` note above
        # test_build_candidate_pool_aborts_early_when_memory_critical: its
        # sibling test_build_candidate_pool_skips_sports_without_manifests was
        # REMOVED for patching
        # `syndicate.features.intelligence.collect_all_recommendations`, a
        # symbol pipeline/intelligence_state.py does not reference anywhere,
        # which makes the patch a no-op and hands the test whatever real
        # git-tracked mirror data happens to sit in
        # data/mlb_source/.../2026-06-10/. This test patched the same dead
        # symbol and survived that pass.
        #
        # The rot it produced: 2026-06-10 is now two months past, so all 32
        # candidates the real collector built from that mirror trip
        # _candidate_is_final and are dropped during scoring
        # (`candidate_scoring input_count=32 output_count=0
        # final_filtered=32`). _build_candidate_pool's manifest loop then
        # skips MLB entirely via `if not sport_candidates: continue`, and
        # pool["candidate_pools"]["mlb"] KeyErrors. Nothing was wrong with the
        # code under test -- filtering a settled game off today's board is
        # correct -- the test simply had no candidates of its own.
        #
        # Repaired by injecting candidates at the collector this module
        # ACTUALLY calls, so the assertions below depend on nothing under
        # data/ and cannot rot with the calendar again. Per the `#288` note,
        # NOT repaired by moving the fixture date forward until the mirror
        # happens to agree.
        service = IntelligenceStateService()
        # One synthetic MLB candidate, injected below at
        # pipeline.intelligence_state.collect_candidates_with_fallback_merge.
        # It only has to survive _serialize_candidate and reach the manifest
        # loop -- the contract under test is the SHAPE of the per-sport pool
        # entry, not the candidate's own content.
        synthetic_candidates = [
            {
                "name": "MLB Play",
                "sport": "MLB",
                "sport_slug": "mlb",
                "market": "Hits",
                "market_type": "hits",
                "matchup": "NYY @ BOS",
                "event_id": "test-event-1",
                "entity": "Test Player",
                "line": 1.5,
                "score": 91.0,
                "odds": -110,
                "edge": 4.2,
                "confidence": 0.6,
                "game_date": "2026-06-10",
            },
        ]

        def _slate_filter_passthrough(candidates, *, selected_date, chips_by_sport=None):
            # The slate join is the one remaining reader of data/ on this
            # path: it loads real scoreboard chips for selected_date and drops
            # anything that does not match one, so the synthetic candidate
            # above dies as `chips_present_no_match` (measured: considered=1
            # kept=0) and this test would be right back to asserting against
            # an empty pool. Stubbed to a pass-through so it cannot do that.
            # Its own behaviour is covered by tests/test_candidate_slate_filter.py
            # and tests/test_slate_date_timezone_discipline.py -- not here.
            kept = [dict(candidate) for candidate in candidates]
            return kept, {
                "selected_date": selected_date,
                "considered": len(kept),
                "kept": len(kept),
                "dropped": {},
                "per_sport": {},
                "unmatched_samples": [],
                "unfiltered_reason": "stubbed_by_test",
            }

        status = {
            "selected_date": "2026-06-10",
            "tracked_summary": {"tracked_ok": 1, "tracked_total": 1},
            "advanced_summary": {"tracked_ok": 1, "tracked_total": 1},
            "readiness_gate": {"ok": True},
            "sports": [
                {
                    "slug": "mlb",
                    "name": "MLB",
                    "context_label": "2026-06-10",
                    "data_health": "ready",
                    "active_today": True,
                    "tracked_ready": True,
                    "advanced_ready": True,
                    "advanced_gate": {"ready": True},
                    "data_warnings": [],
                    "artifacts": [],
                    "advanced_inputs": [],
                },
            ],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            manifests_root = reports_root / "manifests"
            manifests_root.mkdir(parents=True, exist_ok=True)
            (manifests_root / "mlb.json").write_text(
                '{"sport":"mlb","last_updated":"2026-06-10T10:00:00Z","artifact_paths":["reports/intelligence/mlb.json"],"status":"complete"}',
                encoding="utf-8",
            )

            with patch("pipeline.intelligence_state.reports_root", return_value=reports_root):
                # _build_candidate_pool's overview fallback calls
                # build_intelligence_overview directly.
                with patch("pipeline.intelligence_state.build_intelligence_overview", return_value=status["sports"]):
                    with patch(
                        # THE correct injection point, and the whole repair:
                        # this is the collector pipeline/intelligence_state.py
                        # actually calls (see the `_span(
                        # "candidate_collection_with_fallback", ...)` block).
                        # The old patch targeted
                        # syndicate.features.intelligence.collect_all_recommendations,
                        # which this module never references -- so it injected
                        # nothing and the real collector ran against data/.
                        "pipeline.intelligence_state.collect_candidates_with_fallback_merge",
                        return_value=[dict(candidate) for candidate in synthetic_candidates],
                    ):
                        with patch(
                            "syndicate.features.shared.candidate_slate_filter.stamp_and_filter_candidates_to_slate",
                            side_effect=_slate_filter_passthrough,
                        ):
                            with patch(
                                "pipeline.intelligence_state.load_odds_history_payload_for_sport",
                                return_value={"markets": {}},
                            ) as mocked_loader:
                                pool = service._build_candidate_pool("2026-06-10", "fingerprint-1")

        # Liveness first. mocked_loader.call_count == 2 passes just as happily
        # against a completely empty pool (the manifest loop loads the shard
        # before it looks at candidates), which is exactly how the pre-repair
        # version of this test read green on its headline assertion while the
        # pool it meant to inspect did not exist. Assert the pool is populated
        # before asserting anything about its shape, so a future regression to
        # zero candidates fails here instead of silently making the two
        # contract assertions below vacuous.
        self.assertEqual(pool["candidate_count"], 1)
        self.assertIn("mlb", pool["candidate_pools"])

        self.assertEqual(mocked_loader.call_count, 2)
        mlb_pool = pool["candidate_pools"]["mlb"]
        self.assertEqual(mlb_pool["candidate_count"], 1)
        # The actual contract: pointer, not payload.
        self.assertNotIn("odds_history", mlb_pool)
        self.assertIn("odds_history_shard_key", mlb_pool)

    def test_every_configured_sport_ships_a_committed_baseline_manifest(self) -> None:
        # Real bug found in production: reports/manifests/soccer.json was
        # never committed (unlike the other 6 sport manifests), so on a
        # fresh checkout/redeploy it simply didn't exist until the first
        # fully-successful soccer refresh recreated it. Meanwhile
        # _available_sport_manifests (see
        # test_build_candidate_pool_skips_sports_without_manifests above)
        # silently drops any sport whose manifest file doesn't exist --
        # so soccer produced real candidates internally but they never
        # survived into the published board, with no error anywhere.
        # A committed baseline (however stale) means this gate always has
        # something to read, even before the first refresh completes.
        repo_root = Path(__file__).resolve().parents[1]
        app = create_app()
        configured_sports = app.config.get("SYNDICATE_SPORTS", [])
        slugs = sorted({str(sport.get("slug") or "").strip().lower() for sport in configured_sports if isinstance(sport, dict) and sport.get("slug")})
        self.assertIn("soccer", slugs)
        for slug in slugs:
            manifest_path = repo_root / "reports" / "manifests" / f"{slug}.json"
            with self.subTest(slug=slug):
                self.assertTrue(manifest_path.exists(), f"missing committed baseline manifest: {manifest_path}")
                payload = json.loads(manifest_path.read_text(encoding="utf-8"))
                self.assertEqual(payload.get("sport"), slug)

    def test_collect_candidates_with_fallback_merge_falls_back_on_empty_pool(self) -> None:
        # Fallback result has >= 20 rows so it isn't itself "thin" and
        # doesn't trigger the separate thin-pool merge check below --
        # keeps this test focused on the empty-pool fallback specifically.
        richer_pool = [{"name": f"Richer Play {i}", "sport": "mlb"} for i in range(20)]
        with patch("syndicate.features.intelligence.collect_candidates", return_value=[]), patch(
            "syndicate.features.intelligence.collect_all_recommendations",
            return_value=richer_pool,
        ) as mocked_richer:
            result = collect_candidates_with_fallback_merge(
                overview=[], preferences={}, odds_history_by_sport={}, selected_date="2026-06-10"
            )

        # NO force_refresh. `#387` removed it from this call site on purpose:
        # collect_all_recommendations only forwards force_refresh to
        # build_intelligence_overview inside `if overview is None`, and this
        # site passes an overview, so the kwarg never reached its branch.
        # Asserting it kept the removed literal alive in the one place a
        # reader would check, and made this test red on `origin/main` while
        # the branch under test was behaving correctly. Assert the exact
        # kwarg set, not a subset -- dropping or renaming any of the three
        # must still fail here.
        mocked_richer.assert_called_once_with(selected_date="2026-06-10", log_pipeline=False, overview=[])
        self.assertEqual(result, richer_pool)

    def test_collect_candidates_with_fallback_merge_unions_thin_pool_with_richer_pool(self) -> None:
        # A non-empty but thin primary pool (< 20) must not permanently skip
        # the richer fallback -- confirmed live 2026-07-21 that a thin
        # result can hide much richer coverage the fallback pipeline finds.
        primary = [{"name": "Primary MLB", "sport": "mlb", "candidate_type": "prop"}]
        richer = [
            {"name": "Primary MLB", "sport": "mlb", "candidate_type": "prop"},
            {"name": "Richer WNBA", "sport": "wnba", "candidate_type": "prop"},
        ]
        with patch("syndicate.features.intelligence.collect_candidates", return_value=primary), patch(
            "syndicate.features.intelligence.collect_all_recommendations", return_value=richer
        ):
            result = collect_candidates_with_fallback_merge(
                overview=[],
                preferences={},
                odds_history_by_sport={},
                selected_date="2026-06-10",
                apply_edge_filter=False,
            )

        names = {candidate["name"] for candidate in result}
        self.assertEqual(names, {"Primary MLB", "Richer WNBA"})
        # Union by identity, not concatenation -- the candidate present in
        # both pools must survive exactly once.
        self.assertEqual(len(result), 2)

    def test_collect_candidates_with_fallback_merge_skips_edge_filter_when_disabled(self) -> None:
        # run_intelligence_query already runs its own _score_candidates()/
        # filter_candidates() downstream -- apply_edge_filter=False must not
        # double-gate by also running them here.
        primary = [{"name": f"Play {i}", "sport": "mlb"} for i in range(25)]
        with patch("syndicate.features.intelligence.collect_candidates", return_value=primary), patch(
            "syndicate.features.intelligence._score_candidates"
        ) as mocked_score, patch("syndicate.features.intelligence.filter_candidates") as mocked_filter:
            result = collect_candidates_with_fallback_merge(
                overview=[], preferences={}, odds_history_by_sport={}, selected_date="2026-06-10", apply_edge_filter=False
            )

        mocked_score.assert_not_called()
        mocked_filter.assert_not_called()
        self.assertEqual(len(result), 25)

    def test_candidate_identity_key_matches_service_delegate(self) -> None:
        candidate = {"sport_slug": "mlb", "candidate_type": "prop", "market_key": "hits", "selection": "over"}
        self.assertEqual(IntelligenceStateService()._candidate_id(candidate), candidate_identity_key(candidate))

    def test_merge_candidate_pools_sorts_by_score_descending(self) -> None:
        merged = IntelligenceStateService._merge_candidate_pools(
            {
                "nba": [
                    {"name": "NBA Play", "sport_slug": "nba", "score": 89.0},
                ],
                "mlb": [
                    {"name": "MLB Play", "sport_slug": "mlb", "score": 91.0},
                ],
            }
        )

        self.assertEqual([item["name"] for item in merged], ["MLB Play", "NBA Play"])

    def test_intelligence_board_state_round_trip_by_date(self) -> None:
        state = {
            "selected_date": "2026-06-10",
            "source_fingerprint": "fingerprint-1",
            "candidate_count": 1,
            "covered_sports": ["mlb"],
            "by_sport": {"mlb": [{"name": "Play 1"}]},
            "ranked_all": [{"name": "Play 1"}],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(intelligence_state_module, "reports_root", return_value=Path(tmp_dir)):
                written = write_intelligence_board_state(dict(state))
                self.assertEqual(written, state)

                by_date = read_intelligence_board_state("2026-06-10")
                self.assertEqual(by_date, state)

                latest = read_latest_intelligence_board_state()
                self.assertEqual(latest, state)

    def test_read_latest_intelligence_board_state_falls_back_to_today_without_pointer(self) -> None:
        state = {"selected_date": "2026-07-04", "candidate_count": 0, "covered_sports": [], "by_sport": {}, "ranked_all": []}

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(intelligence_state_module, "reports_root", return_value=Path(tmp_dir)):
                # Write the dated file directly, skipping write_intelligence_board_state
                # so the pointer file never gets created -- simulates a
                # pointer that's missing/lost while the dated artifact itself
                # still exists.
                daily_path = intelligence_state_module._intelligence_board_state_path("2026-07-04")
                daily_path.parent.mkdir(parents=True, exist_ok=True)
                refresh_state_store.write_json_file(daily_path, state)

                with patch.object(intelligence_state_module, "central_today_iso", return_value="2026-07-04"):
                    latest = read_latest_intelligence_board_state()

        self.assertEqual(latest, state)

    def test_slice_intelligence_board_state_for_request_scopes_by_sport_and_limit(self) -> None:
        state = {
            "selected_date": "2026-06-10",
            "by_sport": {
                "mlb": [{"name": "MLB Play 1"}, {"name": "MLB Play 2"}],
                "wnba": [{"name": "WNBA Play 1"}],
            },
            "ranked_all": [{"name": "MLB Play 1"}, {"name": "WNBA Play 1"}, {"name": "MLB Play 2"}],
        }

        sliced_all = slice_intelligence_board_state_for_request(state, sport="all", limit=None)
        self.assertEqual([item["name"] for item in sliced_all["top_opportunities"]], ["MLB Play 1", "WNBA Play 1", "MLB Play 2"])

        sliced_mlb_limited = slice_intelligence_board_state_for_request(state, sport="mlb", limit=1)
        self.assertEqual([item["name"] for item in sliced_mlb_limited["top_opportunities"]], ["MLB Play 1"])
        # The canonical state itself (by_sport/ranked_all) must survive
        # unsliced in the returned dict -- only top_opportunities/
        # recommendations are the request-scoped view.
        self.assertEqual(sliced_mlb_limited["by_sport"], state["by_sport"])

        sliced_missing_sport = slice_intelligence_board_state_for_request(state, sport="nhl", limit=None)
        self.assertEqual(sliced_missing_sport["top_opportunities"], [])

    def test_build_intelligence_board_state_widens_by_sport_to_zero_candidate_sports(self) -> None:
        service = IntelligenceStateService()
        base_response = {
            "selected_date": "2026-06-10",
            "candidate_count": 1,
            "by_sport": {"mlb": [{"name": "MLB Play"}]},
            "top_opportunities": [{"name": "MLB Play"}],
            "board_contract": {"schema": "intelligence_board_v1"},
            "live_pipeline": {},
            "state_meta": {"freshness_status": "fresh"},
        }

        with patch.object(service, "_compute_board_publication_response", return_value=base_response):
            with patch.object(service, "_available_sport_manifests", return_value={"mlb": {}, "wnba": {}}):
                with patch.object(service, "_source_state_fingerprint", return_value="fingerprint-1"):
                    state = service._build_intelligence_board_state("2026-06-10")

        self.assertEqual(state["covered_sports"], ["mlb", "wnba"])
        self.assertEqual(state["by_sport"]["mlb"], [{"name": "MLB Play"}])
        # wnba produced zero candidates but must still be present as an
        # explicit empty list -- the whole point of covered_sports/by_sport
        # widening is to stop callers from having to guess whether an absent
        # key means "zero candidates" or "this sport wasn't considered at all".
        self.assertEqual(state["by_sport"]["wnba"], [])
        self.assertEqual(state["ranked_all"], [{"name": "MLB Play"}])
        self.assertEqual(state["candidate_count"], 1)

    def test_queue_board_state_refresh_collapses_repeated_calls_for_same_date(self) -> None:
        service = IntelligenceStateService()

        first_key = service.queue_board_state_refresh("2026-06-10")
        second_key = service.queue_board_state_refresh("2026-06-10")

        self.assertEqual(first_key, "2026-06-10")
        self.assertEqual(second_key, "2026-06-10")
        self.assertEqual(list(service._watched_board_dates), ["2026-06-10"])

    def test_queue_board_state_refresh_defaults_to_today_when_date_missing(self) -> None:
        service = IntelligenceStateService()

        with patch.object(intelligence_state_module, "central_today_iso", return_value="2026-07-04"):
            queued = service.queue_board_state_refresh(None)

        self.assertEqual(queued, "2026-07-04")
        self.assertEqual(list(service._watched_board_dates), ["2026-07-04"])

    def test_drain_one_watched_board_date_writes_state_and_empties_queue(self) -> None:
        service = IntelligenceStateService()
        service.queue_board_state_refresh("2026-06-10")
        built_state = {"selected_date": "2026-06-10", "candidate_count": 2, "covered_sports": ["mlb"], "by_sport": {"mlb": []}, "ranked_all": []}

        with patch.object(service, "_build_intelligence_board_state", return_value=built_state) as mocked_build:
            with patch("pipeline.intelligence_state.write_intelligence_board_state") as mocked_write:
                service._drain_one_watched_board_date()

        mocked_build.assert_called_once_with("2026-06-10")
        mocked_write.assert_called_once_with(built_state)
        self.assertEqual(list(service._watched_board_dates), [])

    def test_drain_one_watched_board_date_is_noop_when_queue_empty(self) -> None:
        service = IntelligenceStateService()

        with patch.object(service, "_build_intelligence_board_state") as mocked_build:
            service._drain_one_watched_board_date()

        mocked_build.assert_not_called()

    def test_drain_one_watched_board_date_swallows_build_failures(self) -> None:
        service = IntelligenceStateService()
        service.queue_board_state_refresh("2026-06-10")

        with patch.object(service, "_build_intelligence_board_state", side_effect=RuntimeError("boom")):
            # Must not raise -- the background loop calls this every
            # iteration and a bad cycle should just be retried later, not
            # crash the whole worker thread.
            service._drain_one_watched_board_date()

        self.assertEqual(list(service._watched_board_dates), [])

    def test_intelligence_ledger_recording_enabled_defaults_to_false(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED", None)
            self.assertFalse(intelligence_state_module.intelligence_ledger_recording_enabled())

    def test_intelligence_ledger_recording_enabled_reads_env_flag(self) -> None:
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "true"}, clear=False):
            self.assertTrue(intelligence_state_module.intelligence_ledger_recording_enabled())

    def test_maybe_record_board_state_returns_none_when_disabled(self) -> None:
        state = {"selected_date": "2026-06-10", "source_fingerprint": "abc", "ranked_all": [{"market": "total"}]}
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "false"}, clear=False):
            with patch("syndicate.features.shared.intelligence_evaluation.build_intelligence_evaluation_bundle") as mocked_bundle:
                result = intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(state)

        self.assertIsNone(result)
        mocked_bundle.assert_not_called()

    def test_maybe_record_board_state_records_on_new_fingerprint_and_persists_fingerprint(self) -> None:
        state = {"selected_date": "2026-06-10", "source_fingerprint": "fp-1", "ranked_all": [{"market": "total", "selection": "Over"}]}
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "true", "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports")},
            clear=False,
        ):
            with patch("syndicate.features.shared.intelligence_evaluation.build_intelligence_evaluation_bundle", return_value={"ok": True}) as mocked_bundle:
                result = intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(state)

        self.assertEqual(result, {"ok": True})
        mocked_bundle.assert_called_once()
        _, kwargs = mocked_bundle.call_args
        self.assertEqual(kwargs["response"]["recommendations"], [{"market": "total", "selection": "Over"}])
        self.assertTrue(kwargs["persist"])

        # A second call with the SAME fingerprint must not re-record --
        # that's the whole point of the gate (odds/edges drift constantly
        # between rebuilds even when nothing structural changed).
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "true", "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports")},
            clear=False,
        ):
            with patch("syndicate.features.shared.intelligence_evaluation.build_intelligence_evaluation_bundle", return_value={"ok": True}) as mocked_bundle:
                intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(state)
                second_result = intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(state)

            self.assertIsNone(second_result)
            self.assertEqual(mocked_bundle.call_count, 1)

    def test_maybe_record_board_state_records_again_when_fingerprint_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "true", "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports")},
            clear=False,
        ):
            with patch("syndicate.features.shared.intelligence_evaluation.build_intelligence_evaluation_bundle", return_value={"ok": True}) as mocked_bundle:
                intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(
                    {"selected_date": "2026-06-10", "source_fingerprint": "fp-1", "ranked_all": []}
                )
                intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(
                    {"selected_date": "2026-06-10", "source_fingerprint": "fp-2", "ranked_all": []}
                )

            self.assertEqual(mocked_bundle.call_count, 2)

    def test_maybe_record_board_state_swallows_persist_failures_and_does_not_advance_fingerprint(self) -> None:
        state = {"selected_date": "2026-06-10", "source_fingerprint": "fp-1", "ranked_all": []}
        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ,
            {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "true", "SYNDICATE_REPORTS_ROOT": str(Path(tmp_dir) / "reports")},
            clear=False,
        ):
            with patch(
                "syndicate.features.shared.intelligence_evaluation.build_intelligence_evaluation_bundle",
                side_effect=RuntimeError("boom"),
            ) as mocked_bundle:
                # Must not raise -- called from the background drain loop,
                # where a bad cycle should be retried later, not crash the
                # worker thread.
                result = intelligence_state_module.maybe_record_board_state_to_evaluation_ledger(state)

            self.assertIsNone(result)
            self.assertIsNone(intelligence_state_module._canonical_board_state_last_recorded_fingerprint("2026-06-10"))
            mocked_bundle.assert_called_once()

    def test_maybe_record_board_state_returns_none_without_date_or_fingerprint(self) -> None:
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_LEDGER_RECORDING_ENABLED": "true"}, clear=False):
            with patch("syndicate.features.shared.intelligence_evaluation.build_intelligence_evaluation_bundle") as mocked_bundle:
                self.assertIsNone(intelligence_state_module.maybe_record_board_state_to_evaluation_ledger({"selected_date": "2026-06-10"}))
                self.assertIsNone(intelligence_state_module.maybe_record_board_state_to_evaluation_ledger({"source_fingerprint": "fp-1"}))

        mocked_bundle.assert_not_called()

    def test_drain_one_watched_board_date_calls_maybe_record_board_state(self) -> None:
        service = IntelligenceStateService()
        service.queue_board_state_refresh("2026-06-10")
        built_state = {"selected_date": "2026-06-10", "candidate_count": 0, "covered_sports": [], "by_sport": {}, "ranked_all": [], "source_fingerprint": "fp-1"}

        with patch.object(service, "_build_intelligence_board_state", return_value=built_state):
            with patch("pipeline.intelligence_state.write_intelligence_board_state"):
                with patch.object(intelligence_state_module, "maybe_record_board_state_to_evaluation_ledger") as mocked_record:
                    service._drain_one_watched_board_date()

        mocked_record.assert_called_once_with(built_state)

    def test_background_loop_drains_board_dates_when_canonical_flag_enabled(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 0

        def stop_after_one_iteration(*args: object, **kwargs: object) -> None:
            service._stop.set()

        with patch.object(intelligence_state_module, "canonical_board_state_enabled", return_value=True):
            with patch.object(service, "_drain_one_watched_board_date_async") as mocked_drain:
                with patch.object(service, "_sync_persisted_queue_locked", side_effect=stop_after_one_iteration):
                    service._background_loop()

        mocked_drain.assert_called_once()

    def test_background_loop_drains_board_dates_when_only_shadow_compare_enabled(self) -> None:
        # Confirmed live 2026-07-22: with only shadow-compare on (not the
        # full serving flag), dates were queued (the queue side already
        # checked either flag) but never drained here, since this gate used
        # to check only the serving flag -- shadow-compare could never see
        # anything but "canonical_miss" as a result.
        service = IntelligenceStateService()
        service._interval_seconds = 0

        def stop_after_one_iteration(*args: object, **kwargs: object) -> None:
            service._stop.set()

        with patch.object(intelligence_state_module, "canonical_board_state_enabled", return_value=False):
            with patch.object(intelligence_state_module, "canonical_board_state_shadow_compare_enabled", return_value=True):
                with patch.object(service, "_drain_one_watched_board_date_async") as mocked_drain:
                    with patch.object(service, "_sync_persisted_queue_locked", side_effect=stop_after_one_iteration):
                        service._background_loop()

        mocked_drain.assert_called_once()

    def test_background_loop_skips_board_date_drain_when_flag_disabled(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 0

        def stop_after_one_iteration(*args: object, **kwargs: object) -> None:
            service._stop.set()

        with patch.object(intelligence_state_module, "canonical_board_state_enabled", return_value=False):
            with patch.object(intelligence_state_module, "canonical_board_state_shadow_compare_enabled", return_value=False):
                with patch.object(service, "_drain_one_watched_board_date_async") as mocked_drain:
                    with patch.object(service, "_sync_persisted_queue_locked", side_effect=stop_after_one_iteration):
                        service._background_loop()

        mocked_drain.assert_not_called()

    def test_load_canonical_board_response_returns_none_when_flag_disabled(self) -> None:
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=False):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state") as mocked_read:
                response, source = intelligence_module._load_canonical_board_response({"date": "2026-06-10"})

        self.assertIsNone(response)
        self.assertEqual(source, "canonical_disabled")
        mocked_read.assert_not_called()

    def test_load_canonical_board_response_misses_when_state_absent(self) -> None:
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=None):
                response, source = intelligence_module._load_canonical_board_response({"date": "2026-06-10"})

        self.assertIsNone(response)
        self.assertEqual(source, "canonical_miss")

    def test_load_canonical_board_response_misses_when_sport_not_covered(self) -> None:
        state = {
            "selected_date": "2026-06-10",
            "candidate_count": 3,
            "covered_sports": ["mlb"],
            "by_sport": {"mlb": [{"name": "MLB Play"}]},
            "ranked_all": [{"name": "MLB Play"}],
        }
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=state):
                response, source = intelligence_module._load_canonical_board_response({"date": "2026-06-10", "sport": "wnba"})

        self.assertIsNone(response)
        self.assertEqual(source, "canonical_miss")

    def test_load_canonical_board_response_returns_sliced_response_for_covered_sport(self) -> None:
        state = {
            "selected_date": "2026-06-10",
            "candidate_count": 2,
            "covered_sports": ["mlb", "wnba"],
            "by_sport": {
                "mlb": [{"name": "MLB Play"}],
                "wnba": [{"name": "WNBA Play"}],
            },
            "ranked_all": [{"name": "MLB Play"}, {"name": "WNBA Play"}],
            "board_contract": {"schema": "intelligence_board_v1"},
        }
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=state):
                response, source = intelligence_module._load_canonical_board_response({"date": "2026-06-10", "sport": "wnba"})

        self.assertEqual(source, "canonical_board_state")
        self.assertIsNotNone(response)
        self.assertEqual(response.get("selected_date"), "2026-06-10")
        self.assertEqual([item["name"] for item in response.get("top_opportunities", [])], ["WNBA Play"])

    def test_load_canonical_board_response_uses_latest_state_when_no_date_requested(self) -> None:
        state = {
            "selected_date": "2026-06-10",
            "candidate_count": 1,
            "covered_sports": ["mlb"],
            "by_sport": {"mlb": [{"name": "MLB Play"}]},
            "ranked_all": [{"name": "MLB Play"}],
        }
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state") as mocked_read_dated:
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_state", return_value=state) as mocked_read_latest:
                    response, source = intelligence_module._load_canonical_board_response({"question": "top edges today"})

        mocked_read_dated.assert_not_called()
        mocked_read_latest.assert_called_once()
        self.assertEqual(source, "canonical_board_state")
        self.assertEqual(response.get("selected_date"), "2026-06-10")

    def test_cached_intelligence_response_prefers_fresh_canonical_state_over_legacy_cascade(self) -> None:
        payload = {"question": "top edges today", "date": "2026-06-10", "sport": "mlb"}
        canonical_state = {
            "selected_date": "2026-06-10",
            "candidate_count": 1,
            "covered_sports": ["mlb"],
            "by_sport": {"mlb": [{"name": "Canonical MLB Play"}]},
            "ranked_all": [{"name": "Canonical MLB Play"}],
        }

        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=canonical_state):
                with patch("syndicate.blueprints.intelligence._response_needs_refresh", return_value=False):
                    with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response") as mocked_legacy_state:
                        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response") as mocked_legacy_snapshot:
                            cached_response, source = intelligence_module._cached_intelligence_response_with_source(payload)

        self.assertEqual(source, "canonical_board_state")
        self.assertEqual(cached_response.get("top_opportunities", [])[0]["name"], "Canonical MLB Play")
        # A fresh canonical hit must short-circuit before ever touching the
        # legacy cascade's own reads.
        mocked_legacy_state.assert_not_called()
        mocked_legacy_snapshot.assert_not_called()

    def test_cached_intelligence_response_falls_back_to_legacy_cascade_when_canonical_is_stale(self) -> None:
        payload = {"question": "top edges today", "date": "2026-06-10", "sport": "mlb"}
        canonical_state = {
            "selected_date": "2026-06-10",
            "candidate_count": 1,
            "covered_sports": ["mlb"],
            "by_sport": {"mlb": [{"name": "Stale Canonical MLB Play"}]},
            "ranked_all": [{"name": "Stale Canonical MLB Play"}],
        }
        legacy_worker_response = {
            "ok": True,
            "selected_date": "2026-06-10",
            "last_updated": "2026-06-10T18:40:54Z",
            "top_opportunities": [{"name": "Legacy Fresh Play"}],
            "analysis": {"recommendations": [{"name": "Legacy Fresh Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        def needs_refresh_side_effect(request_payload: dict[str, object], response_payload: dict[str, object] | None) -> bool:
            # Only the canonical response (identified by its distinct play
            # name) is treated as stale -- the legacy worker response below
            # should be accepted as fresh once the fallback reaches it.
            top_opportunities = (response_payload or {}).get("top_opportunities") or []
            names = {item.get("name") for item in top_opportunities if isinstance(item, dict)}
            return "Stale Canonical MLB Play" in names

        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=canonical_state):
                with patch("syndicate.blueprints.intelligence._response_needs_refresh", side_effect=needs_refresh_side_effect):
                    with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=dict(legacy_worker_response)):
                        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                            cached_response, source = intelligence_module._cached_intelligence_response_with_source(payload)

        self.assertEqual(source, "worker")
        self.assertEqual(cached_response.get("top_opportunities", [])[0]["name"], "Legacy Fresh Play")

    def test_safe_queue_intelligence_state_refresh_also_queues_board_state_when_canonical_enabled(self) -> None:
        # Without this, _background_loop's canonical-state drain never has
        # anything queued to write -- _watched_board_dates would stay empty
        # forever regardless of the serving/shadow-compare flags, since
        # nothing else in the codebase calls queue_board_state_refresh.
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh"):
                with patch("syndicate.blueprints.intelligence.queue_board_state_refresh") as mocked_queue_board_state:
                    intelligence_module._safe_queue_intelligence_state_refresh({"date": "2026-06-10", "question": "top edges today"})

        mocked_queue_board_state.assert_called_once_with("2026-06-10")

    def test_safe_queue_intelligence_state_refresh_skips_board_state_when_both_flags_disabled(self) -> None:
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=False):
            with patch("syndicate.blueprints.intelligence.canonical_board_state_shadow_compare_enabled", return_value=False):
                with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh"):
                    with patch("syndicate.blueprints.intelligence.queue_board_state_refresh") as mocked_queue_board_state:
                        intelligence_module._safe_queue_intelligence_state_refresh({"date": "2026-06-10"})

        mocked_queue_board_state.assert_not_called()

    def test_safe_queue_intelligence_state_refresh_swallows_board_state_queue_failure(self) -> None:
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=True):
            with patch("syndicate.blueprints.intelligence.queue_intelligence_state_refresh"):
                with patch("syndicate.blueprints.intelligence.queue_board_state_refresh", side_effect=RuntimeError("boom")):
                    # Must not raise -- this is a best-effort side channel,
                    # same discipline as the existing legacy queue call above it.
                    intelligence_module._safe_queue_intelligence_state_refresh({"date": "2026-06-10"})

    def test_load_canonical_board_response_computes_when_only_shadow_compare_enabled(self) -> None:
        # The serving flag is off, but shadow-compare alone must still be
        # enough to trigger the canonical read -- otherwise there would be
        # nothing to compare against during the validation window.
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=False):
            with patch("syndicate.blueprints.intelligence.canonical_board_state_shadow_compare_enabled", return_value=True):
                with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=None) as mocked_read:
                    intelligence_module._load_canonical_board_response({"date": "2026-06-10"})

        mocked_read.assert_called_once()

    def test_load_canonical_board_response_stays_disabled_when_both_flags_off(self) -> None:
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=False):
            with patch("syndicate.blueprints.intelligence.canonical_board_state_shadow_compare_enabled", return_value=False):
                with patch("syndicate.blueprints.intelligence.read_intelligence_board_state") as mocked_read:
                    response, source = intelligence_module._load_canonical_board_response({"date": "2026-06-10"})

        self.assertIsNone(response)
        self.assertEqual(source, "canonical_disabled")
        mocked_read.assert_not_called()

    def test_cached_intelligence_response_logs_shadow_diff_without_changing_what_is_served(self) -> None:
        payload = {"question": "top edges today", "date": "2026-06-10", "sport": "mlb"}
        canonical_state = {
            "selected_date": "2026-06-10",
            "candidate_count": 1,
            "covered_sports": ["mlb"],
            "by_sport": {"mlb": [{"name": "Canonical Only Play"}]},
            "ranked_all": [{"name": "Canonical Only Play"}],
        }
        legacy_worker_response = {
            "ok": True,
            "selected_date": "2026-06-10",
            "last_updated": "2026-06-10T18:40:54Z",
            "top_opportunities": [{"name": "Legacy Only Play"}],
            "analysis": {"recommendations": [{"name": "Legacy Only Play"}], "picks": [], "top_live_opportunities": [], "portfolio": {}, "parlays": []},
        }

        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=False):
            with patch("syndicate.blueprints.intelligence.canonical_board_state_shadow_compare_enabled", return_value=True):
                with patch("syndicate.blueprints.intelligence.read_intelligence_board_state", return_value=canonical_state):
                    with patch("syndicate.blueprints.intelligence._response_needs_refresh", return_value=False):
                        with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=dict(legacy_worker_response)):
                            with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                                with patch("syndicate.blueprints.intelligence._LOGGER.info") as mocked_log_info:
                                    cached_response, source = intelligence_module._cached_intelligence_response_with_source(payload)

        # The serving flag is off, so the legacy cascade's result must still
        # be what's actually returned -- shadow-compare only observes.
        self.assertEqual(source, "worker")
        self.assertEqual(cached_response.get("top_opportunities", [])[0]["name"], "Legacy Only Play")

        shadow_diff_calls = [call for call in mocked_log_info.call_args_list if call.args and call.args[0] == "CANONICAL_BOARD_STATE_SHADOW_DIFF"]
        self.assertEqual(len(shadow_diff_calls), 1)
        diff_extra = shadow_diff_calls[0].kwargs["extra"]
        self.assertEqual(diff_extra["canonical_source"], "canonical_board_state")
        self.assertEqual(diff_extra["served_source"], "worker")
        self.assertFalse(diff_extra["served_is_canonical"])
        self.assertEqual(diff_extra["names_only_in_canonical"], ["Canonical Only Play"])
        self.assertEqual(diff_extra["names_only_in_served"], ["Legacy Only Play"])

    def test_cached_intelligence_response_skips_shadow_diff_when_both_flags_disabled(self) -> None:
        payload = {"question": "top edges today", "date": "2026-06-10"}
        with patch("syndicate.blueprints.intelligence.canonical_board_state_enabled", return_value=False):
            with patch("syndicate.blueprints.intelligence.canonical_board_state_shadow_compare_enabled", return_value=False):
                with patch("syndicate.blueprints.intelligence.read_latest_intelligence_state_response", return_value=None):
                    with patch("syndicate.blueprints.intelligence.read_latest_intelligence_board_snapshot_response", return_value=None):
                        with patch("syndicate.blueprints.intelligence._LOGGER.info") as mocked_log_info:
                            intelligence_module._cached_intelligence_response_with_source(payload)

        shadow_diff_calls = [call for call in mocked_log_info.call_args_list if call.args and call.args[0] == "CANONICAL_BOARD_STATE_SHADOW_DIFF"]
        self.assertEqual(shadow_diff_calls, [])

    def test_log_canonical_board_state_shadow_diff_swallows_exceptions(self) -> None:
        # A malformed response (not a Mapping-like get()) must never let a
        # logging bug escape into the real request path.
        with patch("syndicate.blueprints.intelligence._LOGGER.info", side_effect=RuntimeError("boom")):
            with patch("syndicate.blueprints.intelligence._LOGGER.exception") as mocked_log_exception:
                intelligence_module._log_canonical_board_state_shadow_diff(
                    {"date": "2026-06-10"},
                    canonical_response={"top_opportunities": [{"name": "A"}]},
                    canonical_source="canonical_board_state",
                    served_response={"top_opportunities": [{"name": "B"}]},
                    served_source="worker",
                )

        mocked_log_exception.assert_called_once()


class WatchedPayloadEvictionTests(unittest.TestCase):
    """Layer 2 went fully empty on 2026-07-25 because _watched_payloads
    survives restarts and _background_loop re-queues any stale-snapshot
    entry forever. A payload still dated 2026-07-24 recomputed against
    rolled-over artifacts, produced zero candidates, and clobbered
    _latest_key with that empty response -- every sport reported
    context_label 2026-07-24 and generated=0 in ~0.004ms while MLB had 15
    games and a fresh sim that day.
    """

    def _reason(self, payload, today="2026-07-25"):
        return intelligence_state_module._watched_payload_eviction_reason(payload, today)

    def test_evicts_payload_dated_before_today(self) -> None:
        self.assertEqual(
            self._reason({"question": "top edges today", "date": "2026-07-24"}),
            "stale_date:2026-07-24",
        )

    def test_evicts_via_selected_date_alias(self) -> None:
        self.assertEqual(
            self._reason({"question": "top edges today", "selected_date": "2026-07-01"}),
            "stale_date:2026-07-01",
        )

    def test_keeps_todays_payload(self) -> None:
        self.assertIsNone(self._reason({"question": "top edges today", "date": "2026-07-25"}))

    def test_evicts_future_dated_payload_while_look_ahead_is_disabled(self) -> None:
        # This test previously asserted future dates are always KEPT, on the
        # reasoning that one is "a real look-ahead request". That reasoning was
        # wrong whenever look-ahead is disabled, which it is in production, and
        # it is why the board built tomorrow's empty slate all evening (#65).
        # The test encoded the bug, so it is corrected rather than deleted.
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SYNDICATE_LOOK_AHEAD_ENABLED", None)
            self.assertEqual(
                self._reason({"question": "top edges today", "date": "2026-07-26"}),
                "future_date:2026-07-26",
            )

    def test_keeps_future_dated_payload_when_look_ahead_is_enabled(self) -> None:
        with patch.dict(os.environ, {"SYNDICATE_LOOK_AHEAD_ENABLED": "true"}, clear=False):
            self.assertIsNone(self._reason({"question": "top edges today", "date": "2026-07-26"}))

    def test_keeps_undated_payload(self) -> None:
        # The undated payload is the legitimate "today" default that
        # get_latest_intelligence_cached_response constructs.
        self.assertIsNone(self._reason({"question": "top edges today"}))

    def test_keeps_payload_with_unparseable_date(self) -> None:
        # Never evict on a value we cannot order against today -- dropping a
        # payload is destructive, so ambiguity must fail safe toward keeping.
        self.assertIsNone(self._reason({"question": "q", "date": "garbage"}))

    def test_keeps_payload_with_datetime_shaped_date(self) -> None:
        # date.fromisoformat accepts fuller ISO forms on 3.11, but the value
        # would no longer be lexicographically comparable to a bare
        # YYYY-MM-DD, so the length guard must reject it.
        self.assertIsNone(self._reason({"question": "q", "date": "2026-07-24T00:00:00"}))

    def test_still_evicts_stale_limit_payload(self) -> None:
        # Pre-existing behavior this refactor must not regress.
        self.assertEqual(self._reason({"question": "q", "limit": 10}), "stale_limit")

    def test_limit_eviction_wins_over_date_for_a_payload_with_both(self) -> None:
        self.assertEqual(self._reason({"question": "q", "limit": 10, "date": "2026-07-24"}), "stale_limit")

    def test_handles_none_payload(self) -> None:
        self.assertIsNone(self._reason(None))

    def test_is_iso_date_only_guards(self) -> None:
        checker = intelligence_state_module._is_iso_date_only
        self.assertTrue(checker("2026-07-25"))
        self.assertFalse(checker("2026-7-25"))
        self.assertFalse(checker("2026-07-25T00:00:00"))
        self.assertFalse(checker("2026-13-45"))
        self.assertFalse(checker(""))
        self.assertFalse(checker(None))


class DeferToMlbSimTests(unittest.TestCase):
    """#55: the MLB sim (~1.1GB) and this pipeline both live on
    refresh-worker and together exceed the 2GB container. On 2026-07-25 that
    was an OOM crash loop -- the sim fires ~5s after every boot inside the
    tip-off window while the board build is already running, and the instance
    died about once a minute until the sim trigger was disabled entirely.

    The bound must be pipeline-yields-to-sim, not the reverse: the sim runs
    ~15 minutes while this loop wakes every ~60s, so avoiding a simultaneous
    START just moves the collision a minute later.
    """

    def test_defers_while_a_sim_subprocess_is_resident(self) -> None:
        with patch(
            "syndicate.features.shared.live_refresh_loop._mlb_daily_sim_process_still_running",
            return_value=True,
        ):
            self.assertTrue(intelligence_state_module._mlb_sim_subprocess_running())

    def test_does_not_defer_when_no_sim_is_running(self) -> None:
        with patch(
            "syndicate.features.shared.live_refresh_loop._mlb_daily_sim_process_still_running",
            return_value=False,
        ):
            self.assertFalse(intelligence_state_module._mlb_sim_subprocess_running())

    def test_can_be_disabled_by_env(self) -> None:
        # Escape hatch: if deference ever starves the board, it must be
        # switchable without a deploy.
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_DEFER_TO_MLB_SIM": "false"}, clear=False):
            with patch(
                "syndicate.features.shared.live_refresh_loop._mlb_daily_sim_process_still_running",
                return_value=True,
            ):
                self.assertFalse(intelligence_state_module._mlb_sim_subprocess_running())

    def test_enabled_by_default(self) -> None:
        # This is the fix, so it must be on unless explicitly turned off.
        for value in ("", None):
            with patch.dict(os.environ, {} if value is None else {"SYNDICATE_INTELLIGENCE_DEFER_TO_MLB_SIM": ""}, clear=False):
                os.environ.pop("SYNDICATE_INTELLIGENCE_DEFER_TO_MLB_SIM", None)
                self.assertTrue(intelligence_state_module._defer_to_mlb_sim_enabled())

    def test_a_broken_sim_check_never_stops_the_board(self) -> None:
        # Instrumentation must not be able to break the thing it guards: if
        # the check raises, the pipeline should run, not stall forever.
        with patch(
            "syndicate.features.shared.live_refresh_loop._mlb_daily_sim_process_still_running",
            side_effect=RuntimeError("boom"),
        ):
            self.assertFalse(intelligence_state_module._mlb_sim_subprocess_running())


class DeferToOddsRefreshTests(unittest.TestCase):
    """#57: the board build is moving to live-odds-worker, whose own hazard
    differs from refresh-worker's -- its odds refresh can spawn WNBA SmartSim
    and is documented spiking to ~1.3-1.5GB in the same 2048MB container.
    Stacking the board build on that would relocate the 2026-07-25 outage
    rather than fix it.
    """

    def test_defers_while_an_odds_refresh_is_in_flight_when_enabled(self) -> None:
        # Explicitly enabled: the default is now off (see
        # test_disabled_by_default_after_the_4gb_upgrade).
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_DEFER_TO_ODDS_REFRESH": "true"}, clear=False):
            with patch("syndicate.features.shared.ops_refresh.is_refresh_run_active", return_value=True):
                self.assertTrue(intelligence_state_module._odds_refresh_in_flight())

    def test_does_not_defer_when_no_refresh_is_running(self) -> None:
        with patch("syndicate.features.shared.ops_refresh.is_refresh_run_active", return_value=False):
            self.assertFalse(intelligence_state_module._odds_refresh_in_flight())

    def test_can_be_disabled_by_env(self) -> None:
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_DEFER_TO_ODDS_REFRESH": "false"}, clear=False):
            with patch("syndicate.features.shared.ops_refresh.is_refresh_run_active", return_value=True):
                self.assertFalse(intelligence_state_module._odds_refresh_in_flight())

    def test_disabled_by_default_after_the_4gb_upgrade(self) -> None:
        # This branch existed only to survive the board build sharing a 2GB
        # box with its own odds refresh, and it starved the board completely
        # before it was bounded. At 4GB the arithmetic no longer justifies it
        # (~1479MB board + ~532MB refresh tree ~= 2.0GB). Kept, but off.
        os.environ.pop("SYNDICATE_INTELLIGENCE_DEFER_TO_ODDS_REFRESH", None)
        with patch("syndicate.features.shared.ops_refresh.is_refresh_run_active", return_value=True):
            self.assertFalse(intelligence_state_module._odds_refresh_in_flight())

    def test_can_be_re_enabled_by_env(self) -> None:
        with patch.dict(os.environ, {"SYNDICATE_INTELLIGENCE_DEFER_TO_ODDS_REFRESH": "true"}, clear=False):
            with patch("syndicate.features.shared.ops_refresh.is_refresh_run_active", return_value=True):
                self.assertTrue(intelligence_state_module._odds_refresh_in_flight())

    def test_a_broken_check_never_stalls_the_board(self) -> None:
        # A false positive would stall the board indefinitely, which is worse
        # than the occasional stacking that happens today anyway.
        with patch("syndicate.features.shared.ops_refresh.is_refresh_run_active", side_effect=RuntimeError("boom")):
            self.assertFalse(intelligence_state_module._odds_refresh_in_flight())


class BoardBuildDeferralBoundTests(unittest.TestCase):
    """The two hazards are not symmetric, and treating them as if they were
    took the board down on 2026-07-25 after it moved to live-odds-worker.

    An MLB sim is finite (~15 min), so waiting for one always terminates. An
    odds refresh on that host is effectively continuous -- the tick runs
    every 60s and refreshes regularly outrun it -- so an unbounded
    "defer while a refresh is in flight" degenerated into "never run":
    8 deferrals across 13 iterations, candidate_count 0, and
    snapshot_generated_at never set.
    """

    def _reason(self, *, sim, refresh, count, headroom=True):
        with patch.object(intelligence_state_module, "_mlb_sim_subprocess_running", return_value=sim), patch.object(
            intelligence_state_module, "_odds_refresh_in_flight", return_value=refresh
        ), patch.object(intelligence_state_module, "_board_build_has_memory_headroom", return_value=headroom):
            return intelligence_state_module._board_build_deferral_reason(consecutive_odds_defers=count)

    def test_runs_when_nothing_is_in_the_way(self) -> None:
        self.assertIsNone(self._reason(sim=False, refresh=False, count=0))

    def test_sim_deferral_is_unbounded_because_a_sim_is_finite(self) -> None:
        self.assertEqual(self._reason(sim=True, refresh=False, count=999), "sim_subprocess_resident")

    def test_defers_to_an_odds_refresh_up_to_the_bound(self) -> None:
        self.assertEqual(self._reason(sim=False, refresh=True, count=0), "odds_refresh_in_flight")
        self.assertEqual(
            self._reason(sim=False, refresh=True, count=intelligence_state_module._MAX_CONSECUTIVE_ODDS_REFRESH_DEFERS - 1),
            "odds_refresh_in_flight",
        )

    def test_runs_past_the_bound_when_memory_actually_allows(self) -> None:
        # The anti-starvation branch: a near-continuous refresh must not be
        # able to hold the board off forever.
        self.assertIsNone(
            self._reason(sim=False, refresh=True, count=intelligence_state_module._MAX_CONSECUTIVE_ODDS_REFRESH_DEFERS, headroom=True)
        )

    def test_keeps_deferring_past_the_bound_when_memory_does_not_allow(self) -> None:
        # Overriding a safety wait is only justified by real headroom.
        self.assertEqual(
            self._reason(sim=False, refresh=True, count=99, headroom=False),
            "odds_refresh_in_flight_and_no_headroom",
        )

    def test_sim_takes_precedence_over_the_refresh_branch(self) -> None:
        # A resident sim is the larger, better-evidenced hazard.
        self.assertEqual(self._reason(sim=True, refresh=True, count=99), "sim_subprocess_resident")

    def test_unmeasurable_headroom_counts_as_insufficient(self) -> None:
        with patch("syndicate.features.shared.memory_observability.memory_headroom_snapshot", return_value=None):
            self.assertFalse(intelligence_state_module._board_build_has_memory_headroom())

    def test_broken_headroom_check_counts_as_insufficient(self) -> None:
        with patch("syndicate.features.shared.memory_observability.memory_headroom_snapshot", side_effect=RuntimeError("boom")):
            self.assertFalse(intelligence_state_module._board_build_has_memory_headroom())


class CompactStateForPersistTests(unittest.TestCase):
    """#43's root cause. The board computed 222 candidates correctly every
    cycle, then lost them at write_latest_intelligence_state: the payload had
    reached 8.9MB compact (16.9MB / 393k lines on disk) and Redis answered a
    SET that size with "Connection closed by server". The retry logic is
    sound -- it clears the client cache and reconnects -- but a fresh
    connection cannot fix an oversized value, so it failed twice and the
    build was discarded. Nothing upstream was broken, which is why every
    other signal looked healthy while candidate_count stayed 0.
    """

    def _state(self):
        analysis = {
            "picks": [{"id": 1}],
            "evaluation_record": {
                "artifact_metadata": {"selected_date": "2026-07-25"},
                "metrics": {"roi": 0.1},
                "recommendations": [{"big": "x" * 200} for _ in range(50)],
            },
        }
        return {
            "candidate_count": 222,
            "analysis": analysis,
            "response": {"analysis": json.loads(json.dumps(analysis)), "top_opportunities": []},
            "board_contract": {"schema": "intelligence_board_v1"},
        }

    def test_drops_the_duplicated_response_analysis(self) -> None:
        compact = intelligence_state_module._compact_state_for_persist(self._state())
        self.assertEqual(compact["response"]["analysis"], intelligence_state_module._ANALYSIS_ALIAS_MARKER)

    def test_drops_the_unread_evaluation_recommendations(self) -> None:
        # 1.98MB in production with no reader anywhere in syndicate/ or
        # pipeline/. The fields that ARE consumed stay.
        compact = intelligence_state_module._compact_state_for_persist(self._state())
        record = compact["analysis"]["evaluation_record"]
        self.assertNotIn("recommendations", record)
        self.assertIn("artifact_metadata", record)
        self.assertIn("metrics", record)

    def test_round_trip_restores_response_analysis(self) -> None:
        expanded = intelligence_state_module._expand_persisted_state(
            intelligence_state_module._compact_state_for_persist(self._state())
        )
        self.assertEqual(expanded["response"]["analysis"], expanded["analysis"])
        self.assertNotEqual(expanded["response"]["analysis"], intelligence_state_module._ANALYSIS_ALIAS_MARKER)

    def test_keeps_response_analysis_when_it_genuinely_differs(self) -> None:
        # A wrong board beats a small one: only alias when they truly match.
        state = self._state()
        state["response"]["analysis"] = {"picks": [{"id": 999}]}
        compact = intelligence_state_module._compact_state_for_persist(state)
        self.assertEqual(compact["response"]["analysis"], {"picks": [{"id": 999}]})

    def test_materially_shrinks_the_payload(self) -> None:
        state = self._state()
        before = len(json.dumps(state, default=str))
        after = len(json.dumps(intelligence_state_module._compact_state_for_persist(state), default=str))
        self.assertLess(after, before * 0.5)

    def test_expand_tolerates_pre_change_payloads(self) -> None:
        # State written before this existed has a real dict there already.
        legacy = {"analysis": {"a": 1}, "response": {"analysis": {"a": 1}}}
        self.assertEqual(intelligence_state_module._expand_persisted_state(legacy), legacy)

    def test_expand_handles_missing_response(self) -> None:
        self.assertEqual(intelligence_state_module._expand_persisted_state({"analysis": {}}), {"analysis": {}})
        self.assertIsNone(intelligence_state_module._expand_persisted_state(None))

    def test_leaves_other_top_level_keys_untouched(self) -> None:
        compact = intelligence_state_module._compact_state_for_persist(self._state())
        self.assertEqual(compact["board_contract"], {"schema": "intelligence_board_v1"})
        self.assertEqual(compact["candidate_count"], 222)


def _realistic_candidate(index: int) -> dict:
    """A candidate shaped like production's, sized like production's.

    Field names and relative weights taken from a real full-slate snapshot
    (reports/intelligence/board_snapshot_2026_07_08.json, 6 candidates at 14,922
    bytes each; the 2026-08-09 one measured 12,965). ~13KB here, so a 700-item
    pool is ~9MB -- i.e. over the 8,388,608 ceiling on that object alone, which
    is the condition this whole item exists for.
    """
    return {
        "candidate_id": f"cand-{index}",
        "sport": ["mlb", "nba", "nhl", "nfl"][index % 4],
        "market": "total",
        "edge": 0.05 + (index % 17) / 1000,
        "precomputed_features": {f"feature_{n}": (n * index) % 97 / 7 for n in range(150)},
        "sport_manifest_metadata": {f"artifact_{n}": f"data/{index}/path/{n}.json" for n in range(30)},
        "market_features": {f"mf_{n}": n + index for n in range(40)},
        "advanced_context": {f"ac_{n}": f"value-{n}-{index}" for n in range(35)},
        "simulation": {"runs": 20000, "distribution": [(n * index) % 53 for n in range(120)]},
        "raw_inputs": {f"ri_{n}": n for n in range(25)},
    }


class BoardSnapshotCompressionTests(unittest.TestCase):
    """#317. The structural fix, and the reason the fixtures below are built by
    the PRODUCTION builder rather than by hand.

    Four commits of alias work shipped and were inert because the unit fixtures
    carried a top-level `recommendations` -- the shape the code wanted, not the
    shape `_intelligence_board_snapshot_payload` emits (it nests everything
    under `response` and emits no top-level candidate list). Building the
    fixture through the real function immediately exposed a second defect the
    invented one structurally could not: on the nested shape the alias SOURCE is
    itself in `_CANDIDATE_ALIAS_RESPONSE`, so aliasing it made every other alias
    resolve from a marker.

    So: every payload in this class comes from
    `_board_snapshot_persist_payload`, wrapped exactly as `_persist_locked`
    wraps it.
    """

    _CAP = 8_388_608  # the keyvalue ceiling; cannot be raised (~9MB closes the connection)

    def _snapshot_state(self, count: int = 700) -> dict:
        recommendations = [_realistic_candidate(i) for i in range(count)]
        by_sport: dict[str, list] = {}
        for item in recommendations:
            by_sport.setdefault(item["sport"], []).append(item)
        return {
            "selected_date": "2026-08-09",
            "candidate_count": count,
            "state_last_updated": "2026-08-09T01:25:29Z",
            "recommendations": recommendations,
            "top_opportunities": list(recommendations),
            "top_live_opportunities": recommendations[: count // 2],
            "by_sport": by_sport,
            "board_contract": {
                "schema": "intelligence_board_v1",
                "cards": [{"card_id": f"c{i}", "detail": _realistic_candidate(i)} for i in range(count)],
            },
            "state_meta": {"computed_at": "2026-08-09T01:25:00Z"},
        }

    def _persisted(self, count: int = 700) -> dict:
        # Exactly what _persist_locked builds and hands to _write_state_payload.
        compacted = intelligence_state_module._board_snapshot_persist_payload(
            self._snapshot_state(count), selected_date="2026-08-09", latest_key="key-1"
        )
        return intelligence_state_module._compress_oversized_values(compacted)

    def test_uncompacted_payload_really_does_breach_the_cap(self) -> None:
        # The premise. If this ever stops holding the fixture has drifted away
        # from production and every assertion below is measuring nothing.
        raw = intelligence_state_module._intelligence_board_snapshot_payload(
            self._snapshot_state(), selected_date="2026-08-09"
        )
        self.assertGreater(len(json.dumps(raw, default=str)), self._CAP)

    def test_payload_fits_under_the_keyvalue_ceiling(self) -> None:
        self.assertLess(len(json.dumps(self._persisted(), default=str)), self._CAP)

    def test_round_trip_is_lossless(self) -> None:
        state = self._snapshot_state()
        expanded = intelligence_state_module._expand_persisted_state(self._persisted())
        response = expanded["response"]
        self.assertEqual(response["recommendations"], state["recommendations"])
        self.assertEqual(response["top_opportunities"], state["top_opportunities"])
        self.assertEqual(response["top_live_opportunities"], state["top_live_opportunities"])
        self.assertEqual(response["by_sport"], state["by_sport"])
        self.assertEqual(expanded["board_contract"], state["board_contract"])
        self.assertEqual(expanded["latest_key"], "key-1")

    def test_no_alias_marker_survives_expansion(self) -> None:
        # Trap 3's failure mode leaves no marker behind -- it round-trips every
        # field to a WRONG value. So assert on the values above AND on the
        # absence of markers here; neither check alone catches both shapes.
        blob = json.dumps(intelligence_state_module._expand_persisted_state(self._persisted()), default=str)
        self.assertNotIn(intelligence_state_module._MEMBER_ALIAS_KEY, blob)
        self.assertNotIn(intelligence_state_module._COMPRESSED_VALUE_KEY, blob)
        self.assertNotIn("__alias_of__", blob)

    def test_freshness_scalars_stay_readable_without_decompressing(self) -> None:
        # _read_state_payload picks keyvalue-vs-artifact by comparing these on
        # the RAW payload. Compressing the whole thing would blind that.
        persisted = self._persisted()
        self.assertTrue(intelligence_state_module._state_payload_timestamp(persisted))
        self.assertEqual(persisted["selected_date"], "2026-08-09")
        self.assertEqual(persisted["candidate_count"], 700)

    def test_small_payloads_are_left_alone(self) -> None:
        small = {"selected_date": "2026-08-09", "response": {"recommendations": [{"a": 1}]}}
        self.assertEqual(intelligence_state_module._compress_oversized_values(small), small)

    def test_unknown_codec_is_refused_not_guessed(self) -> None:
        # #320. A reader that hands back the envelope where a candidate list
        # belongs gives every consumer a board-shaped object full of nulls.
        poisoned = {
            "response": {
                intelligence_state_module._COMPRESSED_VALUE_KEY: "zstd-b64-v9",
                "data": "not-ours",
            }
        }
        self.assertIsNone(intelligence_state_module._expand_persisted_state(poisoned))

    def test_corrupt_blob_is_refused_not_guessed(self) -> None:
        corrupt = {
            "response": {
                intelligence_state_module._COMPRESSED_VALUE_KEY: intelligence_state_module._COMPRESSED_VALUE_CODEC,
                "data": "!!!not-base64!!!",
            }
        }
        self.assertIsNone(intelligence_state_module._expand_persisted_state(corrupt))

    def test_uncompressed_payloads_still_expand(self) -> None:
        # Every board written before this shipped, plus every quiet slate that
        # stays under the threshold forever.
        legacy = {"analysis": {"a": 1}, "response": {"analysis": {"a": 1}}}
        self.assertEqual(intelligence_state_module._expand_persisted_state(legacy), legacy)


class BoardSnapshotWriteSiteParityTests(unittest.TestCase):
    """#317. Both write sites must build the payload through the same function.

    The item's whole history is one fix landing on `write_latest_intelligence_
    state` and never on `_persist_locked`, which is the site the live background
    loop actually uses: `#105`'s size fallback, then four separate compaction
    commits. This test fails if either site grows its own payload construction
    again.
    """

    def test_neither_write_site_builds_its_own_payload(self) -> None:
        import inspect

        source = inspect.getsource(intelligence_state_module)
        builder = "_intelligence_board_snapshot_payload("
        # One definition, one call -- the call being the one inside
        # _board_snapshot_persist_payload.
        self.assertEqual(source.count(f"def {builder}"), 1)
        self.assertEqual(source.count(builder), 2, "a write site is building the snapshot payload itself again")


class FutureDatedPayloadEvictionTests(unittest.TestCase):
    """#65 -> #64. Future-dated payloads were originally kept on the reasoning
    that one is "a real look-ahead request". That only holds when look-ahead is
    actually enabled, and it is off in production.

    Consequence: after ~19:00 CT a payload dated TOMORROW got built. Tomorrow
    has a schedule but no odds and no sim artifacts (soccer reported
    data_health=missing; MLB generated=0 off 15 dashboard games), so every
    candidate produced for it lacked both odds and projection and was correctly
    rejected as missing_projection_or_odds. Generation looked healthy, 16
    candidates survived every filter, and the pool still came out empty.
    """

    def _reason(self, payload, today="2026-07-25"):
        return intelligence_state_module._watched_payload_eviction_reason(payload, today)

    def setUp(self) -> None:
        self._prior = os.environ.get("SYNDICATE_LOOK_AHEAD_ENABLED")
        os.environ.pop("SYNDICATE_LOOK_AHEAD_ENABLED", None)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._prior is None:
            os.environ.pop("SYNDICATE_LOOK_AHEAD_ENABLED", None)
        else:
            os.environ["SYNDICATE_LOOK_AHEAD_ENABLED"] = self._prior

    def test_evicts_tomorrow_when_look_ahead_is_disabled(self) -> None:
        self.assertEqual(self._reason({"question": "q", "date": "2026-07-26"}), "future_date:2026-07-26")

    def test_keeps_tomorrow_when_look_ahead_is_enabled(self) -> None:
        # Enabling look-ahead restores the original behaviour deliberately
        # rather than by accident.
        with patch.dict(os.environ, {"SYNDICATE_LOOK_AHEAD_ENABLED": "true"}, clear=False):
            self.assertIsNone(self._reason({"question": "q", "date": "2026-07-26"}))

    def test_still_evicts_stale_dates(self) -> None:
        self.assertEqual(self._reason({"question": "q", "date": "2026-07-24"}), "stale_date:2026-07-24")

    def test_keeps_today(self) -> None:
        self.assertIsNone(self._reason({"question": "q", "date": "2026-07-25"}))

    def test_keeps_undated_payload(self) -> None:
        # The undated payload is the legitimate "today" default.
        self.assertIsNone(self._reason({"question": "q"}))

    def test_distinguishes_stale_from_future_in_the_reason(self) -> None:
        # Two different bugs; a shared reason string would hide which fired.
        stale = self._reason({"question": "q", "date": "2026-07-01"})
        future = self._reason({"question": "q", "date": "2026-08-01"})
        self.assertTrue(stale.startswith("stale_date:"))
        self.assertTrue(future.startswith("future_date:"))


class EmptyOverGoodBoardGuardTests(unittest.TestCase):
    """Observed 2026-07-26: one cycle produced 84 candidates and a later cycle
    building TOMORROW's date produced 0 -- every candidate rejected as
    missing_projection_or_odds, because tomorrow has a schedule but no odds or
    sim artifacts yet -- and overwrote the good board with the empty one.

    Same failure class as #8, where an exception handler published a hardcoded
    empty board over a good one. #65 removes the cause by refusing future-dated
    builds; this refuses the symptom, so any future source of an empty build
    cannot erase a populated board.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.environ["SYNDICATE_REPORTS_ROOT"] = str(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(lambda: os.environ.pop("SYNDICATE_REPORTS_ROOT", None))
        self.addCleanup(lambda: os.environ.pop("SYNDICATE_EMPTY_BOARD_PROTECTION_SECONDS", None))
        self.incoming = {"selected_date": "2026-07-25", "candidate_count": 0}

    def _guard(self, existing):
        with patch.object(intelligence_state_module, "read_json_file", return_value=existing):
            return intelligence_state_module._empty_write_would_clobber_good_board(self.incoming)

    def test_blocks_empty_write_over_a_recent_populated_board(self) -> None:
        existing = {
            "selected_date": "2026-07-25",
            "candidate_count": 84,
            "state_last_updated": intelligence_state_module._utc_now(),
        }
        self.assertTrue(self._guard(existing))

    def test_allows_empty_write_once_the_good_board_is_stale(self) -> None:
        # An empty board is legitimately correct at the end of a slate, so
        # refusing forever would freeze a stale board instead of protecting it.
        existing = {
            "selected_date": "2026-07-25",
            "candidate_count": 84,
            "state_last_updated": "2026-07-25T00:00:00+00:00",
        }
        self.assertFalse(self._guard(existing))

    def test_allows_when_existing_is_already_empty(self) -> None:
        existing = {
            "selected_date": "2026-07-25",
            "candidate_count": 0,
            "state_last_updated": intelligence_state_module._utc_now(),
        }
        self.assertFalse(self._guard(existing))

    def test_does_not_protect_a_different_dates_board(self) -> None:
        existing = {
            "selected_date": "2026-07-26",
            "candidate_count": 84,
            "state_last_updated": intelligence_state_module._utc_now(),
        }
        self.assertFalse(self._guard(existing))

    def test_allows_when_there_is_no_existing_state(self) -> None:
        self.assertFalse(self._guard(None))

    def test_fails_open_on_a_read_error(self) -> None:
        # A guard that blocks writes on ambiguity is worse than the bug it
        # prevents: it could freeze the board permanently.
        with patch.object(intelligence_state_module, "read_json_file", side_effect=RuntimeError("boom")):
            self.assertFalse(intelligence_state_module._empty_write_would_clobber_good_board(self.incoming))

    def test_can_be_disabled_by_env(self) -> None:
        os.environ["SYNDICATE_EMPTY_BOARD_PROTECTION_SECONDS"] = "0"
        existing = {
            "selected_date": "2026-07-25",
            "candidate_count": 84,
            "state_last_updated": intelligence_state_module._utc_now(),
        }
        self.assertFalse(self._guard(existing))


class UnbuildablePayloadSkippedAtPointOfUseTests(unittest.TestCase):
    """The #65 eviction shipped and then never fired once in production.

    Cause: the eviction sweep lives inside `if not self._pending_keys`, so it
    only runs when the queue is EMPTY. Production is never empty -- observed
    pending_keys=3, watched_payloads=4 -- so the tomorrow-dated payload was
    popped straight past the sweep meant to remove it and built anyway.
    A queue-maintenance guard cannot protect a queue that always has a backlog;
    the check has to sit at the point of use.
    """

    def test_eviction_sweep_is_gated_on_an_empty_queue(self) -> None:
        # Documents WHY the point-of-use check is needed. If this ever stops
        # being true the second guard is redundant rather than load-bearing.
        import inspect

        source = inspect.getsource(intelligence_state_module.IntelligenceStateService._background_loop)
        sweep_index = source.index("if not self._pending_keys:")
        evict_index = source.index("evictable_keys")
        self.assertLess(sweep_index, evict_index, "eviction sweep is no longer inside the empty-queue branch")

    def test_point_of_use_check_runs_regardless_of_backlog(self) -> None:
        # The popped payload is checked directly, so a backlog cannot bypass it.
        import inspect

        source = inspect.getsource(intelligence_state_module.IntelligenceStateService._background_loop)
        pop_index = source.index("self._pending_keys.popitem(last=False)")
        guard_index = source.index("SKIPPED_UNBUILDABLE_PAYLOAD")
        self.assertLess(pop_index, guard_index, "unbuildable check must come after the pop")
        # And it must drop from both maps, or _sync_persisted_queue_locked
        # re-reads the payload next iteration and this becomes a hot loop.
        guard_block = source[guard_index : guard_index + 700]
        self.assertIn("self._watched_payloads.pop", guard_block)
        self.assertIn("self._pending_keys.pop", guard_block)
        self.assertIn("self._persist_locked()", guard_block)

    def test_future_and_stale_payloads_are_both_unbuildable(self) -> None:
        os.environ.pop("SYNDICATE_LOOK_AHEAD_ENABLED", None)
        self.addCleanup(lambda: os.environ.pop("SYNDICATE_LOOK_AHEAD_ENABLED", None))
        reason = intelligence_state_module._watched_payload_eviction_reason
        self.assertIsNotNone(reason({"question": "q", "date": "2026-07-26"}, "2026-07-25"))
        self.assertIsNotNone(reason({"question": "q", "date": "2026-07-24"}, "2026-07-25"))
        self.assertIsNone(reason({"question": "q", "date": "2026-07-25"}, "2026-07-25"))


class NoDeferralCanStarveTests(unittest.TestCase):
    """#63, written after getting this wrong THREE times in one session.

    Every deferral in this system waits on a producer that is near-continuous
    in aggregate even though each individual run is finite:

      1. board build waits on the odds refresh -- refresh outruns the 60s tick
      2. sim waits on the board build           -- build re-queues every 60s
      3. board build waits on a resident sim    -- "sims chain back-to-back
                                                   for hours on a live slate"

    Each time, per-side reasoning said "the other side's run is finite, so
    waiting terminates", and each time the DUTY CYCLE made that false. This
    test asserts the property that actually matters: with the counterpart
    permanently busy, every deferral must still eventually yield None.
    """

    ALWAYS_BUSY_HAZARDS = ("_mlb_sim_subprocess_running", "_odds_refresh_in_flight")

    def test_every_hazard_eventually_lets_the_board_build_run(self) -> None:
        for hazard in self.ALWAYS_BUSY_HAZARDS:
            with self.subTest(hazard=hazard):
                patches = {name: (name == hazard) for name in self.ALWAYS_BUSY_HAZARDS}
                with patch.object(intelligence_state_module, "_mlb_sim_subprocess_running", return_value=patches["_mlb_sim_subprocess_running"]), patch.object(
                    intelligence_state_module, "_odds_refresh_in_flight", return_value=patches["_odds_refresh_in_flight"]
                ), patch.object(intelligence_state_module, "_board_build_has_memory_headroom", return_value=True):
                    ran = False
                    odds_defers = sim_defers = 0
                    # Generous ceiling: the point is that it terminates at all.
                    for _ in range(50):
                        reason = intelligence_state_module._board_build_deferral_reason(
                            consecutive_odds_defers=odds_defers, consecutive_sim_defers=sim_defers
                        )
                        if reason is None:
                            ran = True
                            break
                        if reason == "sim_subprocess_resident":
                            sim_defers += 1
                        elif reason == "odds_refresh_in_flight":
                            odds_defers += 1
                        else:
                            self.fail(f"unbounded deferral reason with headroom available: {reason}")
                    self.assertTrue(ran, f"{hazard} being permanently busy starves the board build")

    def test_both_hazards_busy_still_terminates(self) -> None:
        # The realistic live-slate case: a sim resident AND a refresh running.
        with patch.object(intelligence_state_module, "_mlb_sim_subprocess_running", return_value=True), patch.object(
            intelligence_state_module, "_odds_refresh_in_flight", return_value=True
        ), patch.object(intelligence_state_module, "_board_build_has_memory_headroom", return_value=True):
            odds_defers = sim_defers = 0
            for _ in range(50):
                reason = intelligence_state_module._board_build_deferral_reason(
                    consecutive_odds_defers=odds_defers, consecutive_sim_defers=sim_defers
                )
                if reason is None:
                    break
                if reason == "sim_subprocess_resident":
                    sim_defers += 1
                elif reason == "odds_refresh_in_flight":
                    odds_defers += 1
            else:
                self.fail("board build starved with both hazards permanently busy")

    def test_no_headroom_is_the_only_reason_a_deferral_may_persist(self) -> None:
        # Refusing forever is legitimate ONLY when the box genuinely cannot fit
        # the work -- and that must report a distinct reason so it is never
        # mistaken for politeness.
        with patch.object(intelligence_state_module, "_mlb_sim_subprocess_running", return_value=True), patch.object(
            intelligence_state_module, "_odds_refresh_in_flight", return_value=False
        ), patch.object(intelligence_state_module, "_board_build_has_memory_headroom", return_value=False):
            reason = intelligence_state_module._board_build_deferral_reason(
                consecutive_odds_defers=0, consecutive_sim_defers=99
            )
        self.assertIn("no_headroom", reason)

    def test_force_despite_sim_env_override_skips_the_wait_entirely(self) -> None:
        # Explicit force lever added 2026-07-27, off by default: same-session
        # testing of #108's keyvalue-too-large fallback needed a board build
        # to run NOW on refresh-worker's own healthy 4GB, not after waiting
        # out up to 5 defer cycles -- confirmed memory headroom was fine
        # (3.19GB free) so the wait itself was the only thing in the way.
        with patch.object(intelligence_state_module, "_mlb_sim_subprocess_running", return_value=True):
            with patch.dict(os.environ, {"SYNDICATE_BOARD_BUILD_FORCE_DESPITE_SIM": "true"}):
                reason = intelligence_state_module._board_build_deferral_reason(consecutive_odds_defers=0, consecutive_sim_defers=0)
        self.assertIsNone(reason)

    def test_force_despite_sim_env_override_is_off_by_default(self) -> None:
        with patch.object(intelligence_state_module, "_mlb_sim_subprocess_running", return_value=True):
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SYNDICATE_BOARD_BUILD_FORCE_DESPITE_SIM", None)
                reason = intelligence_state_module._board_build_deferral_reason(consecutive_odds_defers=0, consecutive_sim_defers=0)
        self.assertEqual(reason, "sim_subprocess_resident")


class DefaultBoardWindowDatesTests(unittest.TestCase):
    """#93 follow-up. The single-date "latest slot" model is what let a
    rollover-computed response silently corrupt "today"'s shared storage
    key. _default_board_window_dates replaces the single ambiguous default
    with an explicit, bounded set of dates the background loop keeps warm
    independently -- each with its own stable key, so there is nothing left
    for a rollover to exploit.
    """

    def setUp(self) -> None:
        self._prior = os.environ.get("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS")
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._prior is None:
            os.environ.pop("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS", None)
        else:
            os.environ["SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS"] = self._prior

    def test_includes_today_and_next_n_days_when_all_supported(self) -> None:
        with patch.object(
            intelligence_state_module,
            "_supported_intelligence_dates",
            return_value=["2026-07-27", "2026-07-28", "2026-07-29", "2026-07-30"],
        ):
            result = intelligence_state_module._default_board_window_dates("2026-07-27")
        self.assertEqual(result, ["2026-07-27", "2026-07-28", "2026-07-29"])

    def test_always_includes_today_even_if_unsupported(self) -> None:
        # Artifacts for today may not have posted yet when the loop starts
        # the day -- today must never be silently dropped from the window.
        with patch.object(
            intelligence_state_module,
            "_supported_intelligence_dates",
            return_value=["2026-07-28"],
        ):
            result = intelligence_state_module._default_board_window_dates("2026-07-27")
        self.assertIn("2026-07-27", result)

    def test_excludes_dates_outside_supported_set(self) -> None:
        with patch.object(
            intelligence_state_module,
            "_supported_intelligence_dates",
            return_value=["2026-07-27"],
        ):
            result = intelligence_state_module._default_board_window_dates("2026-07-27")
        self.assertNotIn("2026-07-29", result)
        self.assertEqual(result, ["2026-07-27"])

    def test_respects_window_days_env_override(self) -> None:
        os.environ["SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS"] = "1"
        with patch.object(
            intelligence_state_module,
            "_supported_intelligence_dates",
            return_value=["2026-07-27", "2026-07-28", "2026-07-29"],
        ):
            result = intelligence_state_module._default_board_window_dates("2026-07-27")
        self.assertEqual(result, ["2026-07-27"])

    def test_window_days_env_override_is_clamped(self) -> None:
        os.environ["SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS"] = "99"
        with patch.object(
            intelligence_state_module,
            "_supported_intelligence_dates",
            return_value=[f"2026-08-{day:02d}" for day in range(1, 15)],
        ):
            result = intelligence_state_module._default_board_window_dates("2026-08-01")
        self.assertEqual(len(result), 7)


class EnsureDefaultBoardWindowWatchedTests(unittest.TestCase):
    """#93 follow-up. Before this fix, the background loop only ever seeded
    one payload per cycle (today's, dateless-or-not depending on caller) --
    there was no proactive, cadence-differentiated multi-date watch set at
    all. These tests fail against pre-fix code because
    _ensure_default_board_window_watched does not exist there.
    """

    def _service_with_window(self, window_dates):
        service = IntelligenceStateService()
        self._patches = [
            patch.object(intelligence_state_module, "central_today_iso", return_value=window_dates[0]),
            patch.object(intelligence_state_module, "_default_board_window_dates", return_value=window_dates),
            patch.object(service, "queue_refresh", side_effect=lambda payload: _payload_key(payload)),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        return service

    def test_queues_full_window_on_first_call(self) -> None:
        service = self._service_with_window(["2026-07-27", "2026-07-28", "2026-07-29"])
        service._ensure_default_board_window_watched()
        queued_dates = [call.args[0]["date"] for call in service.queue_refresh.call_args_list]
        self.assertEqual(queued_dates, ["2026-07-27", "2026-07-28", "2026-07-29"])

    def test_throttles_future_dates_but_not_today(self) -> None:
        service = self._service_with_window(["2026-07-27", "2026-07-28"])
        with patch.object(intelligence_state_module.time, "time", return_value=1000.0):
            service._ensure_default_board_window_watched()
        self.assertEqual(service.queue_refresh.call_count, 2)
        service.queue_refresh.reset_mock()

        # A moment later (well under the slow-refresh window): today must be
        # re-queued again (matching the pre-existing every-cycle cadence the
        # single-date default already had), but tomorrow must NOT be -- this
        # is the assertion that fails against pre-fix code, since no such
        # differentiation exists there at all.
        with patch.object(intelligence_state_module.time, "time", return_value=1010.0):
            service._ensure_default_board_window_watched()
        queued_dates = [call.args[0]["date"] for call in service.queue_refresh.call_args_list]
        self.assertEqual(queued_dates, ["2026-07-27"])

    def test_requeues_future_date_after_slow_refresh_interval_elapses(self) -> None:
        service = self._service_with_window(["2026-07-27", "2026-07-28"])
        os.environ["SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS"] = "60"
        self.addCleanup(lambda: os.environ.pop("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS", None))
        with patch.object(intelligence_state_module.time, "time", return_value=1000.0):
            service._ensure_default_board_window_watched()
        service.queue_refresh.reset_mock()
        with patch.object(intelligence_state_module.time, "time", return_value=1061.0):
            service._ensure_default_board_window_watched()
        queued_dates = [call.args[0]["date"] for call in service.queue_refresh.call_args_list]
        self.assertEqual(queued_dates, ["2026-07-27", "2026-07-28"])

    def test_a_GATED_future_date_says_so_with_the_numbers(self) -> None:
        """The floor must be OBSERVABLE, not merely applied.

        Before `#631` nothing on this path emitted anything, so "does the floor
        clip?" could only be inferred from BUILD_SPAN_ENTER -- and a build span
        cannot separate a clipped ENQUEUE from a capacity-limited build. A lane
        made exactly that inference on 2026-09-02 and got it wrong.
        """
        service = self._service_with_window(["2026-07-27", "2026-07-28"])
        os.environ["SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS"] = "600"
        self.addCleanup(
            lambda: os.environ.pop("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS", None))
        with patch.object(intelligence_state_module.time, "time", return_value=1000.0):
            service._ensure_default_board_window_watched()
        with patch("builtins.print") as printer:
            with patch.object(intelligence_state_module.time, "time", return_value=1010.0):
                service._ensure_default_board_window_watched()
        printed = " ".join(str(c.args[0]) for c in printer.call_args_list if c.args)
        self.assertIn("BOARD_WINDOW_QUEUE_GATED date=2026-07-28", printed)
        self.assertIn("elapsed_s=10.0", printed)
        self.assertIn("floor_s=600", printed)

    def test_the_ADMITTED_side_logs_too_so_the_gate_has_a_DENOMINATOR(self) -> None:
        """A GATED count with no ADMITTED count is a count, not a rate."""
        service = self._service_with_window(["2026-07-27", "2026-07-28"])
        with patch("builtins.print") as printer:
            with patch.object(intelligence_state_module.time, "time", return_value=1000.0):
                service._ensure_default_board_window_watched()
        printed = " ".join(str(c.args[0]) for c in printer.call_args_list if c.args)
        self.assertIn("BOARD_WINDOW_QUEUED date=2026-07-27", printed)
        self.assertIn("throttled=no", printed)
        self.assertIn("BOARD_WINDOW_QUEUED date=2026-07-28", printed)
        self.assertIn("throttled=yes", printed)
        self.assertNotIn("BOARD_WINDOW_QUEUE_GATED", printed)

    def test_today_is_never_gated_however_short_the_gap(self) -> None:
        """Behaviour must be UNCHANGED by the telemetry: today has no floor."""
        service = self._service_with_window(["2026-07-27", "2026-07-28"])
        with patch.object(intelligence_state_module.time, "time", return_value=1000.0):
            service._ensure_default_board_window_watched()
        service.queue_refresh.reset_mock()
        with patch.object(intelligence_state_module.time, "time", return_value=1000.5):
            service._ensure_default_board_window_watched()
        queued = [call.args[0]["date"] for call in service.queue_refresh.call_args_list]
        self.assertEqual(queued, ["2026-07-27"])

    def test_slow_refresh_default_outlasts_the_background_loop_period(self) -> None:
        """The default must be LONGER than one loop iteration, or it gates nothing.

        This throttle is consulted once per `_background_loop` pass. If the
        window is shorter than the loop's own period it has always expired by
        the time it is next read, so today+1 is re-queued every pass and the
        docstring's "slow trickle" silently becomes the "flat 3x multiply" it
        promises to avoid.

        MEASURED on refresh-worker `277062cd`, 2026-08-27 12:55-16:03Z, pairing
        CALLING_COMPUTE -> RETURNED_FROM_COMPUTE: 214s for a cheap iteration and
        674-783s when the overview actually ran. The old 300s default sat
        between those, which is why production logged a clean 1:1 today /
        today+1 alternation instead of a trickle.

        Pinned against the SLOWEST measured period so the default cannot drift
        back under it. This asserts the DEFAULT, so it must run with the env var
        absent.
        """
        os.environ.pop("SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS", None)
        service = self._service_with_window(["2026-07-27", "2026-07-28"])
        with patch.object(intelligence_state_module.time, "time", return_value=1000.0):
            service._ensure_default_board_window_watched()
        service.queue_refresh.reset_mock()

        slowest_measured_loop_period_s = 783.0
        with patch.object(
            intelligence_state_module.time,
            "time",
            return_value=1000.0 + slowest_measured_loop_period_s,
        ):
            service._ensure_default_board_window_watched()

        queued_dates = [call.args[0]["date"] for call in service.queue_refresh.call_args_list]
        self.assertEqual(
            queued_dates,
            ["2026-07-27"],
            "today+1 was re-queued one slow loop iteration later, so the throttle "
            "is finer than the loop period and does not actually throttle",
        )


class ReadCombinedIntelligenceResponseTests(unittest.TestCase):
    """#93 follow-up. read_combined_intelligence_response is the read-side
    half of the board redesign: it unions several already-computed per-date
    responses (written to disk by write_latest_intelligence_state under
    their own date-keyed files, per the earlier fix in this same session)
    into one cross-date board. Every test here fails outright against
    pre-fix code, since the function does not exist there.
    """

    def _write_daily_fixture(self, reports_root: Path, date: str, by_sport: dict) -> None:
        candidate_count = sum(len(items) for items in by_sport.values())
        refresh_state_store.write_json_file(
            reports_root / "intelligence" / f"intelligence_state_{date.replace('-', '_')}.json",
            {
                "ok": True,
                "selected_date": date,
                "candidate_count": candidate_count,
                "by_sport": by_sport,
            },
        )

    def test_unions_multiple_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(reports_root, "2030-01-01", {"mlb": [{"name": "MLB Play", "score": 5.0}]})
            self._write_daily_fixture(reports_root, "2030-01-02", {"wnba": [{"name": "WNBA Play", "score": 3.0}]})
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-01-01", "2030-01-02"])

        self.assertEqual(result["dates_covered"], ["2030-01-01", "2030-01-02"])
        self.assertEqual(result["candidate_count"], 2)
        self.assertIn("mlb", result["by_sport"])
        self.assertIn("wnba", result["by_sport"])
        names = {item.get("name") for item in result["ranked_all"]}
        self.assertEqual(names, {"MLB Play", "WNBA Play"})

    def test_skips_missing_or_empty_dates_without_erroring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(reports_root, "2030-02-01", {"mlb": [{"name": "MLB Play", "score": 5.0}]})
            # 2030-02-02 has no fixture file at all.
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-02-01", "2030-02-02"])

        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["by_date"]["2030-02-02"]["candidate_count"], 0)

    def test_tags_source_board_date_per_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(reports_root, "2030-03-01", {"mlb": [{"name": "MLB Play", "score": 5.0}]})
            self._write_daily_fixture(reports_root, "2030-03-02", {"mlb": [{"name": "MLB Play 2", "score": 4.0}]})
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-03-01", "2030-03-02"])

        by_name = {item["name"]: item["source_board_date"] for item in result["ranked_all"]}
        self.assertEqual(by_name["MLB Play"], "2030-03-01")
        self.assertEqual(by_name["MLB Play 2"], "2030-03-02")

    def test_prefers_fresher_of_in_memory_snapshot_and_on_disk_file(self) -> None:
        # #128: before this fix, a non-empty in-memory snapshot was trusted
        # unconditionally forever, even after a newer on-disk file existed
        # for the same date -- confirmed live 2026-07-29: web kept serving a
        # ~1 AM, zero-MLB-prop in-memory snapshot for 7+ hours after
        # refresh-worker had already computed and published a fresh
        # 98-candidate/61-MLB-prop state to web's own disk. Locks in
        # "fresher wins" by timestamp, matching _read_state_payload's
        # existing keyvalue-vs-artifact comparison pattern.
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            stale_response = {
                "ok": True,
                "selected_date": "2030-07-10",
                "candidate_count": 1,
                "by_sport": {"mlb": [{"name": "Stale MLB Play", "score": 1.0}]},
                "last_updated": "2030-07-10T01:00:00Z",
            }
            fresh_response = {
                "ok": True,
                "selected_date": "2030-07-10",
                "candidate_count": 1,
                "by_sport": {"mlb": [{"name": "Fresh MLB Play", "score": 9.0}]},
                "last_updated": "2030-07-10T08:00:00Z",
            }
            refresh_state_store.write_json_file(
                reports_root / "intelligence" / "intelligence_state_2030_07_10.json",
                fresh_response,
            )
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                service = intelligence_state_module._INTELLIGENCE_STATE_SERVICE
                payload = service._default_payload()
                payload["date"] = "2030-07-10"
                key = _payload_key(service._normalize_payload(payload))
                service._snapshots[key] = IntelligenceSnapshot(
                    key=key,
                    payload=payload,
                    response=stale_response,
                    computed_at="2030-07-10T01:00:00Z",
                    source_fingerprint="stale",
                )
                try:
                    result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-07-10"])
                finally:
                    service._snapshots.pop(key, None)

        names = {item.get("name") for item in result["ranked_all"]}
        self.assertIn("Fresh MLB Play", names)
        self.assertNotIn("Stale MLB Play", names)

    def test_still_prefers_in_memory_snapshot_when_it_is_the_fresher_one(self) -> None:
        # The flip side of the test above: a genuinely fresher in-memory
        # snapshot (the common case -- same process just computed it) must
        # still win over an older on-disk file, not get bypassed entirely.
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            stale_disk_response = {
                "ok": True,
                "selected_date": "2030-07-11",
                "candidate_count": 1,
                "by_sport": {"mlb": [{"name": "Stale Disk Play", "score": 1.0}]},
                "last_updated": "2030-07-11T01:00:00Z",
            }
            fresh_memory_response = {
                "ok": True,
                "selected_date": "2030-07-11",
                "candidate_count": 1,
                "by_sport": {"mlb": [{"name": "Fresh Memory Play", "score": 9.0}]},
                "last_updated": "2030-07-11T08:00:00Z",
            }
            refresh_state_store.write_json_file(
                reports_root / "intelligence" / "intelligence_state_2030_07_11.json",
                stale_disk_response,
            )
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                service = intelligence_state_module._INTELLIGENCE_STATE_SERVICE
                payload = service._default_payload()
                payload["date"] = "2030-07-11"
                key = _payload_key(service._normalize_payload(payload))
                service._snapshots[key] = IntelligenceSnapshot(
                    key=key,
                    payload=payload,
                    response=fresh_memory_response,
                    computed_at="2030-07-11T08:00:00Z",
                    source_fingerprint="fresh",
                )
                try:
                    result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-07-11"])
                finally:
                    service._snapshots.pop(key, None)

        names = {item.get("name") for item in result["ranked_all"]}
        self.assertIn("Fresh Memory Play", names)
        self.assertNotIn("Stale Disk Play", names)

    def test_never_calls_build_candidate_pool(self) -> None:
        # The hard invariant: this function must be read-only. A call to
        # _build_candidate_pool here would reintroduce the exact
        # OOM-multiplication risk the combined-board design exists to avoid.
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(reports_root, "2030-04-01", {"mlb": [{"name": "MLB Play", "score": 5.0}]})
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                with patch.object(
                    intelligence_state_module.IntelligenceStateService,
                    "_build_candidate_pool",
                    side_effect=AssertionError("read_combined_intelligence_response must never compute"),
                ):
                    result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-04-01"])
        self.assertEqual(result["candidate_count"], 1)

    def test_sorting_has_no_date_component(self) -> None:
        # A lower-scored candidate from an earlier date must not outrank a
        # higher-scored candidate from a later date -- date is a filter
        # dimension, never a ranking one.
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(
                reports_root,
                "2030-05-01",
                {"mlb": [{"name": "Low Score Early", "score": 1.0, "simulated_edge": 0.01, "confidence": 0.1}]},
            )
            self._write_daily_fixture(
                reports_root,
                "2030-05-02",
                {"mlb": [{"name": "High Score Late", "score": 99.0, "simulated_edge": 0.5, "confidence": 0.9}]},
            )
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                result = intelligence_state_module.read_combined_intelligence_response(dates=["2030-05-01", "2030-05-02"])

        cards = result["board_contract"]["cards"]
        names_in_order = [card.get("name") for card in cards]
        self.assertEqual(names_in_order[0], "High Score Late")

    def test_applies_sport_and_limit_slicing_across_merged_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(reports_root, "2030-06-01", {"mlb": [{"name": "MLB A", "score": 5.0}]})
            self._write_daily_fixture(
                reports_root,
                "2030-06-02",
                {"mlb": [{"name": "MLB B", "score": 4.0}], "wnba": [{"name": "WNBA A", "score": 3.0}]},
            )
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                result = intelligence_state_module.read_combined_intelligence_response(
                    dates=["2030-06-01", "2030-06-02"], sport="mlb", limit=1
                )

        self.assertEqual(len(result["top_opportunities"]), 1)
        self.assertNotIn("WNBA A", [item.get("name") for item in result["top_opportunities"]])

    def test_default_window_reads_a_built_date_even_when_not_in_supported_dates(self) -> None:
        # #110: WNBA (or any sport) can have a real, already-built-and-
        # published board for tomorrow while that sport's own
        # available_dates() probe (a narrower "published schedule artifact"
        # check) still doesn't list tomorrow yet. Before this fix, the
        # default (no explicit `dates`) window came from
        # _default_board_window_dates(), which intersects with
        # _supported_intelligence_dates() -- so tomorrow's already-built
        # board was silently never even attempted. This asserts the default
        # window now reads it regardless.
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            self._write_daily_fixture(reports_root, "2026-07-27", {"mlb": [{"name": "MLB Today", "score": 5.0}]})
            self._write_daily_fixture(reports_root, "2026-07-28", {"wnba": [{"name": "WNBA Tomorrow", "score": 3.0}]})
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                with patch.object(intelligence_state_module, "central_today_iso", return_value="2026-07-27"):
                    # Tomorrow is deliberately excluded here -- this is the
                    # exact production condition that reproduced the bug.
                    with patch.object(
                        intelligence_state_module,
                        "_supported_intelligence_dates",
                        return_value=["2026-07-27"],
                    ):
                        result = intelligence_state_module.read_combined_intelligence_response()

        self.assertEqual(result["dates_covered"], ["2026-07-27", "2026-07-28", "2026-07-29"])
        self.assertEqual(result["by_date"]["2026-07-28"]["candidate_count"], 1)
        names = {item.get("name") for item in result["ranked_all"]}
        self.assertIn("WNBA Tomorrow", names)

    def test_falls_back_to_today_and_window_when_nothing_warm(self) -> None:
        # #110: the default window is now the raw today..today+N-1 span
        # (_board_window_candidate_dates), not the availability-filtered
        # _default_board_window_dates -- every date here is a genuine miss,
        # so all degrade gracefully to 0 rather than being narrowed to just
        # today upfront.
        with tempfile.TemporaryDirectory() as tmp_dir:
            reports_root = Path(tmp_dir) / "reports"
            with patch.object(intelligence_state_module, "reports_root", return_value=reports_root):
                with patch.object(intelligence_state_module, "central_today_iso", return_value="2030-07-01"):
                    result = intelligence_state_module.read_combined_intelligence_response(dates=[])

        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(result["dates_covered"], ["2030-07-01", "2030-07-02", "2030-07-03"])
        self.assertIsInstance(result["ranked_all"], list)


class BoardWindowWatchFailureDoesNotKillTheLoopTests(unittest.TestCase):
    """#95 follow-up. _ensure_default_board_window_watched sat UNGUARDED at
    the top of _background_loop's while body for its first several hours in
    production -- confirmed live 2026-07-27: self._latest_key sat frozen at
    one specific pre-fix computed_at for roughly an hour, through several
    redeploys, with nothing (no in-flight sim, no odds-refresh deferral --
    both bounded at 5 consecutive defers) explaining it. The only remaining
    explanation: an uncaught exception there (only ever exercised against
    mocks in unit tests, never real production data/timing) silently killed
    the entire background thread on every restart. This test proves the
    loop survives and still processes its pending queue when that call
    raises -- it fails against pre-fix code because the loop simply dies
    partway through the first iteration instead of reaching the pop/process
    step below.
    """

    def test_background_loop_survives_board_window_watch_exception(self) -> None:
        service = IntelligenceStateService()
        service._interval_seconds = 0

        payload = {"question": "top edges today", "date": "2026-07-27", "sport": "mlb"}
        normalized = service._normalize_payload(payload)
        queued_key = _payload_key(normalized)

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            persisted_state = {
                "latest_key": None,
                "updated_at": "2026-07-27T20:00:00Z",
                "watched_payloads": {queued_key: normalized},
                "pending_keys": {queued_key: normalized},
                "snapshots": {},
            }
            refresh_state_store.write_json_file(state_path, persisted_state)

            board_state = {
                "ok": True,
                "top_opportunities": [{"name": "Play 1"}],
                "recommendations": [{"name": "Play 1"}],
                "by_sport": {"mlb": [{"name": "Play 1"}]},
                "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "Play 1"}]},
                "analysis": None,
                "portfolio": {},
                "parlays": [],
                "selected_date": "2026-07-27",
                "state_last_updated": "2026-07-27T20:00:00Z",
                "last_updated": "2026-07-27T20:00:00Z",
                "snapshot_generated_at": "2026-07-27T20:00:00Z",
                "candidate_count": 1,
            }

            def fake_write_latest_intelligence_state(state: dict[str, object]) -> dict[str, object]:
                service._stop.set()
                return dict(state)

            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(
                # This fixture's payload/persisted-state dates are all
                # hardcoded to "2026-07-27" -- pin "today" to match (same
                # pattern as this file's other date-fixture tests, e.g.
                # test_background_refresh_recomputes_when_snapshot_fingerprint_matches
                # a few lines up) so _watched_payload_eviction_reason never
                # sees this fixture as stale. Confirmed live 2026-07-28: with
                # real wall-clock time one day past the fixture's date and
                # this left unpinned, the loop evicted the payload as stale
                # on iteration 1, but _sync_persisted_queue_locked re-reads
                # the same never-updated persisted file on iteration 2 and
                # re-queues the identical "stale" entry -- an unconditional
                # evict/re-sync cycle with 0s _interval_seconds that never
                # reaches write_latest_intelligence_state (the call this test
                # relies on to set service._stop), spinning at 100% CPU
                # indefinitely.
                intelligence_state_module, "central_today_iso", return_value="2026-07-27"
            ), patch.object(
                service, "_ensure_default_board_window_watched", side_effect=RuntimeError("simulated production failure")
            ), patch(
                "pipeline.intelligence_state._mlb_sim_subprocess_running", return_value=False
            ), patch(
                "pipeline.intelligence_state._odds_refresh_in_flight", return_value=False
            ):
                # _board_build_deferral_reason (consulted every iteration, see
                # _background_loop) reads REAL ambient machine state -- is an
                # MLB sim subprocess resident, is an odds refresh in flight --
                # by design, since that's exactly what it exists to check in
                # production. Left unmocked, this test's own runtime depends
                # on whatever happens to be running on the box at the moment
                # it executes: confirmed live 2026-07-28 that a real resident
                # sim (from unrelated concurrent activity on the same
                # machine) made _background_loop() defer every iteration with
                # a 0s _interval_seconds, spinning at 100% CPU indefinitely --
                # it never reaches the write_latest_intelligence_state call
                # this test relies on to set service._stop and end the loop.
                # Same isolation principle as test_intelligence.py's setUp
                # ("isolate every test from ambient dev-machine state").
                with patch.object(service, "_compute_board_publication_response", return_value=dict(board_state)) as mocked_compute:
                    with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=fake_write_latest_intelligence_state):
                        service._background_loop()

        mocked_compute.assert_called_once_with(normalized)
        # These two are what this test is actually for: the loop survived the
        # raised _ensure_default_board_window_watched, went on to pop its
        # pending key, and computed and stored a snapshot for it. Against
        # pre-fix code the thread dies before the pop and neither holds.
        self.assertIn(queued_key, service._snapshots)
        # PREMISE OVERTURNED -- this used to assert
        # `assertEqual(service._latest_key, queued_key)`, and had been red on
        # a clean checkout since the sport-scoped promotion guard landed.
        #
        # The fixture payload above carries sport="mlb", and
        # intelligence_state.py now REFUSES to promote a sport-scoped payload
        # to self._latest_key (it prints
        # LATEST_KEY_PROMOTION_SKIPPED_SPORT_SCOPED and leaves it alone).
        # That is deliberate and load-bearing: _latest_key is what every
        # DATELESS read resolves through AND what drives _persist_locked's
        # fallback-free BOARD_SNAPSHOT_PATH write, while a sport-scoped
        # response has its top_opportunities/recommendations filtered to one
        # sport but a candidate_count still reflecting the FULL pool -- so
        # one sport's tab would silently become "the board" with nothing in
        # the snapshot able to detect it. The rule is pinned in its own test,
        # test_background_loop_never_promotes_a_sport_scoped_payload_to_latest_key.
        #
        # So the old assertion was not testing loop survival at all; it was
        # asserting the pre-guard promotion behaviour as a side effect, and
        # it is the ONE line here that a correct source change was always
        # going to break. Kept as an assertion rather than deleted, inverted
        # to the current contract, so this test still fails if promotion ever
        # starts leaking sport-scoped keys back into _latest_key.
        self.assertIsNone(service._latest_key)

    def test_background_loop_records_evaluation_ledger_for_legacy_pending_keys_path(self) -> None:
        # This is the path actually live in production (canonical board
        # state is currently flag-gated off) -- confirmed 2026-08-03 that
        # _compute_board_publication_response (called here, not
        # _compute_response) never itself touched the evaluation ledger,
        # so maybe_record_board_state_to_evaluation_ledger must be called
        # from THIS call site, not only from the canonical
        # _drain_one_watched_board_date path.
        service = IntelligenceStateService()
        service._interval_seconds = 0

        payload = {"question": "top edges today", "date": "2026-07-27", "sport": "mlb"}
        normalized = service._normalize_payload(payload)
        queued_key = _payload_key(normalized)

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_root = Path(tmp_dir)
            state_path = temp_root / "query_state_cache.json"
            board_snapshot_path = temp_root / "board_snapshot.json"
            refresh_state_store.write_json_file(
                state_path,
                {
                    "latest_key": None,
                    "updated_at": "2026-07-27T20:00:00Z",
                    "watched_payloads": {queued_key: normalized},
                    "pending_keys": {queued_key: normalized},
                    "snapshots": {},
                },
            )

            board_state = {
                "ok": True,
                "top_opportunities": [{"name": "Play 1"}],
                "recommendations": [{"name": "Play 1"}],
                "by_sport": {"mlb": [{"name": "Play 1"}]},
                "board_contract": {"schema": "intelligence_board_v1", "cards": [{"name": "Play 1"}]},
                "analysis": None,
                "portfolio": {},
                "parlays": [],
                "selected_date": "2026-07-27",
                "source_fingerprint": "fp-legacy-1",
                "state_last_updated": "2026-07-27T20:00:00Z",
                "last_updated": "2026-07-27T20:00:00Z",
                "snapshot_generated_at": "2026-07-27T20:00:00Z",
                "candidate_count": 1,
            }

            def fake_write_latest_intelligence_state(state: dict[str, object]) -> dict[str, object]:
                service._stop.set()
                return dict(state)

            with patch.object(intelligence_state_module, "STATE_PATH", state_path), patch.object(
                intelligence_state_module, "BOARD_SNAPSHOT_PATH", board_snapshot_path
            ), patch.object(
                intelligence_state_module, "central_today_iso", return_value="2026-07-27"
            ), patch.object(
                service, "_ensure_default_board_window_watched"
            ), patch(
                "pipeline.intelligence_state._mlb_sim_subprocess_running", return_value=False
            ), patch(
                "pipeline.intelligence_state._odds_refresh_in_flight", return_value=False
            ):
                with patch.object(service, "_compute_board_publication_response", return_value=dict(board_state)):
                    with patch("pipeline.intelligence_state.write_latest_intelligence_state", side_effect=fake_write_latest_intelligence_state):
                        with patch.object(intelligence_state_module, "maybe_record_board_state_to_evaluation_ledger") as mocked_record:
                            service._background_loop()

        mocked_record.assert_called_once_with(board_state)
