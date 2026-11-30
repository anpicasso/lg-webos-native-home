"""Offline upgrade regression boundaries; real transaction/hook, inert engine only.

Uses the explicitly private historical fixture already pinned by the delivery suite.
Nothing here calls a TV, network endpoint, or an application-directory worker.
"""
import unittest
from unittest.mock import patch

from test_unified_delivery import Transaction as BaseTransaction


class UpgradeBoundaries(BaseTransaction):
    # Reuse the real filesystem/installer fixture without re-running inherited cases.
    def assert_disarmed(self):
        a, h = self.a, self.h
        self.assertIsNone(h.unit)
        self.assertFalse(h.path(a.RUNTIME).exists())
        self.assertFalse(h.path(a.HOOK).exists())
        self.assertFalse(h.path(a.STATUS).exists())
        self.assertEqual(self.sentinel.read_bytes(), b'legacy administrator data')

    def preserve_preferences(self):
        path = self.h.path('/var/lib/simulated-db8-upgrade-preferences')
        path.write_bytes(b'OFF; excluded=com.renjfk.hotaru; user overrides')
        self.addCleanup(lambda: self.assertEqual(
            path.read_bytes(), b'OFF; excluded=com.renjfk.hotaru; user overrides'))

    def test_upgrade_registration_failure_does_not_create_root_runtime(self):
        self.old_ui(); self.preserve_preferences()
        h, a = self.h, self.a
        publish = h.publish_ui
        def unregistered(ipk):
            publish(ipk)
            h.app = '0.1.0'  # install acknowledgement is not SAM registration
        h.publish_ui = unregistered
        with patch.object(a.time, 'sleep', return_value=None):
            with self.assertRaisesRegex(ValueError, 'registration/version'):
                self.change()
        self.assert_disarmed()
        # Never uninstall even when SAM and the installed bytes disagree.
        self.assertEqual(h.read_ui(a.AP+'appinfo.json'), self.files[a.AP+'appinfo.json'])

    def test_upgrade_new_ui_drift_retains_app_and_preferences(self):
        self.old_ui(); self.preserve_preferences()
        self.h.bad_install = True
        with self.assertRaisesRegex(ValueError, 'installed SHA'):
            self.change()
        self.assert_disarmed()
        self.assertEqual(self.h.app, self.a.VERSION)

    def test_upgrade_start_failure_rolls_back_only_owned_engine(self):
        self.old_ui(); self.preserve_preferences()
        self.h.launch_error = True
        with self.assertRaisesRegex(ValueError, 'simulated start'):
            self.change()
        self.assert_disarmed()
        self.assertEqual(self.h.app, self.a.VERSION)
        for key, data in self.files.items():
            self.assertEqual(self.h.read_ui(key), data)

    def test_upgrade_post_start_hash_drift_disarms_engine(self):
        self.old_ui(); self.preserve_preferences()
        h, a = self.h, self.a
        invoke = h.invoke
        def drift_after_start(pins, tag):
            invoke(pins, tag)
            h.path(a.UI_BASE+'/'+a.AP+'index.html').write_bytes(b'changed after start')
        h.invoke = drift_after_start
        with self.assertRaisesRegex(ValueError, 'installed SHA'):
            self.change()
        self.assert_disarmed()
        self.assertEqual(h.app, a.VERSION)
        self.assertEqual(h.read_ui(a.AP+'index.html'), b'changed after start')

    def test_foreign_runtime_collision_prevents_upgrade_and_rollback(self):
        self.old_ui(); self.preserve_preferences()
        h, a = self.h, self.a
        dest = h.path(a.RUNTIME); dest.mkdir()
        foreign = dest/'foreign-admin-data'; foreign.write_bytes(b'not ours')
        old = {key:h.read_ui(key) for key in a.LEGACY_NAMES}
        for action in ('install', 'rollback'):
            with self.assertRaises((ValueError, OSError)):
                self.change(action)
            self.assertEqual(foreign.read_bytes(), b'not ours')
            self.assertEqual(h.app, '0.1.0')
            self.assertIsNone(h.unit)
            self.assertFalse(h.path(a.HOOK).exists())
            self.assertEqual({key:h.read_ui(key) for key in a.LEGACY_NAMES}, old)

    def test_unexpected_version_never_publishes_or_touches_preferences(self):
        self.old_ui(); self.preserve_preferences()
        h, a = self.h, self.a
        old = {key:h.read_ui(key) for key in a.LEGACY_NAMES}
        h.app = '0.1.1'
        def forbidden_publish(ipk):
            self.fail('unexpected version reached appInstallService')
        h.publish_ui = forbidden_publish
        with self.assertRaisesRegex(ValueError, 'unexpected installed version'):
            self.change()
        self.assert_disarmed()
        self.assertEqual(h.app, '0.1.1')
        self.assertEqual({key:h.read_ui(key) for key in a.LEGACY_NAMES}, old)


# Only the added boundaries belong to this module's standalone suite.
def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for name in sorted(UpgradeBoundaries.__dict__):
        if name.startswith('test_'):
            suite.addTest(UpgradeBoundaries(name))
    return suite


if __name__ == '__main__':
    unittest.main()
