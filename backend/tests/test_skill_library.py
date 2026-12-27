import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import skill_library as library


def encoded(name, content):
    return {"name": name, "data": base64.b64encode(content.encode()).decode()}


class SkillLibraryTests(unittest.TestCase):
    def test_import_and_read_resources(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(library, "DATA", Path(tmp)), \
                patch.object(library, "ROOT", Path(tmp)), patch.object(Path, "home", return_value=Path(tmp)):
            skills = library.import_skill([
                encoded("example/SKILL.md", "---\nname: example\ndescription: Example tasks\n---\nFollow the guide."),
                encoded("example/references/guide.md", "A guide"),
            ])
            self.assertEqual(skills[0]["name"], "example")
            self.assertEqual(library.read_skill_resource(skills[0]["id"], "references/guide.md"), "A guide")
            self.assertIn("not found", library.read_skill_resource(skills[0]["id"], "../outside"))

    def test_attachment_text(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(library, "DATA", Path(tmp)):
            file = encoded("notes.txt", "Hello world")
            attachment = library.save_attachment(file["name"], "text/plain", file["data"])
            content, image = library.attachment_content(attachment["id"])
            self.assertIn("Hello world", content)
            self.assertIsNone(image)

    def test_reject_incomplete_skill(self):
        with self.assertRaises(ValueError):
            library.import_skill([encoded("README.md", "No skill")])


if __name__ == "__main__":
    unittest.main()
