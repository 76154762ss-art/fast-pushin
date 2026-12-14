import unittest

from fast_pushin.cli import build_filter, cover_size, parse_size, progress_expr


class TestFastPushin(unittest.TestCase):
    def test_cover_size_keeps_aspect_and_covers_zoomed_output(self):
        w, h = cover_size(4000, 3000, 1080, 1920, 1.5)
        self.assertGreaterEqual(w, 1080 * 1.5)
        self.assertGreaterEqual(h, 1920 * 1.5)
        self.assertEqual(w % 2, 0)
        self.assertEqual(h % 2, 0)
        self.assertAlmostEqual(w / h, 4 / 3, delta=0.01)

    def test_zoom_must_exceed_one(self):
        with self.assertRaises(ValueError):
            cover_size(100, 100, 100, 100, 1.0)

    def test_progress_endpoints_and_reverse(self):
        self.assertEqual(progress_expr(90, "linear", False), "(n/89)")
        self.assertTrue(progress_expr(90, "linear", True).startswith("(1-"))
        with self.assertRaises(ValueError):
            progress_expr(1, "linear", False)

    def test_filter_animates_scale_not_crop_size(self):
        # FFmpeg evaluates crop width/height only once, so the animation
        # must live in scale's eval=frame or the clip is a still frame.
        f = build_filter(4000, 3000, 1080, 1920, zoom=1.5, frames=90)
        self.assertNotIn("zoompan", f)
        self.assertIn("eval=frame", f)
        self.assertIn("crop=w=1080:h=1920", f)

    def test_filter_rejects_bad_focus(self):
        with self.assertRaises(ValueError):
            build_filter(1000, 1000, focus_x=1.5)

    def test_parse_size(self):
        self.assertEqual(parse_size("1080x1920"), (1080, 1920))
        with self.assertRaises(Exception):
            parse_size("1079x1920")


if __name__ == "__main__":
    unittest.main()
