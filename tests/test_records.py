"""核对演练资料的完整性及关键的输入关系。"""
from hashlib import sha256
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'records'


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.catalog = json.loads((ROOT / 'catalog.json').read_bytes())
        self.records = {}
        for name, expected in self.catalog.items():
            raw = (ROOT / (name + '.jsonl')).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), expected['sha256'])
            rows = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(len(rows), expected['rows'])
            self.assertEqual(len({row['id'] for row in rows}), len(rows))
            self.records[name] = rows

    def test_business_inputs(self):
        d = self.records
        self.assertTrue(any(x.get('supersedes') and x['known'] > x['date'] for x in d['job_checks']))
        self.assertTrue(any(x['offered_on'] is None for x in d['offers']))
        self.assertTrue(any(not x['observed'] for x in d['job_checks']))
        self.assertTrue(any(x['state']=='accepted' and any(y['state']=='candidate' and x['mentor']==y['mentor'] and set(x['days'])&set(y['days']) for y in d['procurement']) for x in d['procurement']))
