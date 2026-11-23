"""核对分析口径与关键结论，防止记录或脚本改动后结论静默漂移。"""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('analysis', ROOT / 'analysis.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


class ScopeTests(unittest.TestCase):
    def test_snapshot_covers_every_window(self):
        for r in A.ROWS:
            self.assertLessEqual(r['window_end'], A.AS_OF[r['cohort']],
                                 '%s 的观察窗晚于本队列快照' % r['person'])

    def test_cohort8_is_not_visible_at_cutoff(self):
        self.assertGreater(A.AS_OF[8], A.CUTOFF)
        self.assertLessEqual(A.AS_OF[7], A.CUTOFF)
        # 队列 9 的供给在采购日可见，队列 8 的不可见
        self.assertLessEqual(A.SUPPLY_KNOWN[(9, 'east', 'coach')], A.CUTOFF)
        self.assertGreater(A.SUPPLY_KNOWN[(8, 'east', 'coach')], A.CUTOFF)


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.rows7 = [r for r in A.ROWS if r['cohort'] <= 7]

    def test_everyone_classified(self):
        self.assertEqual(len(A.ROWS), len(A.APPS))
        cats = {r['cat'] for r in A.ROWS}
        self.assertTrue(cats <= {'event', 'pre', 'other_role', 'late', 'lost',
                                 'lost_other_role', 'no_record', 'within_window',
                                 'observed_none'})

    def test_unknown_not_counted_as_non_transfer(self):
        ev, vn, _ = A.valid_rate(self.rows7)
        self.assertEqual(vn, sum(r['cat'] in A.VALID for r in self.rows7))
        self.assertLess(vn, len(self.rows7))

    def test_pre_all_before_training(self):
        for r in A.ROWS:
            if r['cat'] == 'pre':
                self.assertIsNotNone(r['start'])
                self.assertLess(r['pre']['date'], r['start'])

    def test_observation_window_respected(self):
        for r in A.ROWS:
            if r['cat'] == 'event':
                self.assertGreaterEqual(r['event']['date'], r['t0'])
                self.assertLessEqual(r['event']['date'], r['window_end'])


class IdentificationTests(unittest.TestCase):
    def test_slot_attributes_are_constant(self):
        for i in range(45):
            group = [A.APPS[p] for p in A.APPS if p.endswith('-%02d' % i)]
            for key in ('goal', 'prior_role', 'eligible'):
                self.assertEqual(len({g[key] for g in group}), 1,
                                 '位次 %02d 的 %s 不唯一' % (i, key))

    def test_most_treatment_varying_slots_have_identical_outcome(self):
        varying = A.varying_slots()
        self.assertEqual(len(varying), 9)
        changed = [v for v in varying if len(v[2]) > 1]
        self.assertEqual(len(changed), 2)
        # 两个变化位次分别是 P6-08 改正与“未参加者无开课日”的口径差
        self.assertEqual({v[0] for v in changed}, {8, 9})

    def test_slot_matched_block_rates_agree(self):
        ins, outs = {}, {}
        import collections
        ins = collections.defaultdict(list)
        outs = collections.defaultdict(list)
        for c, p, reg, role, cut, a, b in A.straddling_blocks():
            for o in a:
                ins[o['person'].split('-')[1]].append(A.BY_PERSON[o['person']])
            for o in b:
                outs[o['person'].split('-')[1]].append(A.BY_PERSON[o['person']])
        for slot in sorted(set(ins) & set(outs)):
            ei, ni, _ = A.valid_rate(ins[slot])
            eo, no, _ = A.valid_rate(outs[slot])
            if ni and no:
                self.assertAlmostEqual(ei / ni, eo / no,
                                       msg='位次 %s 两侧转岗率不同' % slot)

    def test_combination_effects_are_not_supported(self):
        rows7 = [r for r in A.ROWS if r['cohort'] <= 7 and r['eligible']]
        combo = [r for r in rows7 if set(r['completed']) == {'coach', 'operator'}]
        matched = [r for r in combo if r['cat'] == 'event'
                   and r['event']['job'] in ('coach', 'operator')]
        # 大多数“转岗”落在没上过的 placement 岗位
        self.assertGreater(sum(r['cat'] == 'event' and r['event']['job'] == 'placement'
                               for r in combo),
                           len(matched))


class CorrectionTests(unittest.TestCase):
    def test_p6_08_correction_is_available_before_cutoff(self):
        sup = [j for j in A.CHECKS['P6-08'] if j.get('supersedes')]
        self.assertEqual(len(sup), 1)
        self.assertLessEqual(sup[0]['known'], A.CUTOFF)

    def test_p6_08_reclassified(self):
        self.assertEqual(A.classify('P6-08', as_of=668)['cat'], 'event')
        self.assertEqual(A.classify('P6-08', as_of=A.CUTOFF)['cat'], 'pre')
        self.assertEqual(A.BY_PERSON['P6-08']['cat'], 'pre')

    def test_correction_changes_placement_attribution(self):
        before = [r for r in (A.classify(p, corrected=False) for p in sorted(A.APPS))
                  if r['cohort'] <= 7 and r['eligible']
                  and set(r['completed']) == {'coach', 'operator'}]
        after = [r for r in A.ROWS if r['cohort'] <= 7 and r['eligible']
                 and set(r['completed']) == {'coach', 'operator'}]
        place_before = sum(1 for r in before
                           if r['cat'] == 'event' and r['event']['job'] == 'placement')
        place_after = sum(1 for r in after
                          if r['cat'] == 'event' and r['event']['job'] == 'placement')
        self.assertEqual(place_before - place_after, 1)


class ProcurementTests(unittest.TestCase):
    def test_mentor_conflicts(self):
        c = A.mentor_conflicts()
        self.assertEqual(set(c['K1']), {'K2'})
        self.assertEqual(set(c['K3']), {'K4'})

    def test_candidate_bounds_exclude_unknown(self):
        new, carry, recent, unknown, resit = A.projection_cells()
        bounds = A.candidate_bounds()
        for k in A.PROCUREMENT:
            b = bounds[k['id']]
            self.assertEqual(b['lo'], b['new'] + b['carry_recent'])
            self.assertEqual(b['hi'], b['new'] + b['carry'])
            self.assertEqual(b['hi'] - b['lo'], b['carry'] - b['carry_recent'])
            self.assertEqual(b['unknown'], unknown[(k['region'], k['program'])])
        # 未知人数与“合格且未有有效结果”的人数一致，没有被算进候选区间
        all_unknown = sum(1 for r in A.ROWS if r['eligible'] and r['cohort'] <= 7
                          and r['cat'] in ('lost', 'lost_other_role', 'no_record'))
        self.assertEqual(sum(unknown.values()), all_unknown)

    def test_recommended_set_has_no_conflict(self):
        _, _, dec = A.decisions()
        self.assertIn(dec['K3']['action'], {'fulfil_min'})
        self.assertIn(dec['K2']['action'], {'buy_min_conditional'})
        self.assertEqual(dec['K1']['action'], 'drop')
        self.assertEqual(dec['K4']['action'], 'defer')
        # K2 与 K3 不同导师，可并行
        self.assertNotIn('K3', A.mentor_conflicts().get('K2', []))

    def test_supply_does_not_explain_allocation(self):
        import statistics
        xs, ys = [], []
        for c in range(1, 8):
            for reg in ('east', 'central', 'west'):
                for g in A.ROLES:
                    cell = [r for r in A.ROWS if r['cohort'] == c and r['region'] == reg
                            and r['goal'] == g and r['eligible']]
                    if not cell:
                        continue
                    xs.append(A.POSITIONS[(c, reg, g)])
                    ys.append(sum(bool(r['offered']) for r in cell) / len(cell))
        self.assertLess(abs(statistics.correlation(xs, ys)), 0.3)


if __name__ == '__main__':
    unittest.main()
