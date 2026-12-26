"""Check production media boundaries with local FFmpeg patterns only."""
import shutil
import sqlite3
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from server import pack_render


@skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class MediaQuality(TestCase):
    model = ("fixture", {"base_url": "unused"}, "fixture")

    def pattern(self, source, video=False):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ("pattern.mp4" if video else "pattern.png")
            output = ["-an", "-c:v", "libx264", "-preset", "veryfast"] if video else ["-frames:v", "1"]
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, *output, path], check=True)
            return path.read_bytes()

    def image(self, raw):
        with patch.object(pack_render, "generate", return_value=raw):
            return pack_render.render({"kind": "pack_image"}, {}, {}, self.model)[0]

    def video(self, source=None, error=None):
        raw = self.pattern(source, video=True) if source else None
        self.store = sqlite3.connect(":memory:")
        self.addCleanup(self.store.close)
        self.store.execute("CREATE TABLE pack_versions (id TEXT PRIMARY KEY, extra TEXT)")
        self.store.execute("INSERT INTO pack_versions VALUES (?,?)", ("clip", '{"handle":{"id":"offline"}}'))
        with (
            patch.object(pack_render, "db", return_value=self.store),
            patch.object(pack_render.remake_models, "video_result", return_value=raw, side_effect=error),
        ):
            return pack_render.render({"kind": "pack_motion", "id": "clip"}, {
                "photo": "photo", "parent": "", "size": "720p", "prompt": "测试",
                "resume_handle": {"id": "offline"},
            }, {"photo": ""}, self.model)

    def saved_job(self):
        return self.store.execute("SELECT json_extract(extra,'$.handle.id') FROM pack_versions").fetchone()[0]

    def test_no_upscaling_cropping_or_empty_stills(self):
        for pattern, reason in (
            ("testsrc2=s=32x24", "原始尺寸"),
            ("testsrc2=s=1440x1440", "3:4"),
            ("color=red:s=1080x1440", "纯色"),
            ("testsrc=s=1080x1440,format=rgba,colorchannelmixer=aa=0", "透明"),
        ):
            with self.subTest(pattern=pattern), self.assertRaisesRegex(ValueError, reason):
                self.image(self.pattern(pattern))
        image = self.pattern("smptebars=s=1080x1440")
        self.assertEqual(self.image(image), image)

    def test_motion_rejects_wrong_shape_blank_and_frozen(self):
        for source, reason in (
            ("testsrc2=s=720x960:r=24:d=2", "未达到"),
            ("testsrc2=s=360x480:r=24:d=3", "原始尺寸"),
            ("testsrc2=s=1280x960:r=24:d=3", "3:4"),
            ("color=red:s=720x960:r=24:d=3", "纯色"),
            ("smptebars=s=720x960:r=24:d=3", "静止"),
        ):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, reason):
                    self.video(source)
                self.assertIsNone(self.saved_job())

    def test_only_unfinished_jobs_can_resume(self):
        with self.assertRaisesRegex(ValueError, "处理中"):
            self.video(error=ValueError("处理中"))
        self.assertEqual(self.saved_job(), "offline")
        with self.assertRaisesRegex(ValueError, "已过期"):
            self.video(error=pack_render.remake_models.RemoteFailed("已过期"))
        self.assertIsNone(self.saved_job())

    def test_small_late_change_and_codec_rounding_are_allowed(self):
        # A small light turns on shortly before the end. A check sampling only
        # the start and midpoint would wrongly reject this shot.
        data, info = self.video("smptebars=s=832x1104:r=24:d=3,"
                                "drawbox=x=120:y=120:w=40:h=40:c=white:t=fill:enable='gte(t,2.7)'")
        self.assertEqual(data[4:8], b"ftyp")
        self.assertEqual((info["width"], info["height"], info["fps"], info["duration"]), (720, 960, 24, 3))
