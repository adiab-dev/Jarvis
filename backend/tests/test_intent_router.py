import unittest

from intent_router import route_actions


class IntentRouterTests(unittest.TestCase):
    def test_mixed_launch_and_spotify(self):
        actions = route_actions("open discord and steam and play savage love on spotify")
        self.assertIsNotNone(actions)
        self.assertEqual([a.tool for a in actions], ["launch_app", "spotify_control"])
        self.assertEqual(actions[0].arguments["target"], "discord and steam")
        self.assertEqual(actions[1].arguments, {"action": "search_play", "query": "savage love"})

    def test_reverse_order(self):
        actions = route_actions("play Love and Happiness on Spotify then open Steam")
        self.assertEqual([a.tool for a in actions], ["spotify_control", "launch_app"])
        self.assertEqual(actions[0].arguments["query"], "Love and Happiness")

    def test_single_action_and_app_list(self):
        self.assertEqual(len(route_actions("open steam and epic games")), 1)
        self.assertEqual(len(route_actions("pause on spotify")), 1)

    def test_file_content_is_not_a_command(self):
        actions = route_actions(r"create file C:\\test.txt with content: open steam and play music on spotify")
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].arguments["content"], "open steam and play music on spotify")

    def test_unmatched_clause_falls_back(self):
        self.assertIsNone(route_actions("open steam and play a song"))


if __name__ == "__main__":
    unittest.main()
