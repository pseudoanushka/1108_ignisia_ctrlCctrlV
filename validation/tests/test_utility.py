import unittest

from validation.utility import normalized_utility, prediction_utility


class UtilityTests(unittest.TestCase):
    def test_inaction_is_zero_normalized(self):
        labels = [0] * 20 + [1] * 4
        result = normalized_utility([(labels, [0] * len(labels))])
        self.assertEqual(result["observed_utility"], result["inaction_utility"])
        self.assertEqual(result["normalized_utility"], 0.0)

    def test_best_window_scores_above_late_prediction(self):
        labels = [0] * 20 + [1] * 4
        best = [0] * len(labels)
        for index in range(14, 21):
            best[index] = 1
        late = [0] * len(labels); late[23] = 1
        self.assertGreater(prediction_utility(labels, best), prediction_utility(labels, late))

    def test_nonseptic_false_alarm_is_penalized(self):
        labels = [0] * 8
        self.assertLess(prediction_utility(labels, [0, 0, 1, 0, 0, 0, 0, 0]), 0)

    def test_invalid_binary_values_rejected(self):
        with self.assertRaises(ValueError):
            prediction_utility([0, 2], [0, 0])


if __name__ == "__main__":
    unittest.main()
