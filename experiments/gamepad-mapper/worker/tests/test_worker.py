"""Synthetic inputs only. Never open a controller, uinput, or Luna bus."""
import importlib.util
import io
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch, call

HERE = Path(__file__).resolve().parents[1]
ENTRY = HERE / 'worker.py'
if ENTRY.is_file():
    spec = importlib.util.spec_from_file_location('pad_worker', str(ENTRY))
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
else:
    w = None


def policy(**changes):
    d = dict(returnValue=True, enabled=True, excluded=[])
    d.update(changes)
    return d


class GateTest(unittest.TestCase):
    def test_one_physical_cross_needs_enabled_policy_active_power_stable_foreground(self):
        self.assertTrue(w and hasattr(w, 'authorize'), 'live policy gate is missing')
        reads = []
        def reader(which):
            reads.append(which)
            return {w.FOREGROUND: dict(returnValue=True, appId='test.app'),
                    w.POLICY: policy(),
                    w.POWER: dict(returnValue=True, state='Active')}[which]
        self.assertEqual(w.authorize(reader, (1, 305, 1)), 'OK')
        self.assertEqual(reads, [w.FOREGROUND, w.POLICY, w.POWER, w.FOREGROUND])

    def answer(self, edge=(1,305,1), config=None, power=None, app='test.one', last=None):
        fg = iter([app, app if last is None else last])
        def reader(which):
            if which == w.FOREGROUND:
                a = next(fg)
                return dict(returnValue=True, appId=a) if isinstance(a, str) else a
            if which == w.POWER:
                return dict(returnValue=True,state='Active') if power is None else power
            return policy() if config is None else config
        return w.authorize(reader, edge)

    def test_unknowns_errors_and_wrong_types_are_off(self):
        for cfg in [{}, [], policy(returnValue=1), policy(enabled='true'), policy(excluded='app'),
                    policy(excluded=['bad id']), policy(excluded=[12]), policy(excluded=['a']*257),
                    {'enabled':True,'returnValue':True}, policy(enabled=False)]:
            with self.subTest(cfg=cfg): self.assertIsNone(self.answer(config=cfg))
        for app in [{}, '', '../test', ['test'], {'returnValue':False,'appId':'test'}, 'x'*129]:
            with self.subTest(app=app): self.assertIsNone(self.answer(app=app))
        for p in [{}, {'state':'Active'}, {'state':'Active','returnValue':1},
                  {'returnValue':True,'state':'Screen Off'}, {'state':'active','returnValue':True}]:
            with self.subTest(power=p): self.assertIsNone(self.answer(power=p))

    def test_changed_foreground_or_exclusion_never_authorizes(self):
        self.assertIsNone(self.answer(config=policy(excluded=['test.one'])))
        self.assertIsNone(self.answer(app=w.HOTARU,config=policy(excluded=[w.HOTARU])))
        self.assertEqual(self.answer(app=w.HOTARU,config=policy(excluded=[])), 'OK')
        self.assertIsNone(self.answer(last='test.two'))
        self.assertIsNone(self.answer(last={}))

    def test_bindings_are_bounded_canonical_physical_keys_to_closed_action_set(self):
        actions = ('UP DOWN LEFT RIGHT OK BACK HOME SETTINGS INPUT VOLUP VOLDOWN MUTE CHUP CHDOWN '
                   'PLAYPAUSE PREVIOUS NEXT GUIDE RED GREEN YELLOW BLUE').split() + ['DIGIT%d'%n for n in range(10)]
        self.assertTrue(hasattr(w,'CODES'), 'no output allowlist')
        self.assertEqual(set(w.CODES),set(actions))
        for a in actions:
            self.assertEqual(self.answer((1,304,1),config=policy(bindings={'304':a})),a)
        for b in [{'304':'POWER'}, {'304':'VOICE'}, {'305':'/bin/sh'}, {'304':30}, {'0304':'OK'},
                  {'304':True}, {'0':'UP'}, {'768':'UP'}, {'-1':'UP'}, ['OK'],
                  {str(n):'DOWN' for n in range(1,66)}]:
            with self.subTest(bindings=b): self.assertIsNone(self.answer(config=policy(bindings=b)))
        self.assertEqual(self.answer(config=policy(bindings={'304':'SETTINGS'})),'OK')
        self.assertEqual(self.answer(config=policy(bindings={'305':'RED'})),'RED')
        self.assertIsNone(self.answer((1,304,1)))

    def test_hat_mapping_is_fixed_independent_of_learned_ev_key(self):
        for axis,v,a in [(16,-1,'LEFT'),(16,1,'RIGHT'),(17,-1,'UP'),(17,1,'DOWN')]:
            self.assertEqual(self.answer((3,axis,v),config=policy(bindings={str(axis):'RED'})),a)
        for edge in [(1,305,2),(1,305,0),(3,17,0),(3,16,3),(3,1,1)]:
            self.assertIsNone(self.answer(edge))

class MappingTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(hasattr(w,'Mapper'), 'no frame/edge state machine')
        self.now = 10.0
        self.decide = Mock(return_value='OK'); self.out = []
        self.live = Mock(return_value=True)
        self.m = w.Mapper(self.decide, self.out.append, lambda:self.now, self.live, {306}, {16:1,17:0})

    def frame(self,*edges):
        self.now += .11
        for edge in edges: self.m.feed(self.now,*edge)
        self.m.feed(self.now,0,0,0)

    def test_no_repeat_no_orphan_release_no_cross_app_release(self):
        self.frame((1,305,1)); self.frame((1,305,2)); self.frame((1,305,1))
        self.decide.return_value = None
        self.frame((1,305,0)); self.frame((1,305,1)); self.frame((1,305,2))
        self.decide.return_value = 'RED'
        self.frame((1,305,0)); self.frame((1,305,0)); self.frame((1,305,1))
        self.assertEqual(self.out,['OK','RED']); self.assertEqual(self.decide.call_count,3)

    def test_held_at_attach_and_analog_noise_ignored(self):
        for e in [(1,306,1),(1,306,2),(3,16,1),(3,5,99),(4,4,314),(3,17,8)]: self.frame(e)
        self.assertEqual(self.out,[]); self.assertFalse(self.decide.called)
        self.frame((1,306,0)); self.frame((1,306,1)); self.frame((3,16,-1)); self.frame((3,16,0))
        self.frame((3,16,-1)); self.assertEqual(len(self.out),3)

    def test_dropped_frame_disconnect_and_backlog_do_not_emit(self):
        self.now += .2
        self.m.feed(self.now,1,305,1)
        with self.assertRaises(OSError): self.m.feed(self.now,0,3,0)
        self.assertFalse(self.decide.called)
        self.setUp(); self.live.return_value=False; self.frame((1,305,1)); self.assertFalse(self.out)
        self.setUp(); self.now=20; self.m.feed(10.1,1,305,1); self.m.feed(20,0,0,0)
        self.assertFalse(self.decide.called)

    def test_expiring_authorization_and_future_events_drop(self):
        def slow(edge): self.now += 2; return 'OK'
        self.decide.side_effect=slow; self.frame((1,305,1)); self.assertFalse(self.out)
        self.setUp(); self.m.feed(999,1,305,1); self.m.feed(999,0,0,0)
        self.assertFalse(self.decide.called)

    def test_keys_buffered_during_a_context_check_are_not_replayed(self):
        def checking(edge): self.now += .1; return 'HOME'
        self.decide.side_effect=checking; self.frame((1,305,1)); self.assertEqual(self.out,['HOME'])
        self.m.feed(self.now-.05,1,304,1); self.m.feed(self.now-.05,0,0,0)
        self.assertEqual(self.out,['HOME']); self.assertEqual(self.decide.call_count,1)

    def test_only_one_candidate_per_report(self):
        self.frame((3,17,-1),(1,305,1)); self.assertEqual(len(self.out),1)
        self.assertEqual(self.decide.call_args,call((3,17,-1)))

class LunaTest(unittest.TestCase):
    def setUp(self): self.assertTrue(hasattr(w,'luna'), 'fixed LS2 transport missing')

    def test_only_fixed_reads_sanitized_argv_and_no_shell(self):
        for uri in (w.POLICY,w.POWER,w.FOREGROUND):
            with patch.object(w.subprocess,'Popen') as start, patch.object(w,'bounded_reply',return_value=b'{"returnValue":true}'):
                start.return_value.wait.return_value=0
                self.assertEqual(w.luna(uri),{'returnValue':True})
                argv = start.call_args.args[0]; self.assertEqual(argv,['/usr/bin/luna-send','-n','1',uri,'{}'])
                opts=start.call_args.kwargs
                self.assertFalse(opts.get('shell')); self.assertEqual(opts['cwd'],'/')
                self.assertEqual(opts['stdin'],subprocess.DEVNULL)
                self.assertNotIn('LD_PRELOAD',opts['env']); self.assertTrue(opts['close_fds'])
        with patch.object(w.subprocess,'Popen') as start:
            self.assertIsNone(w.luna('luna://x/y')); start.assert_not_called()

    def test_silent_failure_on_denial_timeout_malformed_or_ambiguous_json(self):
        for payload in (b'[]',b'',b'{}{}',b'{"x":NaN}',b'{"x":1,"x":2}',b'\xff',b'['*1400+b']'*1400):
            with self.subTest(payload=payload[:16]), patch.object(w.subprocess,'Popen') as start, patch.object(w,'bounded_reply',return_value=payload):
                start.return_value.wait.return_value=0
                self.assertIsNone(w.luna(w.POLICY))
        with patch.object(w.subprocess,'Popen') as start, patch.object(w,'bounded_reply',side_effect=TimeoutError()):
            start.return_value.poll.return_value=None
            self.assertIsNone(w.luna(w.POLICY)); start.return_value.kill.assert_called_once()
        with patch.object(w.subprocess,'Popen',side_effect=FileNotFoundError()):
            self.assertIsNone(w.luna(w.POLICY))
        with patch.object(w.subprocess,'Popen') as start, patch.object(w,'bounded_reply',return_value=b'{"returnValue":true}'):
            start.return_value.wait.return_value=1; self.assertIsNone(w.luna(w.POLICY))

    def test_transport_bounds_oversize_and_slow_output_before_parse(self):
        child=Mock(); child.stdout.fileno.return_value=5
        ready=lambda *args: ([5],[],[])
        with self.assertRaises(ValueError): w.bounded_reply(child,1,ready,lambda fd,n:b'x'*n,lambda:0)
        with self.assertRaises(TimeoutError): w.bounded_reply(child,1,lambda *args:([],[],[]),Mock(),lambda:0)
        with self.assertRaises(TimeoutError): w.bounded_reply(child,1,ready,Mock(),lambda:2)

    def test_read_only_bridge_probe_distinguishes_off_from_invalid(self):
        self.assertTrue(hasattr(w,'probe_policy'), 'no read-only bridge probe')
        for cfg, status in [(policy(enabled=False),0),(policy(),0),(dict(returnValue=False),1),
                            (policy(enabled=False,bindings={'304':'POWER'}),1),(None,1)]:
            with self.subTest(cfg=cfg),patch.object(w,'luna',return_value=cfg) as read,patch('sys.stdout',new_callable=io.StringIO) as output,patch.object(w,'open_node') as op:
                self.assertEqual(w.probe_policy(),status);read.assert_called_once_with(w.POLICY)
                self.assertNotIn('POWER',output.getvalue());op.assert_not_called()



