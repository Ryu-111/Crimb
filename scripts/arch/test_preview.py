import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import preview


SOURCE_BYTES = b"original-source-video-" + b"S" * 256
FFMPEG_BYTES = b"ffmpeg-preview-output-" + b"P" * 16
WINNER_BYTES = b"winner-preview-written-during-race-" + b"W" * 16


def probe_json(duration):
    return json.dumps(
        {
            "format": {"duration": duration},
            "streams": [
                {
                    "codec_type": "video",
                    "width": 640,
                    "height": 360,
                    "duration": duration,
                    "avg_frame_rate": "30/1",
                    "r_frame_rate": "30/1",
                    "side_data_list": [],
                }
            ],
        }
    ).encode("utf-8")


class PreviewPublishRaceTest(unittest.TestCase):
    def test_publish_race_preserves_winner_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir).resolve()
            source = root / "original.mp4"
            destination = root / "preview.mp4"
            source.write_bytes(SOURCE_BYTES)

            real_replace = os.replace
            real_link = os.link
            race = {"injected": False, "tmp": None}

            def publish_args(args, kwargs):
                src_arg = args[0] if len(args) > 0 else kwargs.get("src")
                dst_arg = args[1] if len(args) > 1 else kwargs.get("dst")
                return src_arg, dst_arg

            def inject_winner(args, kwargs):
                src_arg, dst_arg = publish_args(args, kwargs)
                if dst_arg is None:
                    return
                dst_path = Path(dst_arg)
                if dst_path != destination:
                    return
                dst_path.write_bytes(WINNER_BYTES)
                race["injected"] = True
                race["tmp"] = Path(src_arg)

            def fake_replace(*args, **kwargs):
                inject_winner(args, kwargs)
                return real_replace(*args, **kwargs)

            def fake_link(*args, **kwargs):
                inject_winner(args, kwargs)
                return real_link(*args, **kwargs)

            def fake_check_output(cmd, *args, **kwargs):
                path = Path(cmd[-1])
                content = path.read_bytes()
                if content == SOURCE_BYTES:
                    return probe_json("12.0")
                if content == FFMPEG_BYTES:
                    return probe_json("12.0")
                self.fail(f"unexpected ffprobe input at {path}: {content!r}")

            def fake_check_call(cmd, *args, **kwargs):
                output = Path(cmd[-1])
                self.assertEqual(output.parent, root)
                output.write_bytes(FFMPEG_BYTES)
                return 0

            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    mock.patch.object(
                        preview,
                        "find_binary",
                        side_effect=lambda name: f"/mock/bin/{name}",
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        preview.subprocess,
                        "check_output",
                        side_effect=fake_check_output,
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        preview.subprocess,
                        "check_call",
                        side_effect=fake_check_call,
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        preview.os, "replace", side_effect=fake_replace
                    )
                )
                stack.enter_context(
                    mock.patch.object(preview.os, "link", side_effect=fake_link)
                )
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                return_code = preview.main([str(source)])

            self.assertTrue(race["injected"], "publish race was not triggered")
            self.assertEqual(return_code, 0)
            self.assertEqual(destination.read_bytes(), WINNER_BYTES)
            self.assertEqual(source.read_bytes(), SOURCE_BYTES)
            self.assertEqual(
                sorted(path.name for path in root.iterdir()),
                ["original.mp4", "preview.mp4"],
            )
            self.assertFalse(race["tmp"].exists())


class PreviewDurationValidationTest(unittest.TestCase):
    def test_invalid_source_and_output_durations_fail_without_publishing(self):
        cases = [
            ("source_nan", "nan", "12.0"),
            ("output_nan", "12.0", "nan"),
            ("both_nan", "nan", "nan"),
            ("source_inf", "inf", "12.0"),
            ("output_inf", "12.0", "inf"),
            ("source_neg_inf", "-inf", "12.0"),
            ("output_neg_inf", "12.0", "-inf"),
            ("both_inf", "inf", "inf"),
            ("source_zero", "0", "12.0"),
            ("output_zero", "12.0", "0"),
            ("both_zero", "0", "0"),
            ("source_negative", "-5.0", "12.0"),
            ("output_negative", "12.0", "-5.0"),
            ("both_negative", "-5.0", "-5.0"),
        ]

        for label, source_duration, output_duration in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmpdir:
                root = Path(tmpdir).resolve()
                source = root / "original.mp4"
                destination = root / "preview.mp4"
                source.write_bytes(SOURCE_BYTES)

                def fake_check_output(cmd, *args, **kwargs):
                    path = Path(cmd[-1])
                    content = path.read_bytes()
                    if content == SOURCE_BYTES:
                        return probe_json(source_duration)
                    if content == FFMPEG_BYTES:
                        return probe_json(output_duration)
                    self.fail(f"unexpected ffprobe input at {path}: {content!r}")

                def fake_check_call(cmd, *args, **kwargs):
                    output = Path(cmd[-1])
                    self.assertEqual(output.parent, root)
                    output.write_bytes(FFMPEG_BYTES)
                    return 0

                stderr = io.StringIO()
                with contextlib.ExitStack() as stack:
                    stack.enter_context(
                        mock.patch.object(
                            preview,
                            "find_binary",
                            side_effect=lambda name: f"/mock/bin/{name}",
                        )
                    )
                    stack.enter_context(
                        mock.patch.object(
                            preview.subprocess,
                            "check_output",
                            side_effect=fake_check_output,
                        )
                    )
                    stack.enter_context(
                        mock.patch.object(
                            preview.subprocess,
                            "check_call",
                            side_effect=fake_check_call,
                        )
                    )
                    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                    stack.enter_context(contextlib.redirect_stderr(stderr))
                    return_code = preview.main([str(source)])

                self.assertNotEqual(return_code, 0)
                self.assertTrue(stderr.getvalue().strip())
                self.assertFalse(destination.exists())
                self.assertEqual(source.read_bytes(), SOURCE_BYTES)
                self.assertEqual(
                    sorted(path.name for path in root.iterdir()),
                    ["original.mp4"],
                )


if __name__ == "__main__":
    unittest.main()
