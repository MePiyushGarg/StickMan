import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.upload import upload_video


class FakeRequest:
    def next_chunk(self):
        return None, {"id": "video-id"}


class FakeVideos:
    def __init__(self):
        self.insert_args = None

    def insert(self, **kwargs):
        self.insert_args = kwargs
        return FakeRequest()


class FakeYouTube:
    def __init__(self):
        self.video_resource = FakeVideos()

    def videos(self):
        return self.video_resource


class ScheduledUploadTests(unittest.TestCase):
    def test_scheduled_upload_is_private_until_publish_at(self):
        youtube = FakeYouTube()
        publish_at = datetime.now(timezone.utc) + timedelta(hours=12)
        with (
            patch.dict(os.environ, {"ALLOW_PUBLIC_UPLOAD": "true"}),
            patch("src.upload.youtube_client", return_value=youtube),
            patch("src.upload.MediaFileUpload", return_value=object()),
        ):
            upload_video(
                Path("video.mp4"),
                {"title": "Test", "description": "Test video", "tags": []},
                "short",
                "private",
                publish_at=publish_at,
            )

        status = youtube.video_resource.insert_args["body"]["status"]
        self.assertEqual(status["privacyStatus"], "private")
        self.assertEqual(
            status["publishAt"],
            publish_at.isoformat().replace("+00:00", "Z"),
        )

    def test_scheduled_publication_requires_explicit_opt_in(self):
        with (
            patch.dict(os.environ, {"ALLOW_PUBLIC_UPLOAD": "false"}),
            patch("src.upload.youtube_client") as youtube_client,
        ):
            with self.assertRaisesRegex(RuntimeError, "Scheduled public release blocked"):
                upload_video(
                    Path("video.mp4"),
                    {"title": "Test", "description": "Test video", "tags": []},
                    "short",
                    "private",
                    publish_at=datetime.now(timezone.utc) + timedelta(hours=12),
                )
        youtube_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
