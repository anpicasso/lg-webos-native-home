"""Foreground lifecycle service, Linux/Python 3.8. No CLI, input, listeners or policy writes.

Administrator provisions/pins the three root:0400 files under RUNTIME (root:0700),
verifies the interpreter and supervisor *before exec*, and runs, in its own systemd
unit (KillMode=control-group, TimeoutStopSec>=5, no untrusted environment):
    /usr/bin/python3 -I -S -B /var/lib/gamepad-mapper-runtime/runtime_supervisor.py
Stop the unit before changing its files. All privileged code comes from this
snapshot or the system, never the installed app. The manifest pins raw SHA-256
bytes of appinfo.json, worker.py and runtime_supervisor.py, plus app_id/version.
The installed app identity is its fixed directory, appinfo and companion/worker.py;
these are read only as data. Failure closes the gate; no fallback to a PID file,
previous ON, external host, arbitrary command, or repair of privileges/paths.

Boot and inactive probes query durable getPolicy before opening input (8s cold
budget; no buffered button). OFF polls only after 60s: the first ON may take up to
one interval plus its query. With a child, audit integrity/liveness at 1s and
query policy every 3s (0.7s warm budget). A fresh probe follows a 15s fault
backoff. This avoids changes to setPolicy, a bus monitor, and short OFF keepalives.
These are scheduling intervals, not hard real-time exclusion. The independently
verified worker still checks policy, power, age and foreground per press.

Read-only telemetry: /run/gamepad-mapper-runtime/status.json (root:0644 in
root:0755); JSON {schema:1,state,worker_pid,boottime_s}. states: off (confirmed),
blocked (fault or starting), running (observed child only, NOT a connected pad
or permission to emit), stopped (orderly exit). Only running has a positive PID.
Use same-boot CLOCK_BOOTTIME age in [0,30]s; missing/invalid/stale means unknown.
No IDs of foreground apps, mappings, button data, or logs per poll.
"""

from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
import re
import select
import signal
import stat
import subprocess
import sys
import time

APP_ID = 'org.homebrew.gamepadmapper'
VERSION = '0.2.0'
RUNTIME = '/var/lib/gamepad-mapper-runtime'
APP = '/media/developer/apps/usr/palm/applications/' + APP_ID
RUNTIME_FILES = {'manifest.json', 'worker.py', 'runtime_supervisor.py'}
MAX_SOURCE = 1024 * 1024


def require(ok):
    if not ok:
        raise ValueError('unverified data or permissions')


def json_object(data):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out)
            out[key] = value
        return out
    obj = json.loads(data.decode('utf-8'), object_pairs_hook=unique,
                     parse_constant=lambda _: require(False))
    require(type(obj) is dict)
    return obj


def sha(data):
    return hashlib.sha256(data).hexdigest()


def attest(manifest, appinfo, packaged, worker, supervisor):
    expected = dict(app_id=APP_ID, version=VERSION, appinfo_sha256=sha(appinfo),
                    worker_sha256=sha(worker), supervisor_sha256=sha(supervisor))
    require(json_object(manifest) == expected and sha(packaged) == expected['worker_sha256'])
    info = json_object(appinfo)
    require(info.get('id') == APP_ID and info.get('version') == VERSION)


def dir_safety(s, mode):
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022)
    require(mode is None or stat.S_IMODE(s.st_mode) == mode)


def file_safety(s, limit, private):
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and 0 < s.st_size <= limit)
    if private:
        require(s.st_uid == 0 and stat.S_IMODE(s.st_mode) == 0o400)


def identity(s):
    return s.st_dev, s.st_ino, s.st_ctime_ns, s.st_size


@contextmanager
def directory(path, trusted, mode=None):
    # Component-by-component: even writable app parents must be real directories.
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    with ExitStack() as stack:
        fd = os.open('/', flags)
        stack.callback(os.close, fd)
        dir_safety(os.fstat(fd), None)
        for part in path.strip('/').split('/'):
            fd = os.open(part, flags, dir_fd=fd)
            stack.callback(os.close, fd)
            if trusted:
                dir_safety(os.fstat(fd), None)
        if mode is not None:
            dir_safety(os.fstat(fd), mode)
        yield fd


def read_at(folder, name, limit, private):
    # Linux O_PATH pins the object without opening a device/FIFO, even in a rename race.
    fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=folder)
    try:
        s = os.fstat(fd)
        file_safety(s, limit, private)
        with open('/proc/self/fd/%d' % fd, 'rb') as f:
            data = f.read(s.st_size + 1)
        require(len(data) == s.st_size and identity(os.fstat(fd)) == identity(s) and
                identity(os.stat(name, dir_fd=folder, follow_symlinks=False)) == identity(s))
        return data, identity(s)
    finally:
        os.close(fd)


def protected_images():
    with directory(RUNTIME, True, 0o700) as d:
        require(set(os.listdir(d)) == RUNTIME_FILES)
        manifest, m = read_at(d, 'manifest.json', 4096, True)
        worker, w = read_at(d, 'worker.py', MAX_SOURCE, True)
        supervisor, s = read_at(d, 'runtime_supervisor.py', MAX_SOURCE, True)
        return manifest, worker, supervisor, (identity(os.fstat(d)), m, w, s)


class Installation:
    def __init__(self):
        # Never adopt a newly provisioned runtime without an administrator's service restart.
        manifest, _, _, self.root_identity = protected_images()
        self.pin = sha(manifest)

    def __call__(self):
        manifest, worker, supervisor, root_identity = protected_images()
        require(root_identity == self.root_identity and sha(manifest) == self.pin)
        with directory(APP, False) as d:
            app_info, a = read_at(d, 'appinfo.json', 65536, False)
            companion = os.open('companion', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=d)
            try:
                packaged, p = read_at(companion, 'worker.py', MAX_SOURCE, False)
                attest(manifest, app_info, packaged, worker, supervisor)
                return identity(os.fstat(d)), identity(os.fstat(companion)), a, p
            finally:
                os.close(companion)


COLD_TIMEOUT, WARM_TIMEOUT = 8.0, 0.7
ENV = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}
POLICY = 'luna://org.homebrew.gamepadmapper.service/getPolicy'
ACTIONS = set(('UP DOWN LEFT RIGHT OK BACK HOME SETTINGS INPUT VOLUP VOLDOWN MUTE CHUP CHDOWN '
               'PLAYPAUSE PREVIOUS NEXT GUIDE RED GREEN YELLOW BLUE').split()) | {
                   'DIGIT%d' % i for i in range(10)}
BINDINGS = {str(i) for i in range(304, 318)}
MAX_REPLY = 32768


def boot_clock():
    return time.clock_gettime(7)  # Linux CLOCK_BOOTTIME, includes suspend


def parse_policy(raw):
    obj = json_object(raw)
    require(set(obj) == {'returnValue', 'enabled', 'excluded', 'bindings'} and
            obj['returnValue'] is True and type(obj['enabled']) is bool)
    excluded, bindings = obj['excluded'], obj['bindings']
    require(isinstance(excluded, list) and len(excluded) <= 256 and all(
        type(i) is str and re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,127}', i) for i in excluded))
    require(len(set(excluded)) == len(excluded) and type(bindings) is dict and
            all(k in BINDINGS and type(v) is str and v in ACTIONS for k, v in bindings.items()))
    return obj['enabled']


def launch_worker():
    return subprocess.Popen(['/usr/bin/python3', '-I', '-S', '-B', RUNTIME + '/worker.py'],
                            cwd='/', env=ENV, shell=False, close_fds=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def collect(child, deadline, stop_fd):
    fd = child.stdout.fileno()
    buf = bytearray()
    while True:
        left = deadline - boot_clock()
        if left <= 0:
            raise TimeoutError()
        ready = select.select([stop_fd, fd], [], [], left)[0]
        if stop_fd in ready or fd not in ready or boot_clock() >= deadline:
            raise TimeoutError()
        block = os.read(fd, min(4096, MAX_REPLY + 1 - len(buf)))
        if not block:
            # A closed pipe is not proof that the LS2 client exited. Keep shutdown
            # interruptible even if the client closes stdout and then stalls.
            result = child.poll()
            while result is None:
                left = deadline - boot_clock()
                if left <= 0 or select.select([stop_fd], [], [], min(left, 0.05))[0]:
                    raise TimeoutError()
                result = child.poll()
            require(result == 0 and boot_clock() < deadline)
            return bytes(buf)
        buf.extend(block)
        require(len(buf) <= MAX_REPLY)


def read_policy(timeout, stop_fd):
    child = None
    try:
        deadline = boot_clock() + timeout
        child = subprocess.Popen(['/usr/bin/luna-send', '-n', '1', POLICY, '{}'],
                                 cwd='/', env=ENV, shell=False, close_fds=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return parse_policy(collect(child, deadline, stop_fd))
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        return None
    finally:
        if child is not None:
            child.stdout.close()
            if child.poll() is None:
                child.kill()
                child.wait(timeout=1)

OFF_PERIOD, ON_PERIOD, RETRY = 60.0, 3.0, 15.0


class Supervisor:
    def __init__(self, inspect, policy, launch, clock, stopping):
        self.inspect, self.policy, self.launch = inspect, policy, launch
        self.clock, self.stopping = clock, stopping
        self.next_probe = 0.0
        self.child = None
        self.token = None
        self.state = 'blocked'

    def stand_down(self, state):
        if self.child is not None:
            if self.child.poll() is None:
                self.child.terminate()
                try:
                    self.child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait(timeout=1)  # on failure let systemd clean its control group
            self.child = None
        self.token = None
        self.state = state
        self.next_probe = self.clock() + (OFF_PERIOD if state == 'off' else RETRY)
        return state

    def tick(self):
        if self.stopping():
            return self.stand_down('stopped')
        if self.child is not None and self.child.poll() is not None:
            return self.stand_down('blocked')
        due = self.clock() >= self.next_probe
        if not due and self.child is None:
            return self.state
        try:
            token = self.inspect()
            if token is None or (self.child is not None and token != self.token):
                return self.stand_down('blocked')
            if not due:
                return self.state
            enabled = self.policy(COLD_TIMEOUT if self.child is None else WARM_TIMEOUT)
            if self.stopping():
                return self.stand_down('stopped')
            if enabled is False:
                return self.stand_down('off')
            if enabled is not True or self.inspect() != token:
                return self.stand_down('blocked')
            if self.child is None and not self.stopping():
                self.child = self.launch()
                if self.child.poll() is not None:
                    return self.stand_down('blocked')
                self.token = token
            if self.stopping():
                return self.stand_down('stopped')
        except (OSError, ValueError, RecursionError):
            return self.stand_down('blocked')
        self.state = 'running'
        self.next_probe = self.clock() + ON_PERIOD
        return self.state


# Observer-only tmpfs status: heartbeat every 10s. Readers must reject age outside
# [0,30] seconds on CLOCK_BOOTTIME (/proc/uptime). Never read this file to start a child.
STATUS_NAME = 'gamepad-mapper-runtime'
HEARTBEAT = 10.0


def status_record(state, pid, stamp):
    require(state in ('running', 'off', 'blocked', 'stopped'))
    require((type(pid) is int and pid > 0) if state == 'running' else pid is None)
    return dict(schema=1, state=state, worker_pid=pid, boottime_s=stamp)


def publish(d, record):
    dir_safety(os.fstat(d), 0o755)
    for name in ('status.json', '.pending'):
        try:
            s = os.stat(name, dir_fd=d, follow_symlinks=False)
        except FileNotFoundError:
            continue
        require(stat.S_ISREG(s.st_mode) and s.st_uid == 0 and s.st_nlink == 1 and
                s.st_size <= 4096 and stat.S_IMODE(s.st_mode) in ((0o600, 0o644)
                if name == '.pending' else (0o644,)))
        if name == '.pending':  # previous interruption; lock held; remove only our exact staging slot
            os.unlink(name, dir_fd=d)
    fd = os.open('.pending', os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=d)
    with os.fdopen(fd, 'wb') as f:
        f.write(json.dumps(record, separators=(',', ':'), allow_nan=False).encode('ascii') + b'\n')
        f.flush()
        os.fchmod(fd, 0o644)
    os.replace('.pending', 'status.json', src_dir_fd=d, dst_dir_fd=d)


@contextmanager
def status_directory():
    import fcntl
    with directory('/run', True) as parent:
        try:
            os.mkdir(STATUS_NAME, 0o755, dir_fd=parent)
        except FileExistsError:
            pass
        fd = os.open(STATUS_NAME, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            dir_safety(os.fstat(fd), 0o755)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield fd
        finally:
            os.close(fd)


def run_loop(s, wait, report):
    def record():
        return status_record(s.state, s.child.pid if s.child is not None else None, s.clock())
    last = record()
    report(last)  # supersede stale telemetry before the first, possibly cold LS2 query
    try:
        while not s.stopping():
            s.tick()
            if s.stopping():
                break
            current = record()
            if (current['state'] != last['state'] or current['worker_pid'] != last['worker_pid'] or
                    current['boottime_s'] >= last['boottime_s'] + HEARTBEAT):
                report(current)
                last = current
            deadline = min(last['boottime_s'] + HEARTBEAT, s.next_probe)
            if s.child is not None:
                deadline = min(deadline, s.clock() + 1.0)  # active-only integrity/liveness check
            wait(max(0.0, deadline - s.clock()))
    finally:
        s.stand_down('stopped')
        report(record())


@contextmanager
def stop_signals():
    # A self-pipe interrupts idle waits AND cold LS2 reads. Never raise from a handler
    # between Popen and assigning its child handle; no periodic idle wakeups for signals.
    r, w = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
    stopped = False
    def stop(_signum, _frame):
        nonlocal stopped
        if not stopped:
            stopped = True
            os.write(w, b'!')
    with ExitStack() as stack:
        stack.callback(os.close, r)
        stack.callback(os.close, w)
        for sig in (signal.SIGTERM, signal.SIGINT):
            old = signal.signal(sig, stop)
            stack.callback(signal.signal, sig, old)
        yield r, lambda: stopped


def main():
    try:
        require(sys.platform == 'linux' and not sys.argv[1:] and
                __file__ == RUNTIME + '/runtime_supervisor.py' and os.getuid() == os.geteuid() == 0 and
                sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        os.chdir('/')
        os.umask(0o022)
        os.environ.clear()
        os.environ.update(ENV)
        with stop_signals() as (stop_fd, stopping), status_directory() as d:
            s = Supervisor(Installation(), lambda timeout: read_policy(timeout, stop_fd),
                           launch_worker, boot_clock, stopping)
            run_loop(s, lambda timeout: select.select([stop_fd], [], [], timeout),
                     lambda record: publish(d, record))
        return 0
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        print('Gamepad Mapper: runtime unavailable; stopping.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
