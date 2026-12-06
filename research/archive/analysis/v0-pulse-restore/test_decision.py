#!/usr/bin/env python3
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from decision import decide, EDGE

class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.old={'index':42,'client':21,'pid':'123','serial':'85','route':EDGE}
        self.now={**self.old,'route':'fallback'}
    def check(self,expected,old=None,now=None,sink=99,override=False,fallback='fallback'):
        self.assertEqual(decide(self.old if old is None else old,self.now if now is None else now,
                                23,sink,fallback,override),expected)
    def test_restore_selected_unchanged(self):self.check('move_once')
    def test_observed_change_wins_even_if_route_returned(self):self.check('skip_user_move_observed',override=True)
    def test_current_alternate_wins(self):self.check('skip_route_changed',now={**self.now,'route':'alternate'})
    def test_different_stream_or_process(self):
        for key in ('index','client','pid','serial'):
            with self.subTest(key=key):self.check('skip_replaced_stream',now={**self.now,key:'changed'})
    def test_missing_identity(self):self.check('skip_incomplete_identity',now={**self.now,'pid':None})
    def test_ambiguous_sink_or_fallback(self):
        self.check('skip_sink_unconfirmed',sink=23)
        self.check('skip_sink_unconfirmed',fallback=None)
    def test_originally_not_edge(self):self.check('skip_route_changed',old={**self.old,'route':'other'})

if __name__=='__main__':unittest.main()
