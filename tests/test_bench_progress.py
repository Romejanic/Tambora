"""The preview and the Classroom milestone cannot substitute for the F12 speed goal."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.bench.watch import CLASSROOM_SETTINGS, final_progress, light_search


class Progress(unittest.TestCase):
    log = 'Tambora: classroom/interior frame 1: 1 mesh; sync 0.46 s, render 1.40 s, 300 samples\n'

    def test_milestone(self):
        m = final_progress('classroom', CLASSROOM_SETTINGS, self.log, 2.9, 6.4)
        self.assertTrue(m['milestone_met'])
        self.assertFalse(m['goal_met'])
        self.assertEqual(m['other_seconds'], 1.04)

    def test_search_protects_both_errors_and_samples(self):
        result = dict(scene='classroom', width=1920, height=1080, samples=300, cycles_seconds=[7, 6],
                      tambora_seconds=[10, 8], error_vs_cycles=dict(rmse=.04, mae=.03))
        trials = ''.join(f'LIGHT TRIAL {k}\n{self.log}LIGHT TIME {k} {t}\n'
                         for k, t in [(4, 7), (2, 5), (1, 4)])
        errors = [dict(rmse=.04, mae=.029), dict(rmse=.041, mae=.029), dict(rmse=.039, mae=.031)]
        with patch('tools.bench.watch.compare', side_effect=errors):
            search = light_search(result, trials, Path(), None, [4, 2, 1])
        self.assertEqual(search['recommended_light_candidates'], 4)
        self.assertEqual(result['tambora_seconds'], [10, 8])
        with self.assertRaises(ValueError):
            light_search(result, trials.replace('300 samples', '1 samples'), Path(), None, [4, 2, 1])

    def test_reject_shortcuts(self):
        for log in ('', self.log.replace('300 samples', '2 samples')):
            with self.assertRaises(ValueError):
                final_progress('classroom', CLASSROOM_SETTINGS, log, .04, 6.4)
        with self.assertRaises(ValueError):
            final_progress('classroom', (960, 540, 300), self.log, .04, 6.4)


if __name__ == '__main__':
    unittest.main()
