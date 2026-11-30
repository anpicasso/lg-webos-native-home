"""Pruebas con archivos de juguete, jamás una compilación de entrega."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
TOOL = HERE / 'delivery.py'
APP = 'org.homebrew.gamepadmapper'
SERVICE = APP + '.service'


def fixture(root):
    files = {
        'app/appinfo.json': json.dumps(dict(id=APP, version='0.0.1', type='web', title='Fixture', main='index.html', icon='icon.png', vendor='Fixture')),
        'app/icon.png': base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a7SsAAAAASUVORK5CYII='),
        'app/index.html': '<title>FIXTURE</title>',
        'service/package.json': json.dumps(dict(name=SERVICE, version='0.0.1', main='service.js')),
        'service/services.json': json.dumps(dict(id=SERVICE, services=[dict(name=SERVICE, description='fixture')])),
        'service/service.js': '// inert fixture\n',
        'worker/worker.py': '# inert fixture\nif __name__ == "__main__":\n    pass\n',
        'service/tests/test_bad.js': 'ignore me', 'worker/__pycache__/oops.pyc': 'ignore me',
    }
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())


def run(*args):
    return subprocess.run([sys.executable, '-B', str(TOOL), *map(str, args)], capture_output=True, text=True)


class DeliveryTests(unittest.TestCase):
    def test_fixture_official_pack_then_audit_and_detect_source_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'fixture'
            out = Path(tmp) / 'out'
            fixture(root)
            result = run('build', '--root', root, '--out', out)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            ipk, = out.glob('*.ipk')
            self.assertEqual(ipk.name, APP + '_0.0.1_all.ipk')
            result = run('verify', '--root', root, '--out', out)
            self.assertEqual(result.returncode, 0, result.stderr)
            worker = (root/'worker/worker.py').read_bytes()
            self.assertEqual((out/'companion'/'worker.py').read_bytes(), worker)
            record = json.loads((out/'delivery.json').read_bytes())
            self.assertEqual(record['sources']['worker/worker.py'], hashlib.sha256(worker).hexdigest())
            self.assertFalse(any('tests/' in p or '__pycache__' in p for p in record['payload']))
            (root/'worker/worker.py').write_bytes(worker + b'# drift\n')
            self.assertNotEqual(run('verify','--root',root,'--out',out).returncode, 0)


    def test_companion_uses_verified_nonshared_parent_on_reference_tv(self):
        # /mnt/lg/cmn_data on the reference device is 0777, /var/lib is 0755.
        import ast
        from delivery import companion
        for key in ('manager.py','provision.py'):
            script = companion(b'# inert fixture\n')[key]
            record = next(n.value for n in ast.parse(script).body if isinstance(n, ast.Assign) and any(getattr(t,'id',None)=='BASE' for t in n.targets))
            self.assertEqual(ast.literal_eval(record), ('var','lib'))

    def test_stage_accepts_metadata_and_referenced_local_runtime_assets(self):
        from delivery import snapshot
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            (root/'app/index.html').write_text('<link rel="stylesheet" href="ui.css"><script defer src="client.js"></script>')
            (root/'app/ui.css').write_text('body{}')
            (root/'app/client.js').write_text('/* UI */')
            (root/'service/service.js').write_text("const s=require('./storage');")
            (root/'service/storage.js').write_text('module.exports = {};')
            staged = snapshot(root)
            self.assertIn('app/client.js',staged)
            self.assertIn('service/storage.js',staged)
            (root/'app/shadow.js').write_text('/* file not used by UI */')
            with self.assertRaisesRegex(ValueError,'autorizada'):
                snapshot(root)

    def test_incomplete_worker_is_not_a_release(self):
        from delivery import snapshot
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            (root/'worker/worker.py').write_text('import os\n')
            with self.assertRaisesRegex(ValueError, 'entrada'):
                snapshot(root)

    def test_archive_rejects_extra_control_and_links(self):
        import gzip, io, tarfile
        from delivery import tar
        for extra, kind in [('postinst',tarfile.REGTYPE),('control-link',tarfile.SYMTYPE)]:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf,mode='w') as t:
                t.addfile(tarfile.TarInfo('control'))
                member = tarfile.TarInfo(extra)
                member.type = kind
                t.addfile(member)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                tar(gzip.compress(buf.getvalue()),{'control'})

    def test_local_worker_sibling_and_unreviewed_payload_are_rejected(self):
        from delivery import snapshot
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            (root/'worker/worker.py').write_text('import companion_support\n')
            with self.assertRaisesRegex(ValueError,'autónomo'):
                snapshot(root)
            (root/'app'/'id_ed25519').write_text('fixture')
            with self.assertRaisesRegex(ValueError,'autorizada'):
                snapshot(root)


    def admin_namespace(self):
        from delivery import companion
        from types import ModuleType
        from unittest.mock import patch
        # No syscalls Linux on this host; exercise actual decisions with explicit doubles.
        ns = {'__name__': 'host_test'}
        fixture_worker = b'assert __name__ == "__main__"\n'
        with patch.dict(sys.modules, {'fcntl':ModuleType('fcntl')}):
            exec(companion(fixture_worker)['manager.py'], ns)
        return ns, fixture_worker

    def test_admin_refuses_foreign_state_before_unlink(self):
        from unittest.mock import Mock, patch
        ns, worker = self.admin_namespace()
        os_model = Mock()
        os_model.listdir.return_value = ['manager.py','worker.py','foreign-hook']
        ns.update(os=os_model, preflight=Mock(), parent_dir=Mock(return_value=10), locked_dir=Mock(return_value=20))
        with patch.object(sys, 'argv', ['-', 'uninstall', '0'*64]), self.assertRaisesRegex(SystemExit, 'contenido extraño'):
            ns['manage']()
        os_model.unlink.assert_not_called()
        os_model.rmdir.assert_not_called()

    def test_admin_refuses_unsafe_directory_ownership_and_permissions(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        ns, worker = self.admin_namespace()
        fake = Mock(O_RDONLY=0, O_DIRECTORY=65536, O_NOFOLLOW=131072)
        ns['os'] = fake
        for uid,mode in [(99,0o700),(0,0o770),(0,0o777),(0,0o755)]:
            fake.fstat.return_value = SimpleNamespace(st_uid=uid,st_mode=mode)
            with self.subTest(uid=uid,mode=mode),self.assertRaises(SystemExit):
                ns['directory']('private', 10, True)
            fake.open.assert_called_with('private', 65536|131072, dir_fd=10)

    def test_admin_single_instance_or_busy_refuses_uninstall(self):
        from unittest.mock import Mock, patch
        ns, worker = self.admin_namespace()
        fake = Mock()
        ns.update(os=fake,preflight=Mock(),parent_dir=Mock(return_value=10),locked_dir=Mock(side_effect=BlockingIOError))
        with patch.object(sys, 'argv', ['-', 'uninstall', '0'*64]), self.assertRaises(BlockingIOError):
            ns['manage']()
        fake.unlink.assert_not_called()


if __name__ == '__main__':
    unittest.main()
