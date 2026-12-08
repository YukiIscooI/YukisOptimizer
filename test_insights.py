import unittest
from unittest.mock import patch

import optimizer_insights as insights
from ui_effects import ease_out, mix, ripple_segments, rounded_points


class InsightTests(unittest.TestCase):
    def snapshot(self, **changes):
        result = {"time": "2026-01-01T00:00:00+00:00", "host": "fixture", "os": "Linux",
                  "volume": "/", "memory_total": 1000, "disk_total": 10000,
                  "disk_free": 2000, "cpu_percent": 50.0, "memory_used_percent": 60.0}
        return {**result, **changes}

    def test_catalog_unique_and_documented(self):
        rows = insights.catalog_rows()
        self.assertGreaterEqual(len(rows), 30)
        self.assertEqual(len(rows), len({x["name"] for x in rows}))
        self.assertTrue(all(x["workspace"] and x["effect"] and x["description"] for x in rows))

    def test_comparison_measured_changes(self):
        report = insights.compare_snapshots(self.snapshot(), self.snapshot(cpu_percent=30.0, disk_free=3000))
        self.assertIn("-20.0 percentage points", report)
        self.assertIn("+1000.0 B", report)
        self.assertIn("not a controlled benchmark", report)

    def test_comparison_missing_cpu(self):
        report = insights.compare_snapshots(self.snapshot(cpu_percent=None), self.snapshot())
        self.assertIn("no comparable samples", report)

    def test_cross_host_comparison_rejected(self):
        with self.assertRaises(ValueError):
            insights.compare_snapshots(self.snapshot(), self.snapshot(host="other"))

    def test_health_guidance_low_disk(self):
        self.assertIn("Low free space", insights.recommendations(self.snapshot(disk_free=10)))

    def test_health_guidance_cpu_memory(self):
        result = insights.recommendations(self.snapshot(cpu_percent=95, memory_used_percent=95))
        self.assertIn("CPU pressure", result)
        self.assertIn("Memory pressure", result)

    def test_no_pressure_not_performance_promise(self):
        self.assertIn("No threshold pressure", insights.recommendations(self.snapshot()))

    def test_file_type_aggregation(self):
        rows = insights.extension_summary([{"path": "/a.TXT", "size": 3},
                                          {"path": "/b.txt", "size": 5}, {"path": "/README", "size": 1}])
        self.assertEqual(rows[0], {"extension": ".txt", "count": 2, "size": 8})
        self.assertEqual(rows[1]["extension"], "(no extension)")

    def test_snapshot_sampling(self):
        metrics = {"cpu_percent": 25, "memory_total": 100, "memory_available": 40,
                   "disk_total": 1000, "disk_free": 200}
        with patch.object(insights.tools.MetricSampler, "sample", return_value=metrics), \
                patch.object(insights.time, "sleep"):
            result = insights.take_snapshot()
        self.assertEqual(result["memory_used_percent"], 60)
        self.assertEqual(result["schema"], 1)
        self.assertIn("time", result)


class EffectTests(unittest.TestCase):
    def test_color_mix_clamped(self):
        self.assertEqual(mix("#000000", "#ffffff", -1), "#000000")
        self.assertEqual(mix("#000000", "#ffffff", 2), "#ffffff")
        self.assertEqual(mix("#000000", "#ffffff", 0.5), "#808080")

    def test_easing_bounded(self):
        self.assertEqual(ease_out(-1), 0)
        self.assertEqual(ease_out(2), 1)
        self.assertGreater(ease_out(0.5), 0.5)

    def test_ripple_clipped(self):
        spans = ripple_segments(170, 42, 0, 0, 500)
        self.assertTrue(spans)
        for left, row, right, row2 in spans:
            self.assertGreaterEqual(left, 2)
            self.assertLessEqual(right, 168)
            self.assertGreaterEqual(row, 2)
            self.assertLessEqual(row, 40)
            self.assertEqual(row, row2)

    def test_ripple_zero_and_tiny_window(self):
        self.assertEqual(ripple_segments(170, 42, 10, 10, 0), [])
        self.assertEqual(ripple_segments(1, 1, 0, 0, 100), [])

    def test_rounded_coordinates_bounded(self):
        points = rounded_points(0, 0, 20, 10, 100)
        self.assertTrue(all(0 <= x <= 20 for x in points[::2]))
        self.assertTrue(all(0 <= y <= 10 for y in points[1::2]))


if __name__ == "__main__":
    unittest.main()
