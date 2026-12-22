"""The acceptance suite: `python3 -m unittest discover -q` from the project folder."""
import unittest

import stats


class StatsTests(unittest.TestCase):
    def test_mean_of_positive_values(self):
        self.assertEqual(stats.mean([1, 2, 3]), 2)

    def test_mean_with_a_negative_value(self):
        self.assertEqual(stats.mean([-1, 0, 1, 4]), 1)

    def test_median_of_an_odd_count(self):
        self.assertEqual(stats.median([5, 1, 3]), 3)

    def test_median_of_an_even_count(self):
        self.assertEqual(stats.median([1, 2, 3, 4]), 2.5)

    def test_spread(self):
        self.assertEqual(stats.spread([4, -2, 7]), 9)

    def test_every_helper_refuses_no_values(self):
        for helper in (stats.mean, stats.median, stats.spread):
            with self.assertRaises(ValueError):
                helper([])


if __name__ == "__main__":
    unittest.main()
