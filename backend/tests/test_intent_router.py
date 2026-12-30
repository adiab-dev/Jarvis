import unittest

from intent_router import route_actions


class IntentRouterTests(unittest.TestCase):
    def test_spotify_typos_in_command_and_app_name(self):
        for spelling in ("sppotify", "spootify", "spotiify"):
            with self.subTest(spelling=spelling):
                action = route_actions(f"play Weekend Whip on {spelling}")[0]
                self.assertEqual(action.tool, "spotify_control")
                self.assertEqual(action.arguments["query"], "Weekend Whip")
                self.assertEqual(route_actions(f"open {spelling}")[0].arguments["target"], "spotify")

    def test_typo_in_mixed_commands_and_file_kind(self):
        actions = route_actions("opne discord and plau Weekend Whip on spootify")
        self.assertEqual([a.tool for a in actions], ["launch_app", "spotify_control"])
        self.assertEqual(route_actions(r"create foldeer C:\\Music")[0].tool, "manage_files_and_folders")

    def test_liked_and_web_routes(self):
        self.assertEqual(route_actions("play my liked songs on sppotify")[0].arguments["action"], "liked")
        action = route_actions("search the web for Spootify release notes")[0]
        self.assertEqual(action.tool, "strata_web_search")
        self.assertEqual(action.arguments["query"], "Spootify release notes")

    def test_content_is_preserved(self):
        action = route_actions(r"create file C:\\test.txt with content: open spootify and plau music")[0]
        self.assertEqual(action.arguments["content"], "open spootify and plau music")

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
