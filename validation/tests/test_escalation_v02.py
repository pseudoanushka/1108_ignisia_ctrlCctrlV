import unittest
from validation.escalation_v02 import Config, State, evaluate


class V02Tests(unittest.TestCase):
    def start(self, **kwargs):
        s = State(Config(**kwargs))
        s.update(1, .05)
        self.assertTrue(s.update(2, .05)['delivered'])
        return s

    def test_peak_tracks_suppressed_climb_and_cooldown_does_not_gate_jump(self):
        s = self.start()
        for h, p in ((3, .08), (4, .11), (5, .14)):
            self.assertFalse(s.update(h, p)['delivered'])
        e = s.update(6, .21)
        self.assertTrue(e['escalation'])
        self.assertTrue(e['cooling'])
        self.assertEqual(e['last_delivery'], 6)
        self.assertEqual(e['nadir'], .21)

    def test_recovery_clears_memory_and_previous_episode_cooldown(self):
        s = self.start(low_bins=1)
        e = s.update(3, .02)
        self.assertTrue(e['score_recovery'])
        self.assertIsNone(e['peak'])
        self.assertIsNone(e['last_delivery'])
        s.update(4, .05)
        self.assertTrue(s.update(5, .05)['delivered'])

    def test_gap_tolerance_and_missing_momentum(self):
        for gap, expected in ((0, False), (1, True)):
            s = State(Config(max_gap=gap))
            s.update(1, .05)
            self.assertEqual(s.update(3, .05)['delivered'], expected)
        s = self.start(max_gap=1)
        self.assertFalse(s.update(4, .20)['escalation'])
        s.update(5, .02)
        s.update(6, None)
        self.assertTrue(s.update(7, .02)['score_recovery'])

    def test_timeout_implicit_and_explicit_match(self):
        a, b = self.start(), self.start()
        for h in range(3, 9):
            e = a.update(h, None)
        self.assertTrue(e['timeout_reset'])
        self.assertFalse(e['score_recovery'])
        self.assertEqual(a.update(9, .05)['active'], b.update(9, .05)['active'])
        self.assertIsNone(b.peak)

    def test_optional_relapse(self):
        for relapse in (False, True):
            s = self.start(relapse=relapse)
            s.update(3, .20)
            s.update(4, .04)
            s.update(5, .06)
            self.assertEqual(s.update(6, .15)['escalation'], relapse)

    def test_input_guards(self):
        s = self.start()
        for h in (2, 1):
            with self.assertRaises(ValueError):
                s.update(h, .05)
        with self.assertRaises(ValueError):
            evaluate({'split': 'external_test', 'predictions': [{}]})


if __name__ == '__main__':
    unittest.main()
