from pathlib import Path
from runpy import run_path
import unittest

DIAG = run_path(str(Path(__file__).with_name('diagnose_writes.py')))['diagnose']
HEADER = 'block,write_start_mono_ns,write_end_mono_ns,write_result,source_frame'


def fixture():
    rows = [f'{i},{1000 + i * 100},{1010 + i * 100},334,{i * 512}' for i in range(10)]
    return HEADER + '\n' + '\n'.join(rows) + '\n# end,rows=10,truncated=0,clock_error=0,source_markers=1\n'


class TraceDiagnostic(unittest.TestCase):
    def test_complete_fixture_disagrees_only_if_parser_failed(self):
        self.assertEqual(DIAG(fixture())['stage'], 'validator_disagreement')

    def test_source_jump_has_aggregate_reason(self):
        changed = fixture().replace('6,1600,1610,334,3072', '6,1600,1610,334,3584')
        row = DIAG(changed)
        self.assertEqual(row['stage'], 'labeled_source_step')
        self.assertEqual(row['source_delta_frames'], 1024)

    def test_size_and_footer_are_distinct(self):
        self.assertEqual(DIAG(fixture().replace(',334,3072', ',398,3072'))['stage'], 'write_size')
        self.assertEqual(DIAG(fixture().replace('truncated=0', 'truncated=1'))['stage'], 'trace_truncated')


if __name__ == '__main__':
    unittest.main()
