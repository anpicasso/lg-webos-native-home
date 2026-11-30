"""Offline tests only. Test IPKs use explicitly inert runtime programs."""

import hashlib
import importlib.util
import json

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HOME = Path(__file__).resolve().parents[1]
TOOLS = HOME / 'tools'
APP = 'org.homebrew.gamepadmapper'
FILENAME = APP + '_0.2.0_all.ipk'
BUNDLE = 'gamepad-mapper-0.2.0.py'
INSTALLER = HOME / 'packaging/unified_install.py'

def shell(args):
    return subprocess.run([sys.executable, '-I', '-S', '-B', *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

def builder(action, root, out):
    return subprocess.run([sys.executable, '-B', str(TOOLS/'unified_delivery.py'), action, '--root', str(root), '--out', str(out)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def fixture(root):
    for area in ('app', 'service'):
        shutil.copytree(HOME/area, root/area)
    for name in ('worker/worker.py','packaging/runtime_supervisor.py'):
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'# INERT TEST ONLY\nif __name__ == "__main__":\n    pass\n')

class Package(unittest.TestCase):
    def test_unsealed_inline_script_is_not_packaged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,out = Path(tmp)/'project',Path(tmp)/'out'; fixture(root)
            p = root/'app/index.html'; html = p.read_bytes(); self.assertIn(b'<script>',html)
            p.write_bytes(html.replace(b'<script>',b'<script>/* drift */',1))
            result = builder('build',root,out)
            self.assertNotEqual(result.returncode,0,'builder silently packaged stale CSP')
            self.assertIn('CSP',result.stdout); self.assertFalse(out.exists())

    def test_admin_archive_rejects_scripts_links_extra_records_and_concatenation(self):
        import io, gzip, tarfile
        a = load_admin()
        for name, kind in [('postinst',tarfile.REGTYPE),('control',tarfile.SYMTYPE),('../control',tarfile.REGTYPE)]:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf,mode='w') as t:
                item = tarfile.TarInfo(name); item.type=kind; t.addfile(item)
            with self.assertRaises(ValueError): a.unpack(gzip.compress(buf.getvalue()),{'control'})
        with self.assertRaises(ValueError): a.unpack(gzip.compress(buf.getvalue())+gzip.compress(b''),{'control'})

    def test_ls2_progress_and_failed_events_cannot_commit_ui(self):
        a = load_admin(); self.assertTrue(hasattr(a,'install_event'),'missing testable LS2 terminal-event validation')
        self.assertFalse(a.install_event(b'{"returnValue":true,"details":{"state":"INSTALLING"}}'))
        self.assertTrue(a.install_event(b'{"returnValue":true,"details":{"state":"SUCCESS"}}'))
        for raw in (b'{"returnValue":false,"details":{"state":"SUCCESS"}}', b'{"details":{"state":"FAILED"}}', b'{"returnValue":"true","details":{"state":"SUCCESS"}}'):
            with self.assertRaises(ValueError): a.install_event(raw)

    def test_generic_reader_accepts_only_bounded_regular_files(self):
        a = load_admin(); self.assertTrue(hasattr(a,'read_ipk'),'missing bounded regular source reader')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); p = root/'example.ipk'; p.write_bytes(b'ipk')
            self.assertEqual(a.read_ipk(p),b'ipk')
            with self.assertRaises((ValueError,OSError)): a.read_ipk(root)
            p.write_bytes(b''); self.assertRaises(ValueError,a.read_ipk,p)

    def test_one_distributable_validates_external_ipk_digest_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp)/'project', Path(tmp)/'out'
            fixture(root)
            build = builder('build', root, out)
            self.assertEqual(build.returncode, 0, build.stdout)
            self.assertEqual({p.name for p in out.iterdir()}, {FILENAME, BUNDLE})
            ipk = (out/FILENAME).read_bytes()
            for args in ([out/BUNDLE, 'inspect', sha(ipk)], [INSTALLER,'inspect',out/FILENAME,sha(ipk)]):
                proc = shell(args)
                self.assertEqual(proc.returncode, 0, proc.stdout)
                report = json.loads(proc.stdout)
                self.assertEqual(report['ipk_sha256'], sha(ipk))
                self.assertEqual(report['manifest']['supervisor_sha256'], sha((root/'packaging/runtime_supervisor.py').read_bytes()))
                self.assertEqual(report['manifest']['worker_sha256'], sha((root/'worker/worker.py').read_bytes()))
            self.assertNotEqual(shell([out/BUNDLE, 'inspect', '0'*64]).returncode, 0)
            self.assertEqual(builder('verify', root, out).returncode, 0)
            (root/'worker/worker.py').write_bytes((root/'worker/worker.py').read_bytes()+b'# changed\n')
            self.assertNotEqual(builder('verify', root, out).returncode, 0)

def load_admin():
    spec = importlib.util.spec_from_file_location('tested_admin', INSTALLER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Transaction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load_admin()
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp)/'project', Path(tmp)/'out'
            fixture(root)
            built = builder('build', root, out)
            if built.returncode:
                raise AssertionError(built.stdout)
            cls.blob = (out/FILENAME).read_bytes()
        cls.files, cls.manifest = cls.a.inspect(cls.blob, sha(cls.blob))

    def setUp(self):
        from contextlib import nullcontext
        a = self.a
        self.assertTrue(hasattr(a, 'Host'), 'missing administrative transaction')
        class Machine(a.Host):
            def __init__(s, root):
                s.root = root
                s.app = None
                s.unit = None
                s.starts = 0
                s.launch_error = False
                s.bad_install = False
            def path(s, logical): return s.root/logical.lstrip('/')
            def ownership(s, info, mode): pass  # NTFS host; only POSIX metadata is simulated
            def syncdir(s, path): pass
            def lock(s, directory): return nullcontext()
            def registration(s): return s.app
            def policy(s): return getattr(s,'enabled',False)
            def boottime(s): return 12345.0
            def read_ui(s, key): return s.path(a.UI_BASE+'/'+key).read_bytes()
            def publish_ui(s, ipk):
                raw = ipk.read_bytes()
                files, _ = a.inspect(raw, sha(self.blob))
                for k,v in files.items():
                    p = s.path(a.UI_BASE+'/'+k); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(v)
                if s.bad_install: s.path(a.UI_BASE+'/'+a.SUPERVISOR).write_bytes(b'drift')
                s.app = a.VERSION
            def state(s): return s.unit
            def start_unit(s, tag):
                s.starts += 1
                s.unit = dict(Description=tag, FragmentPath='/run/systemd/transient/'+a.UNIT, Transient='yes', KillMode='control-group', ActiveState='active', SubState='running', MainPID='37', DropInPaths='', LoadState='loaded')
                status = s.path(a.STATUS); status.mkdir(exist_ok=True)
                (status/'status.json').write_text(json.dumps({'schema':1,'state':'off','worker_pid':None,'boottime_s':s.boottime()}))
                if s.launch_error: raise ValueError('simulated start acknowledgement failure')
            def stop_unit(s): s.unit = None
            def invoke(s, pins, tag):
                # Execute the actual generated hook's Python entry point, not a fake start decision.
                hook = s.path(a.HOOK).read_text(encoding='ascii')
                program = hook.split("<<'GAMEPAD_BOOT'\n",1)[1].rsplit('\nGAMEPAD_BOOT',1)[0]
                env = {'__name__':'fixture_hook'}
                exec(compile(program, '<generated-boot-hook>', 'exec'), env)
                env['boot'](s, env['PINS'], env['TAG'])
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.h = Machine(Path(self.temp.name))
        for k in ('/var/lib/webosbrew/init.d','/run',a.UI_BASE): self.h.path(k).mkdir(parents=True,exist_ok=True)
        self.sentinel = self.h.path('/var/lib/org.homebrew.gamepadmapper.admin/worker.py')
        self.sentinel.parent.mkdir(); self.sentinel.write_bytes(b'legacy administrator data')

    def change(self, action='install'):
        self.a.transaction(action,self.h,self.blob,self.files,self.manifest)

    def old_ui(self):
        import delivery as model
        a,h = self.a,self.h
        record = json.loads((HOME/'dist/delivery.json').read_bytes())
        data = (HOME/'dist'/record['ipk']).read_bytes()
        self.assertEqual(sha(data),'6e83ce94e3258a94b21e70692501bc2e9a04cbed2a8b4b9c61f0c4d6efcd5e9c')
        old = model.tar(model.ar(data)['data.tar.gz'],set(record['payload']))
        for k,v in old.items():
            p = h.path(a.UI_BASE+'/'+k); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(v)
        h.app = '0.1.0'

    def test_upgrade_only_known_old_release_without_removing_preferences(self):
        self.old_ui(); a,h = self.a,self.h
        prefs = h.path('/run/simulated-db8-prefs'); prefs.write_bytes(b'user settings')
        self.change(); self.assertEqual(h.app,a.VERSION)
        self.assertEqual(prefs.read_bytes(),b'user settings'); self.assertEqual(h.starts,1)
        self.assertEqual(self.sentinel.read_bytes(),b'legacy administrator data')

    def test_drifted_old_install_is_never_upgraded(self):
        self.old_ui(); a,h = self.a,self.h
        h.path(a.UI_BASE+'/'+a.SP+'index.js').write_bytes(b'changed legacy service')
        with self.assertRaisesRegex(ValueError,'legacy'): self.change()
        self.assertEqual(h.app,'0.1.0'); self.assertEqual(h.starts,0)

    def test_refuses_enabled_policy_before_first_managed_start(self):
        a,h = self.a,self.h
        h.enabled = True
        with self.assertRaisesRegex(ValueError,'OFF'): self.change()
        self.assertFalse(h.path(a.HOOK).exists()); self.assertEqual(h.starts,0)

    def test_bad_installed_bytes_do_not_arm_privileged_runtime(self):
        a,h = self.a,self.h
        h.bad_install = True
        with self.assertRaisesRegex(ValueError,'installed SHA'): self.change()
        self.assertFalse(h.path(a.HOOK).exists()); self.assertFalse(h.path(a.RUNTIME).exists())
        self.assertIsNone(h.unit); self.assertEqual(list(h.path('/run').iterdir()),[])

    def test_absent_registration_with_orphaned_app_never_overwrites_it(self):
        a,h = self.a,self.h
        p = h.path(a.UI_BASE+'/'+a.AP+'appinfo.json'); p.parent.mkdir(parents=True); p.write_bytes(b'orphan')
        with self.assertRaisesRegex(ValueError,'unregistered'): self.change()
        self.assertEqual(p.read_bytes(),b'orphan'); self.assertEqual(h.starts,0)

    def test_lost_start_acknowledgement_rolls_back_unit_and_files(self):
        a,h = self.a,self.h
        h.launch_error = True
        with self.assertRaisesRegex(ValueError,'simulated start'): self.change()
        self.assertIsNone(h.unit); self.assertFalse(h.path(a.HOOK).exists()); self.assertFalse(h.path(a.RUNTIME).exists())
        self.assertEqual(h.app,a.VERSION); self.assertEqual(self.sentinel.read_bytes(),b'legacy administrator data')

    def test_foreign_empty_root_directory_is_not_adopted_on_rollback(self):
        a,h = self.a,self.h
        h.path(a.RUNTIME).mkdir()
        with self.assertRaisesRegex(ValueError,'unclaimed'): self.change('rollback')
        self.assertTrue(h.path(a.RUNTIME).is_dir())

    def test_reinstall_with_drifted_managed_ui_disarms_runtime(self):
        a,h = self.a,self.h
        self.change(); h.path(a.UI_BASE+'/'+a.SP+'policy.js').write_bytes(b'drift')
        with self.assertRaisesRegex(ValueError,'installed SHA'): self.change()
        self.assertIsNone(h.unit); self.assertFalse(h.path(a.HOOK).exists()); self.assertFalse(h.path(a.RUNTIME).exists())

    def test_real_temp_files_hook_reboot_idempotency_and_rollback(self):
        self.change(); a,h = self.a,self.h
        self.assertEqual(h.starts,1)
        self.assertEqual(json.loads((h.path(a.RUNTIME)/'manifest.json').read_bytes()), self.manifest)
        hook = h.path(a.HOOK).read_bytes()
        parsed = subprocess.run(['sh','-n'],input=hook,capture_output=True)
        self.assertEqual(parsed.returncode,0,parsed.stderr)
        self.assertNotIn(b'/media/developer/apps',hook)
        self.change(); self.assertEqual(h.starts,1)
        h.unit = None; shutil.rmtree(h.path(a.STATUS))  # /run disappears at reboot
        h.invoke(None,None); self.assertEqual(h.starts,2)
        self.change('rollback'); self.assertIsNone(h.unit)
        self.assertFalse(h.path(a.RUNTIME).exists()); self.assertFalse(h.path(a.HOOK).exists())
        self.assertEqual(self.sentinel.read_bytes(),b'legacy administrator data'); self.assertEqual(h.app,a.VERSION)
        self.assertEqual(list(h.path('/run').iterdir()),[])

    def test_status_readiness_rejects_stale_future_or_only_spawned(self):
        self.assertTrue(hasattr(self.a.Host,'status_ready'), 'missing runtime readiness readback')
        a,h = self.a,self.h; self.change()
        p = h.path(a.STATUS)/'status.json'; good = json.loads(p.read_bytes())
        self.assertTrue(h.status_ready(False))
        for edits in ({'boottime_s':0}, {'boottime_s':99999}, {'state':'blocked'}, {'state':'running','worker_pid':123}, {'worker_pid':True}):
            p.write_text(json.dumps(dict(good,**edits)))
            self.assertFalse(h.status_ready(False),edits)

    def test_unit_and_hook_collisions_are_not_replaced(self):
        a,h = self.a,self.h
        foreign = {'Description':'someone else'}; h.unit = foreign
        with self.assertRaises(ValueError): self.change()
        self.assertIs(h.unit,foreign); self.assertIsNone(h.app)
        h.unit = None; h.path(a.HOOK).write_bytes(b'foreign')
        with self.assertRaises((OSError,ValueError)): self.change()
        with self.assertRaises(ValueError): self.change('rollback')
        self.assertEqual(h.path(a.HOOK).read_bytes(),b'foreign'); self.assertIsNone(h.app)

    def test_privileged_readback_guards_owner_mode_and_rejects_writable_parent(self):
        from types import SimpleNamespace
        guard = self.a.BootHost().ownership
        for uid,gid,mode,want in ((1,0,0o400,0o400),(0,1,0o400,0o400),(0,0,0o444,0o400),(0,0,0o777,None)):
            with self.assertRaises(ValueError): guard(SimpleNamespace(st_uid=uid,st_gid=gid,st_mode=mode),want)
        guard(SimpleNamespace(st_uid=0,st_gid=0,st_mode=0o400),0o400)

    def test_native_start_command_never_refers_to_writable_app(self):
        h = self.a.Host(); seen = []
        h.run = lambda argv: seen.append(argv)
        h.start_unit('fixture tag')
        self.assertEqual(seen[0][-5:],['/usr/bin/python3','-I','-S','-B','/var/lib/gamepad-mapper-runtime/runtime_supervisor.py'])
        self.assertIn('--property=KillMode=control-group',seen[0]); self.assertIn('--collect',seen[0]); self.assertNotIn('/media/developer',repr(seen))

if __name__ == '__main__':
    unittest.main()
