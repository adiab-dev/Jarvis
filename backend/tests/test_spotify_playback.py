import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import spotify_desktop as spotify


class SpotifyPlaybackTests(unittest.TestCase):
    def test_progress_confirms_without_playing_label(self):
        with patch.object(spotify, "_mouse_move"), patch.object(spotify.time, "sleep"), \
             patch.object(spotify, "_single_click", return_value=True), \
             patch.object(spotify, "_cdp_eval", side_effect=[
                 {"track": "Weekend Whip", "songTimeStamp": 1}, {"pause": False},
                 {"track": "Weekend Whip", "songTimeStamp": 2},
             ]):
            played, _, _ = spotify._click_and_verify(None, 1, 1106, 195)
        self.assertTrue(played)

    def test_pause_icon_confirms_without_player_label(self):
        with patch.object(spotify, "_mouse_move"), patch.object(spotify.time, "sleep"), \
             patch.object(spotify, "_single_click", return_value=True), \
             patch.object(spotify, "_cdp_eval", side_effect=[{"playing": None}, {"pause": True}]):
            played, _, _ = spotify._click_and_verify(None, 1, 1106, 195)
        self.assertTrue(played)

    def test_progress_requires_same_track(self):
        self.assertFalse(spotify._playback_progressed(
            {"track": "A", "songTimeStamp": 1}, {"track": "B", "songTimeStamp": 2}))

    def test_slow_playback_is_clicked_once(self):
        with patch.object(spotify, "_mouse_move"), patch.object(spotify.time, "sleep"), \
             patch.object(spotify, "_single_click") as click, \
             patch.object(spotify, "_cdp_eval", side_effect=[
                 {"playing": False}, {"playing": False}, {"playing": True, "track": "Weekend Whip"}
             ]):
            played, status, _ = spotify._click_and_verify(None, 1, 1106, 183)
        self.assertTrue(played)
        self.assertEqual(status["track"], "Weekend Whip")
        click.assert_called_once_with(None, 3, 1106, 183)

    def test_unconfirmed_playback_does_not_toggle_again(self):
        with patch.object(spotify, "_mouse_move"), patch.object(spotify.time, "sleep"), \
             patch.object(spotify, "_single_click") as click, \
             patch.object(spotify, "_cdp_eval", return_value={"playing": None}):
            played, _, _ = spotify._click_and_verify(None, 1, 1106, 183)
        self.assertFalse(played)
        click.assert_called_once()

    def test_playlist_waits_without_reclicking(self):
        with patch.object(spotify, "_mouse_move"), patch.object(spotify.time, "sleep"), \
             patch.object(spotify, "_single_click") as click, \
             patch.object(spotify, "_cdp_eval", side_effect=[
                 {"ok": True, "ariaLabel": "Play"}, {"ok": True, "ariaLabel": "Pause"}
             ]):
            played, _, _ = spotify._click_playlist_and_verify(None, 1, 100, 200)
        self.assertTrue(played)
        click.assert_called_once()
