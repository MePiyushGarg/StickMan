import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.render import render_video


class PreviewRenderTests(unittest.TestCase):
    def test_preview_renders_only_two_scenes_at_quick_settings(self):
        with tempfile.TemporaryDirectory() as output_dir:
            root = Path(output_dir)
            calls = []

            def fake_run(command, check, env=None):
                calls.append(command)
                if command[0] == "blender":
                    story_path = Path(command[command.index("--") + 1])
                    preview = json.loads(story_path.read_text(encoding="utf-8"))
                    self.assertEqual(len(preview["scenes"]), 2)
                    self.assertEqual(
                        [scene["duration"] for scene in preview["scenes"]],
                        [3, 3],
                    )
                    self.assertEqual(env["VIDEO_WIDTH"], "360")
                    self.assertEqual(env["VIDEO_HEIGHT"], "640")
                    self.assertEqual(env["FPS"], "8")
                else:
                    self.assertEqual(
                        command[command.index("-framerate") + 1],
                        "8",
                    )
                    Path(command[-1]).write_bytes(b"x" * 100_001)

            story = {
                "title": "preview test",
                "scenes": [{"duration": 20} for _ in range(5)],
            }
            with (
                patch("src.render.ROOT", root),
                patch("src.render.subprocess.run", side_effect=fake_run),
            ):
                result = render_video(story, "short", preview=True)
                saved_story = json.loads(
                    (root / "output" / "short_story.json").read_text(encoding="utf-8")
                )

            self.assertEqual(len(calls), 2)
            self.assertEqual(len(saved_story["scenes"]), 5)
            self.assertEqual(result.name, "short_preview_test.mp4")


if __name__ == "__main__":
    unittest.main()
