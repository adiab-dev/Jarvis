import unittest
from unittest.mock import MagicMock, patch

import model_manager as models


class ModelManagerTests(unittest.TestCase):
    def setUp(self):
        models._loading = False
        models._unloading = False
        models._error = None
        models._last_activity = None
        models._active = 0
        models._inactivity_unloaded = False

    def test_reports_strata_loaded_and_unloaded(self):
        response = MagicMock()
        with patch.object(models.requests, "get", return_value=response):
            response.json.return_value = {"service": "strata", "loaded": False}
            self.assertEqual(models.model_status()["state"], "unloaded")
            response.json.return_value = {"service": "strata", "loaded": True}
            self.assertEqual(models.model_status()["state"], "loaded")

    def test_load_is_explicit_and_not_duplicated(self):
        with patch.object(models, "model_status", return_value={"state": "unloaded"}), \
             patch.object(models.threading, "Thread") as thread:
            self.assertEqual(models.start_loading()["state"], "loading")
            self.assertEqual(models.start_loading()["state"], "loading")
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()

    def test_failed_load_can_be_retried(self):
        models._loading = True
        with patch.object(models.requests, "post", side_effect=models.requests.ConnectionError("offline")):
            models._load()
        self.assertFalse(models._loading)
        self.assertIn("offline", models._error)

    def test_idle_unloads_only_after_five_minutes(self):
        models._last_activity = 100
        with patch.object(models.time, "monotonic", return_value=399), patch.object(models.requests, "post") as post:
            models.check_inactivity()
            post.assert_not_called()
        with patch.object(models.time, "monotonic", return_value=400), patch.object(models.requests, "post") as post:
            models.check_inactivity()
            self.assertTrue(post.call_args.args[0].endswith("/v1/unload"))
        self.assertTrue(models._inactivity_unloaded)
        self.assertIsNone(models._last_activity)

    def test_active_inference_prevents_unload(self):
        models._last_activity = 1
        with patch.object(models.time, "monotonic", return_value=1000), patch.object(models.requests, "post") as post:
            with models.model_activity():
                models.check_inactivity()
            post.assert_not_called()
        self.assertEqual(models._last_activity, 1000)

    def test_inactivity_reason_is_reported(self):
        models._inactivity_unloaded = True
        with patch.object(models.requests, "get") as get:
            get.return_value.json.return_value = {"service": "strata", "loaded": False}
            self.assertEqual(models.model_status(), {"state": "unloaded", "reason": "inactivity"})
