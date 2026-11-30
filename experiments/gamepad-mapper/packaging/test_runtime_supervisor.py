"""Offline tests. No actual Luna calls, gamepad events, UI, or privileged worker."""
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import pathlib
import subprocess
import unittest
from unittest.mock import Mock

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('runtime_supervisor', str(HERE / 'runtime_supervisor.py'))
R = importlib.util.module_from_spec(spec)
if pathlib.Path(spec.origin).is_file():
    spec.loader.exec_module(R)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.policy = False
        self.token = 'verified installation'
        self.child = Mock(pid=1234)
        self.child.poll.return_value = None
        self.launch = Mock(return_value=self.child)
        self.calls = []
        self.stopping = False
        def read(timeout):
            self.calls.append(timeout)
            self.now += 4.8 if timeout >= 4.8 else 0.1
            return self.policy
        self.assertTrue(hasattr(R, 'Supervisor'), 'missing lifecycle controller')
        self.s = R.Supervisor(lambda: self.token, read, self.launch, lambda: self.now,
                              lambda: self.stopping)

    def test_first_on_after_off_needs_no_external_wakeup_or_early_worker(self):
        self.assertEqual(self.s.tick(), 'off')
        self.launch.assert_not_called()
        self.policy = True
        self.now = 30
        self.assertEqual(self.s.tick(), 'off')
        self.assertEqual(len(self.calls), 1, 'do not reactivate Node every few seconds in OFF')
        self.now = 65
        self.assertEqual(self.s.tick(), 'running')
        self.assertEqual(self.calls, [8.0, 8.0])
        self.launch.assert_called_once_with()

    def start(self):
        self.policy = True
        self.assertEqual(self.s.tick(), 'running')

    def test_off_releases_owned_child_no_cached_on(self):
        self.start()
        self.policy = False
        self.now += 4
        self.assertEqual(self.s.tick(), 'off')
        self.child.terminate.assert_called_once_with()
        self.child.wait.assert_called_once()
        self.assertIsNone(self.s.child)
        self.assertLess(self.calls[-1], 1)

    def test_missing_or_replaced_app_revokes_before_another_bus_read(self):
        for replacement in (None, 'new inode, identical bytes'):
            with self.subTest(replacement=replacement):
                self.setUp()
                self.start()
                self.token = replacement
                self.now += 1
                self.assertEqual(self.s.tick(), 'blocked')
                self.child.terminate.assert_called_once_with()
                self.assertEqual(len(self.calls), 1)

    def test_no_query_when_app_or_runtime_not_attested(self):
        self.token = None
        self.assertEqual(self.s.tick(), 'blocked')
        self.assertFalse(self.calls)
        self.launch.assert_not_called()

    def test_change_during_cold_read_or_shutdown_discards_positive(self):
        for invalidate in (lambda: setattr(self, 'token', 'replacement'),
                           lambda: setattr(self, 'stopping', True)):
            with self.subTest(invalidate=invalidate):
                self.setUp()
                def slow(_):
                    self.launch.assert_not_called()
                    invalidate()
                    return True
                self.s.policy = slow
                self.assertNotEqual(self.s.tick(), 'running')
                self.launch.assert_not_called()

    def test_policy_error_is_blocked_then_reauthorized_not_stale(self):
        self.start()
        self.policy = None
        self.now += 4
        self.assertEqual(self.s.tick(), 'blocked')
        self.child.terminate.assert_called_once_with()
        self.policy = False
        self.now += 20
        self.assertEqual(self.s.tick(), 'off')
        self.assertEqual(self.launch.call_count, 1)

    def test_child_failure_is_reaped_backed_off_and_policy_reread(self):
        self.start()
        self.child.poll.return_value = 1
        self.now += 1
        self.assertEqual(self.s.tick(), 'blocked')
        self.assertIsNone(self.s.child)
        self.now += 2
        self.s.tick()
        self.launch.assert_called_once_with()
        self.policy = False
        self.now += 20
        self.assertEqual(self.s.tick(), 'off')
        self.child.terminate.assert_not_called()

    def test_short_lived_child_never_reported_as_running_if_already_gone(self):
        self.policy = True
        self.child.poll.return_value = 1
        self.assertEqual(self.s.tick(), 'blocked')
        self.assertIsNone(self.s.child)
        self.child.terminate.assert_not_called()

    def test_real_child_process_is_reaped_on_off_without_any_device_io(self):
        child = subprocess.Popen([sys.executable, '-I', '-S', '-B', '-c', 'import time; time.sleep(20)'],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self.s.launch = lambda: child
            self.start()
            self.assertIsNone(child.poll())
            self.policy = False
            self.now += 4
            self.assertEqual(self.s.tick(), 'off')
            self.assertIsNotNone(child.returncode)
            self.assertIsNone(self.s.child)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)

    def test_shutdown_escalates_only_owned_unresponsive_child(self):
        self.start()
        self.child.wait.side_effect = [subprocess.TimeoutExpired('owned child', 1), 0]
        self.stopping = True
        self.assertEqual(self.s.tick(), 'stopped')
        self.child.terminate.assert_called_once_with()
        self.child.kill.assert_called_once_with()
        self.assertEqual(self.child.wait.call_count, 2)
        self.assertIsNone(self.s.child)


class Integrity(unittest.TestCase):
    def setUp(self):
        self.assertTrue(hasattr(R, 'attest'), 'missing integrity boundary')
        self.id = 'org.homebrew.gamepadmapper'
        self.info = json.dumps({'id': self.id, 'version': '0.2.0'}).encode()
        self.worker = b'raise AssertionError("must never import packaged data")'
        self.supervisor = b'reviewed runtime'
        self.man = dict(app_id=self.id, version='0.2.0', appinfo_sha256=self.sha(self.info),
                        worker_sha256=self.sha(self.worker), supervisor_sha256=self.sha(self.supervisor))

    @staticmethod
    def sha(blob):
        return hashlib.sha256(blob).hexdigest()

    def check(self, **changes):
        data = dict(manifest=json.dumps(self.man).encode(), appinfo=self.info, packaged=self.worker,
                    worker=self.worker, supervisor=self.supervisor)
        data.update(changes)
        return R.attest(**data)

    def test_verified_release_and_five_mismatches(self):
        self.check()
        for field in ('manifest','appinfo','packaged','worker','supervisor'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(**{field:b'different bytes'})

    def test_preapproved_digest_does_not_override_wrong_id_or_version(self):
        for wrong in ({'id':'other','version':'0.2.0'},{'id':self.id,'version':'0.2.1'}):
            blob = json.dumps(wrong).encode()
            self.man['appinfo_sha256'] = self.sha(blob)
            with self.assertRaises(ValueError):
                self.check(appinfo=blob)

    def test_manifest_cannot_redirect_files_or_adopt_another_release(self):
        for fields in ({'path':'/media/worker.py'},{'app_id':'other'},{'version':'9'},
                       {'worker_sha256': self.sha(self.worker).upper()}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.check(manifest=json.dumps(dict(self.man, **fields)).encode())

    def test_runtime_mode_owner_type_links_and_size_are_checked(self):
        valid = dict(st_mode=stat.S_IFREG | 0o400, st_uid=0, st_nlink=1, st_size=99)
        R.file_safety(SimpleNamespace(**valid), 100, True)
        for fields in ({'st_mode':stat.S_IFREG | 0o600}, {'st_uid':1000}, {'st_nlink':2},
                       {'st_size':101}, {'st_mode':stat.S_IFIFO | 0o400}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                R.file_safety(SimpleNamespace(**dict(valid, **fields)), 100, True)
        for mode, uid, private in ((0o777,0,False),(0o750,0,True),(0o755,1,False)):
            with self.assertRaises(ValueError):
                R.dir_safety(SimpleNamespace(st_mode=stat.S_IFDIR | mode, st_uid=uid),
                             0o700 if private else None)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux descriptor /proc boundary')
    def test_reads_pinned_regular_file_never_follows_links_or_opens_fifo(self):
        with tempfile.TemporaryDirectory() as folder:
            p = pathlib.Path(folder)
            (p/'original').write_bytes(self.worker)
            (p/'link').symlink_to('original')
            os.mkfifo(str(p/'fifo'))
            fd = os.open(folder, os.O_DIRECTORY)
            try:
                self.assertEqual(R.read_at(fd, 'original', 1024, False)[0], self.worker)
                for name in ('link','fifo'):
                    with self.assertRaises((ValueError,OSError)):
                        R.read_at(fd, name, 1024, False)
                os.link(str(p/'original'), str(p/'duplicate'))
                with self.assertRaises(ValueError):
                    R.read_at(fd, 'original', 1024, False)
            finally:
                os.close(fd)


class BusAndSpawn(unittest.TestCase):
    good = dict(returnValue=True, enabled=True, bindings={'305':'OK'}, excluded=['com.renjfk.hotaru'])

    def test_strict_full_policy_only(self):
        self.assertTrue(hasattr(R, 'parse_policy'), 'missing read-only policy parser')
        self.assertIs(R.parse_policy(json.dumps(self.good).encode()), True)
        self.assertIs(R.parse_policy(json.dumps(dict(self.good, enabled=False)).encode()), False)
        bad = [b'{}', b'[]', b'{"enabled":true,"enabled":false}', b'{"x":NaN}', b'\xff']
        for fields in ({'enabled':1}, {'returnValue':1}, {'excluded':None}, {'excluded':['bad id']},
                       {'bindings':{'999':'OK'}}, {'bindings':{'305':'CUSTOM'}},
                       {'excluded':['good.id','good.id']}):
            bad.append(json.dumps(dict(self.good, **fields)).encode())
        for blob in bad:
            with self.subTest(raw=blob), self.assertRaises(ValueError):
                R.parse_policy(blob)

    def test_worker_launch_has_only_the_fixed_trusted_program_and_clean_fds_env(self):
        self.assertTrue(hasattr(R, 'launch_worker'), 'missing fixed-child launcher')
        with patch.object(subprocess, 'Popen') as popen:
            R.launch_worker()
        args, kw = popen.call_args
        self.assertEqual(args[0], ['/usr/bin/python3','-I','-S','-B',
                                   '/var/lib/gamepad-mapper-runtime/worker.py'])
        self.assertEqual(kw['cwd'], '/')
        self.assertEqual(kw['env'], {'PATH':'/usr/bin:/bin', 'LC_ALL':'C'})
        self.assertTrue(kw['close_fds'])
        self.assertIs(kw['shell'], False)
        for key in ('stdin', 'stdout', 'stderr'):
            self.assertEqual(kw[key], subprocess.DEVNULL)

    def test_bus_timeout_kills_reaps_and_never_writes_policy(self):
        self.assertTrue(hasattr(R, 'read_policy'), 'missing bounded LS2 boundary')
        child = Mock()
        child.poll.return_value = None
        with patch.object(R, 'boot_clock', return_value=0), \
             patch.object(subprocess, 'Popen', return_value=child) as popen, \
             patch.object(R, 'collect', side_effect=TimeoutError):
            self.assertIsNone(R.read_policy(8, 99))
        self.assertEqual(popen.call_args.args[0], ['/usr/bin/luna-send','-n','1',
                         'luna://org.homebrew.gamepadmapper.service/getPolicy','{}'])
        child.kill.assert_called_once()
        child.wait.assert_called_once()
        child.stdout.close.assert_called_once()

    def test_cancel_after_stdout_closes_does_not_wait_out_cold_timeout(self):
        child = Mock()
        child.stdout.fileno.return_value = 12
        child.poll.return_value = None
        child.wait.return_value = 0
        with patch.object(R, 'boot_clock',return_value=1), \
             patch.object(R.select,'select',side_effect=[([12],[],[]),([9],[],[])]), \
             patch.object(os,'read',return_value=b''), self.assertRaises(TimeoutError):
            R.collect(child, 9, 9)
        child.wait.assert_not_called()

    def test_reply_bound_deadline_and_cancellation(self):
        self.assertTrue(hasattr(R, 'collect'), 'missing bounded LS2 reads')
        child = Mock()
        child.stdout.fileno.return_value = 12
        child.poll.return_value = child.wait.return_value = 0
        with patch.object(R, 'boot_clock',return_value=5), \
             patch.object(R.select,'select',return_value=([12],[],[])), \
             patch.object(os,'read',side_effect=[b'abc',b'']):
            self.assertEqual(R.collect(child, 10, 9), b'abc')
        for ready, remaining, chunk in (([9,12],10,b''), ([],10,b''), ([12],4,b''),
                                       ([12],10,b'x'*4096)):
            with self.subTest(ready=ready, deadline=remaining), \
                 patch.object(R, 'boot_clock',return_value=5), \
                 patch.object(R.select,'select',return_value=(ready,[],[])), \
                 patch.object(os,'read',return_value=chunk), self.assertRaises((ValueError, TimeoutError)):
                R.collect(child, remaining, 9)


class StatusAndLoop(unittest.TestCase):
    def test_status_contract_is_not_policy_or_device_presence(self):
        self.assertTrue(hasattr(R, 'status_record'), 'missing observer-only status contract')
        for state, pid in (('blocked',None),('off',None),('running',456),('stopped',None)):
            self.assertEqual(R.status_record(state, pid, 12.25),
                             dict(schema=1, state=state, worker_pid=pid, boottime_s=12.25))
        for state, pid in (('connected',12),('off',12),('running',None),('running',0)):
            with self.assertRaises(ValueError):
                R.status_record(state, pid, 1.0)

    def test_loop_heartbeats_off_without_waking_bus_then_cleans_up(self):
        self.assertTrue(hasattr(R, 'run_loop'), 'missing foreground loop')
        now = [0.0]
        quitting = [False]
        reports = []
        worker = Mock(pid=1234)
        worker.poll.return_value = None
        probe = Mock(side_effect=[False, True])
        s = R.Supervisor(lambda: 1, probe, lambda: worker, lambda: now[0], lambda: quitting[0])
        def wait(seconds):
            self.assertGreater(seconds, 0)
            now[0] += seconds
            if now[0] >= 62:
                quitting[0] = True
        R.run_loop(s, wait, reports.append)
        self.assertEqual(probe.call_count, 2)
        self.assertEqual(reports[0]['state'], 'blocked')
        self.assertEqual(reports[-1]['state'], 'stopped')
        self.assertTrue(any(r['state'] == 'running' and r['worker_pid'] == 1234 for r in reports))
        self.assertLessEqual(max(b['boottime_s']-a['boottime_s'] for a,b in zip(reports,reports[1:])), 10)
        worker.terminate.assert_called_once()

    def test_unwritable_state_cannot_leave_a_child_running(self):
        self.assertTrue(hasattr(R, 'run_loop'), 'missing cleanup around observation writes')
        child = Mock(pid=1234)
        child.poll.return_value = None
        s = R.Supervisor(lambda: 1, lambda _: True, lambda: child, lambda: 0, lambda: False)
        def report(record):
            if record['state'] == 'running':
                raise OSError('full')
        with self.assertRaises(OSError):
            R.run_loop(s, Mock(), report)
        child.terminate.assert_called_once()
        child.wait.assert_called_once()

    def test_script_refuses_extra_arguments_without_opening_anything(self):
        p = subprocess.run([sys.executable, '-I', '-S', '-B', spec.origin, '--arbitrary'],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
        self.assertNotEqual(p.returncode, 0)

    @unittest.skipUnless(sys.platform == 'linux' and getattr(os, 'geteuid', lambda: -1)() == 0,
                         'Linux root metadata fixture, no hardware')
    def test_atomic_state_and_interrupted_write_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            p = pathlib.Path(temp)
            os.chmod(temp, 0o755)
            fd = os.open(temp, os.O_DIRECTORY)
            try:
                data = R.status_record('off', None, 1.0)
                (p/'.pending').write_bytes(b'partial')
                (p/'.pending').chmod(0o600)
                R.publish(fd, data)
                self.assertEqual(json.loads((p/'status.json').read_bytes()), data)
                self.assertEqual(stat.S_IMODE((p/'status.json').stat().st_mode), 0o644)
                self.assertEqual(sorted(x.name for x in p.iterdir()), ['status.json'])
                (p/'.pending').symlink_to('status.json')
                with self.assertRaises((OSError,ValueError)):
                    R.publish(fd, R.status_record('stopped', None, 2.0))
                self.assertEqual(json.loads((p/'status.json').read_bytes()), data)
            finally:
                os.close(fd)


if __name__ == '__main__':
    unittest.main()
