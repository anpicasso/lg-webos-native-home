import unittest
from unittest.mock import patch
import native_home as n
from test_runtime import FakeOps


class PolicyReadiness(unittest.TestCase):
    def test_partial_success_waits_for_one_boolean_home_entry(self):
        o = object.__new__(n.LinuxOps)
        home = {'id': n.HOME, 'isEnabled': False}
        samples = iter([None, [], [dict(home, isEnabled=0)], [home, home], [home]])
        seen = []
        def luna(method, payload, timeout):
            if 'preloadmanager' not in method:
                return {'returnValue': True, 'appId': ''}
            apps = next(samples)
            seen.append(apps)
            return {'returnValue': True, 'applications': apps}
        with patch.object(o, 'luna', side_effect=luna), patch.object(n.os.path, 'lexists', return_value=False), patch.object(n.time, 'sleep'):
            o.wait_ready(8)
        self.assertEqual(len(seen), 5, 'a successful but incomplete policy is not ready')

    def test_no_permanent_disable_when_first_policy_read_fails_before_any_write(self):
        o = FakeOps()
        with patch.object(o, 'preload', side_effect=ValueError('Invalid Home preload response')):
            with self.assertRaises(ValueError):
                n.Controller(o).apply()
        self.assertFalse(o.disabled)
        self.assertEqual(o.events, [])

    @staticmethod
    def interrupted_bind(original=True):
        o = FakeOps(enabled=False)
        # The bind took effect after its intent was saved, but before mountId readback.
        first = o.manifest[0]
        source = o.files[first['source']]
        entry = {**first, 'state': 'bind', 'bootId': o.boot_id,
                 'sourceDev': source['dev'], 'sourceIno': source['ino']}
        o.journal = dict(version=1, owner=n.OWNER, mounts=[entry],
                         action='bind', actionTarget=entry['target'],
                         preload=dict(original=original, pending=True, bootId=o.boot_id))
        o.bind(entry)
        o.events.clear()
        return o

    def test_failed_read_recovers_interrupted_bind_before_restoring_policy(self):
        for original in (True, False):
            with self.subTest(original=original):
                o = self.interrupted_bind(original)
                target = o.live[0]['target']
                with patch.object(o, 'preload', side_effect=[ValueError('policy unavailable'), original]):
                    with self.assertRaisesRegex(ValueError, 'policy unavailable'):
                        n.Controller(o).apply()
                self.assertEqual([e for e in o.events if e[0] in ('unmount', 'preload')],
                                 [('unmount', target), ('preload', original)])
                self.assertEqual(o.live, [])
                self.assertIs(o.enabled, original)
                assert isinstance(o.journal, dict)
                self.assertFalse(o.journal['preload']['pending'])

    def test_inconclusive_cleanup_preserves_pending_policy_and_foreign_mounts(self):
        for fault in ('unmount failure', 'foreign replacement', 'foreign ancestor'):
            with self.subTest(fault=fault):
                o = self.interrupted_bind()
                target = o.live[0]['target']
                if fault == 'unmount failure':
                    o.fail = 'unmount'
                elif fault == 'foreign replacement':
                    o.files[target]['ino'] = 9999  # Same bytes, different backing file.
                else:
                    o.live.append(dict(target=n.QML.rstrip('/'), id=999, options=['ro']))
                survivor = o.mounts()[-1]
                assert isinstance(o.journal, dict)
                pending = dict(o.journal['preload'])
                with patch.object(o, 'preload', side_effect=ValueError('policy unavailable')):
                    with self.assertRaises(ValueError):
                        n.Controller(o).apply()
                self.assertNotIn('preload', [action for action, _ in o.events])
                self.assertFalse(o.enabled)
                self.assertEqual(o.journal['preload'], pending)
                self.assertIn(survivor, o.live)
                if fault != 'unmount failure':
                    self.assertNotIn(('unmount', survivor['target']), o.events)

    def test_failed_read_does_not_touch_a_completed_apply_or_an_old_boot_intent(self):
        for scenario in ('completed', 'old boot'):
            with self.subTest(scenario=scenario):
                if scenario == 'completed':
                    o = FakeOps()
                    n.Controller(o).apply()
                else:
                    o = self.interrupted_bind()
                    o.boot_id = 'boot-b'
                journal, mounts, enabled = o.load_journal(), o.mounts(), o.enabled
                o.events.clear()
                with patch.object(o, 'preload', side_effect=ValueError('policy unavailable')):
                    with self.assertRaisesRegex(ValueError, 'policy unavailable'):
                        n.Controller(o).apply()
                self.assertEqual(o.events, [])
                self.assertEqual((o.journal, o.live, o.enabled), (journal, mounts, enabled))
