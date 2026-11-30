"""Gamepad Mapper admin delivery; isolated system Python 3.8+. No network or SDK."""
import base64
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import zlib
from pathlib import Path, PurePosixPath

APP = 'org.homebrew.gamepadmapper'
SERVICE = APP + '.service'
VERSION = '0.2.0'
AP = 'usr/palm/applications/' + APP + '/'
SP = 'usr/palm/services/' + SERVICE + '/'
PK = 'usr/palm/packages/' + APP + '/packageinfo.json'
WORKER = AP + 'companion/worker.py'
SUPERVISOR = AP + 'companion/runtime_supervisor.py'
DATA = {AP + n for n in ('appinfo.json','index.html','icon.png')} | {SP + n for n in ('index.js','policy.js','service.js','services.json','package.json')} | {PK, WORKER, SUPERVISOR}
LIMIT = 12 * 1024 * 1024
EMBEDDED = None  # builder appends a single verified IPK before calling main


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = {}
    for key, val in pairs:
        need(key not in obj, 'duplicate: ' + key)
        obj[key] = val
    return obj


def obj(data):
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique)


def read_ipk(path):
    # On the target, pin the source before opening it for I/O (never open a device/FIFO).
    fd = None
    try:
        if sys.platform == 'linux':
            fd = os.open(str(path),os.O_PATH|os.O_NOFOLLOW)
            info = os.fstat(fd); name = '/proc/self/fd/%d'%fd
        else:  # offline inspection on the PC
            info = os.lstat(path); name = path
        need(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= LIMIT, 'IPK source must be a bounded regular file')
        with open(name,'rb') as stream:
            data = stream.read(info.st_size+1)
        need(len(data) == info.st_size, 'IPK source changed while reading')
        return data
    finally:
        if fd is not None: os.close(fd)


def install_event(line):
    result = obj(line)
    need(isinstance(result,dict) and result.get('returnValue',True) is True,'appInstallService: '+str(result)[:500])
    details = result.get('details',{})
    need(isinstance(details,dict),'invalid appInstallService details')
    state = str(details.get('state','')).upper()
    need('FAIL' not in state and state not in ('CANCELLED','CANCELED'), 'appInstallService: '+str(result)[:500])
    return state in ('INSTALLED','SUCCESS','INSTALL_SUCCESS')


def ar(data):
    need(data.startswith(b'!<arch>\n') and len(data) <= LIMIT, 'invalid IPK')
    pos, members = 8, {}
    while pos < len(data):
        head = data[pos:pos+60]
        need(len(head) == 60 and head[-2:] == b'`\n', 'invalid ar header')
        name = head[:16].rstrip().decode('ascii')
        if name.endswith('/'):
            name = name[:-1]
        need(name in ('control.tar.gz','data.tar.gz','debian-binary') and name not in members, 'unexpected ar member')
        length = head[48:58].strip()
        need(re.fullmatch(b'[0-9]+', length), 'invalid ar size')
        end = pos + 60 + int(length)
        need(end <= len(data), 'truncated ar')
        members[name] = data[pos+60:end]
        pos = end
        if int(length) % 2:
            need(data[pos:pos+1] == b'\n', 'invalid ar padding')
            pos += 1
    need(set(members) == {'control.tar.gz','data.tar.gz','debian-binary'} and members['debian-binary'] == b'2.0\n','missing IPK members')
    return members


def unpack(blob, permitted):
    dec = zlib.decompressobj(31)
    raw = dec.decompress(blob, LIMIT+1)
    need(dec.eof and not dec.unused_data and len(raw) <= LIMIT, 'invalid gzip')
    dirs = {str(d) for n in permitted for d in PurePosixPath(n).parents if str(d) != '.'}
    files, seen = {}, set()
    # Reject extension headers too (tarfile otherwise silently resolves GNU/PAX names).
    pos = 0
    while pos + 512 <= len(raw) and any(raw[pos:pos+512]):
        header = raw[pos:pos+512]
        need(header[156:157] in (b'\0',b'0',b'5'), 'unexpected tar entry type')
        size = header[124:136].strip(b' \0')
        need(re.fullmatch(b'[0-7]+', size), 'invalid tar size')
        pos += 512 + ((int(size,8)+511)//512)*512
    need(pos+1024 <= len(raw) and not any(raw[pos:]), 'invalid tar end')
    with tarfile.open(mode='r:', fileobj=io.BytesIO(raw)) as tar:
        for m in tar:
            need(m.name not in seen and not m.mode & 0o7000 and not m.pax_headers and not m.linkname, 'unsafe tar metadata')
            seen.add(m.name)
            if m.isdir():
                need(m.name in dirs and m.size == 0, 'unexpected directory: '+m.name)
            else:
                need(m.name in permitted and m.type in (tarfile.REGTYPE,tarfile.AREGTYPE), 'unexpected file: '+m.name)
                files[m.name] = tar.extractfile(m).read()
        need(tar.offset == pos, 'inconsistent tar end')
    need(set(files) == permitted, 'incomplete inventory')
    return files


def inspect(ipk, expected):
    need(isinstance(expected,str) and re.fullmatch('[0-9a-f]{64}',expected) and digest(ipk) == expected, 'external IPK SHA-256 mismatch')
    parts = ar(ipk)
    ctrl = unpack(parts['control.tar.gz'], {'control'})['control']
    fields = unique(line.split(': ',1) for line in ctrl.decode('utf-8').splitlines())
    need(set(fields) == set('Package Version Section Priority Architecture Installed-Size Maintainer Description webOS-Package-Format-Version webOS-Packager-Version'.split()) and fields['Package'] == APP and fields['Version'] == VERSION and fields['Architecture'] == 'all' and fields['webOS-Package-Format-Version'] == '2','unexpected package control')
    files = unpack(parts['data.tar.gz'], DATA)
    need(fields['Installed-Size'] == str(sum(map(len,files.values()))), 'size mismatch')
    pkg, app = obj(files[PK]), obj(files[AP+'appinfo.json'])
    need(pkg == dict(id=APP,app=APP,version=VERSION,services=[SERVICE]), 'unexpected packageinfo')
    need(app.get('id') == APP and app.get('version') == VERSION and app.get('type') == 'web' and app.get('main') == 'index.html' and app.get('icon') == 'icon.png' and not {'trustLevel','privileged','requiredPermissions'} & set(app), 'unexpected appinfo')
    svc, npm = obj(files[SP+'services.json']), obj(files[SP+'package.json'])
    need(svc['id'] == SERVICE and len(svc['services']) == 1 and svc['services'][0]['name'] == SERVICE and 'executable' not in svc and 'executable' not in svc['services'][0] and npm['name'] == SERVICE and npm['version'] == VERSION and 'scripts' not in npm, 'unexpected service')
    manifest = dict(app_id=APP, version=VERSION, appinfo_sha256=digest(files[AP+'appinfo.json']), worker_sha256=digest(files[WORKER]), supervisor_sha256=digest(files[SUPERVISOR]))
    return files, manifest


# This literal is the entire shared boot program, not input from an IPK, UI or LS2.
# Keeping one literal allows the installed hook to work even without the installer.
BOOT_CORE = r'''from contextlib import contextmanager
import hashlib, os, stat, subprocess, sys, time
from pathlib import Path, PurePosixPath
RUNTIME = '/var/lib/gamepad-mapper-runtime'
HOOK_DIR = '/var/lib/webosbrew/init.d'
HOOK = HOOK_DIR + '/65-gamepad-mapper'
STATUS = '/run/gamepad-mapper-runtime'
UNIT = 'gamepad-mapper-runtime.service'
ENV = {'PATH':'/usr/bin:/bin','LC_ALL':'C'}


def check(ok, why):
    if not ok:
        raise ValueError(why)


def preflight():
    check(sys.platform == 'linux' and os.getuid() == os.geteuid() == 0, 'an existing Linux root administration session is required')
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, 'use /usr/bin/python3 -I -S -B')
    os.umask(0o077)
    os.chdir('/')
    os.environ.clear()
    os.environ.update(ENV)


class BootHost:
    def path(self, logical):
        return Path(logical)

    def ownership(self, info, mode):
        check(info.st_uid == info.st_gid == 0 and not info.st_mode & 0o022 and (mode is None or stat.S_IMODE(info.st_mode) == mode), 'unsafe ownership/mode')

    def directory(self, logical, mode=None):
        logical = PurePosixPath(logical)
        for part in list(reversed(logical.parents)) + [logical]:
            st = self.path(str(part)).lstat()
            check(stat.S_ISDIR(st.st_mode),'not a real directory: '+str(part))
            self.ownership(st, mode if part == logical else None)

    def pinned(self, path, mode, expected=None):
        st = path.lstat()
        check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= 1024*1024,'unsafe file: '+str(path))
        self.ownership(st, mode)
        if expected is not None:
            check(hashlib.sha256(path.read_bytes()).hexdigest() == expected,'hash differs: '+str(path))

    @contextmanager
    def lock(self, logical):
        import fcntl
        self.directory(logical)
        fd = os.open(str(self.path(logical)), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def run(self, argv, timeout=15, ok=(0,)):
        p = subprocess.run(argv, cwd='/', env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        check(p.returncode in ok, '%s failed (%s): %s' % (argv[0],p.returncode,p.stderr[-1200:].decode('utf-8','replace')))
        return p.stdout

    def state(self):
        props = ('Id','LoadState','ActiveState','SubState','Transient','Description','KillMode','MainPID','FragmentPath','DropInPaths')
        raw = self.run(['/bin/systemctl','show','--all','--property='+','.join(props),UNIT],ok=(0,4))
        fields = dict(line.split('=',1) for line in raw.decode().splitlines() if '=' in line)
        check(fields.get('Id') == UNIT and fields.get('LoadState'), 'cannot identify systemd unit')
        if fields['LoadState'] == 'not-found':
            check(fields.get('ActiveState') == 'inactive', 'unresolved unit still active')
            return None
        return fields

    def start_unit(self, tag):
        self.run(['/usr/bin/systemd-run','--unit='+UNIT,'--description='+tag,'--collect','--service-type=exec',
                  '--property=KillMode=control-group','--property=TimeoutStopSec=5s','--property=Restart=on-failure',
                  '--property=RestartSec=5s','--property=NoNewPrivileges=yes','--property=UMask=0077',
                  '/usr/bin/python3','-I','-S','-B',RUNTIME+'/runtime_supervisor.py'])

    def stop_unit(self):
        self.run(['/bin/systemctl','stop',UNIT],timeout=18)


def owned(state, tag):
    check(state.get('LoadState') == 'loaded' and state.get('Description') == tag and state.get('Transient') == 'yes' and
          state.get('FragmentPath') == '/run/systemd/transient/'+UNIT and state.get('DropInPaths') == '' and state.get('KillMode') == 'control-group', 'unit collision; not touching it')


def boot(h, pins, tag):
    with h.lock(HOOK_DIR):
        h.directory(HOOK_DIR)
        h.pinned(h.path(HOOK),0o700)  # rollback disables this exact slot under the same lock
        h.directory(RUNTIME,0o700)
        dest = h.path(RUNTIME)
        check({p.name for p in dest.iterdir()} == set(pins), 'runtime inventory differs')
        for n,v in pins.items():
            h.pinned(dest/n,0o400,v)
        s = h.state()
        if s is None:
            check(not os.path.lexists(h.path(STATUS)), 'unclaimed status directory')
            h.start_unit(tag)
            s = h.state()
        check(s is not None, 'unit not registered')
        owned(s,tag)
        check(s.get('ActiveState') == 'active' and s.get('SubState') == 'running' and int(s.get('MainPID','0')) > 0,'supervisor not running')
'''
exec(BOOT_CORE, globals())  # fixed installer source ONLY; the IPK is parsed exclusively as data
UI_BASE = '/media/developer/apps'
LEGACY_NAMES = (DATA - {SUPERVISOR}) | {AP+'app.js', AP+'style.css'}
# SHA of canonical JSON of every (path, sha256) in the historical 0.1.0 IPK.
# No previous package, sidecar, app-owned receipt or online service is an input.
LEGACY_PINS = '0996ff9c718e5f3259266d4c2a33337de2879893eed58622ed2b0181a7f79274'


def runtime_files(files, manifest):
    return {'worker.py':files[WORKER], 'runtime_supervisor.py':files[SUPERVISOR],
            'manifest.json':(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')}


def make_hook(pins, tag):
    program = (BOOT_CORE+'\nPINS = '+repr(dict(sorted(pins.items())))+'\nTAG = '+repr(tag)+
               "\nif __name__ == '__main__':\n    preflight()\n    boot(BootHost(), PINS, TAG)\n")
    return ("#!/bin/sh\nexec /usr/bin/python3 -I -S -B - <<'GAMEPAD_BOOT'\n"+program+'GAMEPAD_BOOT\n').encode('ascii')


class Host(BootHost):
    def syncdir(self, path):
        fd = os.open(str(path),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def write(self, path, data, mode):
        # All callers check a non-writable, root-owned parent. Publish only complete files.
        fd, tmp = tempfile.mkstemp(prefix='.gamepad-mapper-',dir=str(path.parent))
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(data); f.flush()
                if os.name == 'posix': os.fchmod(f.fileno(),mode)
                os.fsync(f.fileno())
            os.link(tmp,str(path))  # no replacement even if another admin created it
        finally:
            os.unlink(tmp)
        self.syncdir(path.parent)

    def registration(self):
        raw = self.run(['/usr/bin/luna-send','-n','1','luna://com.webos.applicationManager/listApps','{}'])
        reply = obj(raw)
        need(reply.get('returnValue') is True and isinstance(reply.get('apps'),list), 'SAM lookup failed')
        matches = [a for a in reply['apps'] if a['id'] == APP]
        if not matches:
            return None
        need(len(matches) == 1 and matches[0].get('folderPath') == UI_BASE+'/'+AP.rstrip('/'), 'wrong SAM installation path')
        return matches[0]['version']

    def read_ui(self, key):
        # The entire UI tree is untrusted. Walk and open pinned file descriptors, never
        # execute any of these bytes. O_PATH avoids opening devices even in a rename race.
        path = PurePosixPath(UI_BASE+'/'+key)
        flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
        fd = os.open('/', flags)
        try:
            for n in path.parts[1:-1]:
                nxt = os.open(n, flags, dir_fd=fd)
                os.close(fd); fd = nxt
            actual = os.open(path.name,os.O_PATH|os.O_NOFOLLOW,dir_fd=fd)
            try:
                s = os.fstat(actual)
                need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and 0 < s.st_size <= LIMIT,'invalid UI member: '+key)
                with open('/proc/self/fd/%d'%actual,'rb') as f:
                    data = f.read(s.st_size+1)
                now = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
                need(len(data) == s.st_size and (s.st_dev,s.st_ino,s.st_ctime_ns) == (now.st_dev,now.st_ino,now.st_ctime_ns), 'UI member changed: '+key)
                return data
            finally:
                os.close(actual)
        finally:
            os.close(fd)

    def publish_ui(self, ipk):
        args = dict(id=APP,ipkUrl=str(ipk),subscribe=True)
        # -i gives compact JSON events per line. Read until the final installer state,
        # not merely an LS2 acknowledgement. No shell, user-selected method or server.
        import select
        proc = subprocess.Popen(['/usr/bin/luna-send','-i','luna://com.webos.appInstallService/dev/install',json.dumps(args)],
                                cwd='/',env=ENV,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            end, buf = time.monotonic()+90, b''
            while True:
                left = end-time.monotonic()
                need(left > 0 and select.select([proc.stdout],[],[],left)[0], 'appInstallService timed out; registration may still change')
                chunk = os.read(proc.stdout.fileno(),8192)
                need(chunk, 'installer stream ended without successful final state')
                buf += chunk
                need(len(buf) < 65536, 'oversized LS2 response')
                while b'\n' in buf:
                    line, buf = buf.split(b'\n',1)
                    if not line.strip(): continue
                    if install_event(line):
                        return
        finally:
            if proc.poll() is None: proc.kill()
            proc.wait(timeout=3); proc.stdout.close()

    def policy(self):
        reply = obj(self.run(['/usr/bin/luna-send','-n','1','luna://'+SERVICE+'/getPolicy','{}']))
        need(reply.get('returnValue') is True and type(reply.get('enabled')) is bool, 'preference service not ready')
        return reply['enabled']

    def invoke(self, pins, tag):
        self.run([str(self.path(HOOK))],timeout=30)

    def boottime(self):
        return time.clock_gettime(7)  # Linux CLOCK_BOOTTIME, also on minimal Python builds

    def status_ready(self, enabled):
        path = self.path(STATUS)/'status.json'
        try:
            self.directory(STATUS,0o755); self.pinned(path,0o644)
            need(path.stat().st_size <= 4096, 'oversized telemetry')
            r = obj(path.read_bytes())
        except FileNotFoundError:
            return False
        return (isinstance(r,dict) and set(r) == {'schema','state','worker_pid','boottime_s'} and type(r['schema']) is int and r['schema'] == 1 and
                type(r['boottime_s']) in (int,float) and 0 <= self.boottime()-r['boottime_s'] <= 30 and
                ((not enabled and r['state'] == 'off' and r['worker_pid'] is None) or
                 (enabled and r['state'] == 'running' and type(r['worker_pid']) is int and r['worker_pid'] > 0)))


def attest_ui(h, hashes):
    for key, expected in sorted(hashes.items()):
        need(digest(h.read_ui(key)) == expected,'installed SHA-256 differs: '+key)


def cleanup(h, pins, tag, hook, created=False):
    with h.lock(HOOK_DIR):
        dest, script = h.path(RUNTIME), h.path(HOOK)
        if os.path.lexists(script):
            h.pinned(script,0o700,digest(hook)); script.unlink(); h.syncdir(script.parent); created = True
        s = h.state()
        if s is not None:
            owned(s,tag)
            created = True
            h.stop_unit()
            for attempt in range(31):
                if h.state() is None: break
                if attempt < 30: time.sleep(0.1)
            else: raise ValueError('unit not collected; runtime retained')
        if os.path.lexists(dest):
            h.directory(RUNTIME,0o700)
            if not created:
                need((dest/'manifest.json').exists(), 'unclaimed runtime directory')
                h.pinned(dest/'manifest.json',0o400,pins['manifest.json'])
        status = h.path(STATUS)
        if os.path.lexists(status):
            h.directory(STATUS,0o755)
            need(os.path.lexists(dest) and {p.name for p in status.iterdir()} <= {'status.json','.pending'}, 'refusing to remove unclaimed status')
            for p in status.iterdir():
                st = p.lstat()
                need(st.st_size <= 4096,'unrecognized status file')
                h.pinned(p,0o600 if p.name == '.pending' and stat.S_IMODE(st.st_mode) == 0o600 else 0o644)
            for p in status.iterdir(): p.unlink()
            status.rmdir(); h.syncdir(status.parent)
        if os.path.lexists(dest):
            h.directory(RUNTIME,0o700)
            names = {p.name for p in dest.iterdir()}
            need(names <= set(pins),'foreign runtime file; retained')
            for n in names: h.pinned(dest/n,0o400,pins[n])
            for n in names: (dest/n).unlink()
            dest.rmdir(); h.syncdir(dest.parent)
        need(not any(os.path.lexists(h.path(k)) for k in (HOOK,RUNTIME,STATUS)) and h.state() is None,'rollback not verified')


def transaction(action, h, blob, files, manifest):
    protected = runtime_files(files,manifest)
    pins = {k:digest(v) for k,v in protected.items()}
    tag = 'Gamepad Mapper '+VERSION+' '+digest(blob)
    hook = make_hook(pins,tag)
    ui = {k:digest(v) for k,v in files.items()}
    with h.lock('/var/lib'):
        for d in ('/var/lib',HOOK_DIR,'/run'): h.directory(d)
        dest, script = h.path(RUNTIME), h.path(HOOK)
        if action == 'rollback':
            return cleanup(h,pins,tag,hook)
        need(action == 'install','unexpected action')
        existing = os.path.lexists(dest) or os.path.lexists(script)
        if existing:
            h.directory(RUNTIME,0o700); h.pinned(script,0o700,digest(hook))
            need({p.name for p in dest.iterdir()} == set(pins),'incomplete runtime; run rollback first')
            for n,v in pins.items(): h.pinned(dest/n,0o400,v)
        state = h.state()
        if state is not None:
            need(existing,'unit already present'); owned(state,tag)
        else:
            need(not os.path.lexists(h.path(STATUS)),'unclaimed volatile directory')
        # If a managed runtime already exists, only an exact reinstall is idempotent.
        # Never overwrite an unrelated version or remove an app and its DB8 preferences.
        claimed = existing
        try:
            version = h.registration()
            need(not existing or version == VERSION, 'managed UI changed; rollback runtime first')
            need(version in (None, '0.1.0', VERSION),'unexpected installed version')
            if version is None:
                for root in (AP.rstrip('/'), SP.rstrip('/'), str(PurePosixPath(PK).parent)):
                    need(not os.path.lexists(h.path(UI_BASE+'/'+root)),'unregistered installation tree: '+root)
            if version == '0.1.0':
                hashes = {k:digest(h.read_ui(k)) for k in sorted(LEGACY_NAMES)}
                need(digest(json.dumps(hashes,sort_keys=True,separators=(',',':')).encode('ascii')) == LEGACY_PINS, 'legacy UI/service/package differs; not upgrading')
                need(h.policy() is False,'set the existing UI to OFF before upgrade')
            if version != VERSION:
                with tempfile.TemporaryDirectory(prefix='gamepad-ipk-',dir=str(h.path('/run'))) as t:
                    staged = Path(t)/(APP+'_'+VERSION+'_all.ipk')
                    h.write(staged,blob,0o444)
                    if os.name == 'posix': os.chmod(t,0o755)
                    need(digest(staged.read_bytes()) == digest(blob),'staged IPK readback differs')
                    h.publish_ui(staged)
                for attempt in range(31):
                    if h.registration() == VERSION: break
                    if attempt < 30: time.sleep(0.25)
            need(h.registration() == VERSION,'SAM registration/version not confirmed')
            attest_ui(h,ui)
            enabled = h.policy()  # verify actual activation of this fixed, read-only service method
            need(existing or enabled is False,'set UI to OFF before provisioning the managed runtime')
            if not existing:
                dest.mkdir(mode=0o700); claimed = True; h.syncdir(dest.parent)
                h.directory(RUNTIME,0o700)
                for n in ('manifest.json','worker.py','runtime_supervisor.py'):
                    h.write(dest/n,protected[n],0o400); h.pinned(dest/n,0o400,pins[n])
                h.write(script,hook,0o700); h.pinned(script,0o700,digest(hook))
            h.invoke(pins,tag)
            for attempt in range(65):
                if h.status_ready(enabled): break
                if attempt < 64: time.sleep(0.25)
            else: raise ValueError('no fresh, policy-confirmed supervisor status; disabling runtime')
            s = h.state(); need(s is not None,'missing unit after hook'); owned(s,tag)
            need(s.get('ActiveState') == 'active' and s.get('SubState') == 'running' and int(s.get('MainPID','0')) > 0,'supervisor not active after hook')
            need(h.registration() == VERSION, 'registration drift'); attest_ui(h,ui)
        except BaseException as error:
            if not claimed: raise
            try: cleanup(h,pins,tag,hook,created=claimed)
            except Exception as recovery:
                raise RuntimeError('Deployment failed (%s); rollback incomplete (%s). Repeat rollback with the same verified bundle; inspect unknown objects manually.'%(error,recovery)) from error
            raise


def administer(action, blob, files, manifest):
    preflight()
    transaction(action,Host(),blob,files,manifest)
    print('Verified: '+action+'. UI/preferences are managed independently by webOS.')


def main():
    args = sys.argv[1:]
    need(args and args[0] in ('inspect','install','rollback'), 'action: inspect | install | rollback')
    if EMBEDDED is None:
        need(len(args) == 3, 'usage: ACTION path/to/ipk EXTERNAL_IPK_SHA256')
        blob = read_ipk(args[1])
    else:
        need(len(args) == 2, 'usage: ACTION EXTERNAL_IPK_SHA256')
        blob = base64.b64decode(EMBEDDED, validate=True)
    files, manifest = inspect(blob, args[-1])
    if args[0] == 'inspect':
        print(json.dumps(dict(ipk_sha256=digest(blob), manifest=manifest, payload={k:digest(v) for k,v in files.items()}), sort_keys=True))
    else:
        administer(args[0], blob, files, manifest)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, KeyError, OSError, subprocess.SubprocessError, tarfile.TarError, zlib.error) as exc:
        sys.exit('Gamepad Mapper: '+str(exc))
