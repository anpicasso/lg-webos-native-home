"""Gamepad Mapper: a Linux evdev -> dedicated uinput keyboard, no grabs or service writes."""
import json
import os
import re
import select
import stat
import struct
import subprocess
import sys
import time
from contextlib import closing

if sys.platform == 'linux':
    import fcntl
else:
    fcntl = None   # only the offline check and synthetic-boundary tests are portable

POLICY = 'luna://org.homebrew.gamepadmapper.service/getPolicy'
POWER = 'luna://com.webos.service.tvpower/power/getPowerState'
FOREGROUND = 'luna://com.webos.applicationManager/getForegroundAppInfo'
HOTARU = 'com.renjfk.hotaru'


# Standard Linux keycodes only; none is validated through a virtual keyboard on LG.
# BACK uses KEY_PREVIOUS (412), effective on this TV's physical RCU route.
CODES = dict(UP=103, DOWN=108, LEFT=105, RIGHT=106, OK=28, BACK=412,
             HOME=172, SETTINGS=141, INPUT=241, VOLUP=115, VOLDOWN=114,
             MUTE=113, CHUP=402, CHDOWN=403, PLAYPAUSE=164, PREVIOUS=165,
             NEXT=163, GUIDE=365, RED=398, GREEN=399, YELLOW=400, BLUE=401)
CODES.update({'DIGIT%d' % n: (11 if not n else n + 1) for n in range(10)})
HATS = {(3, 16, -1): 'LEFT', (3, 16, 1): 'RIGHT',
        (3, 17, -1): 'UP', (3, 17, 1): 'DOWN'}
KEY_MAX = 0x2ff
APP_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')


def valid_id(value):
    return isinstance(value, str) and APP_ID.fullmatch(value) is not None


def success(reply):
    return isinstance(reply, dict) and reply.get('returnValue') is True


def app_id(reply):
    if success(reply) and valid_id(reply.get('appId')):
        return reply['appId']
    return None


def parse_policy(config):
    if not success(config) or type(config.get('enabled')) is not bool:
        return None
    excluded = config.get('excluded')
    if (not isinstance(excluded, list) or len(excluded) > 256 or
            not all(valid_id(x) for x in excluded)):
        return None
    bindings = config.get('bindings', {})
    if not isinstance(bindings, dict) or len(bindings) > 64:
        return None
    result = {305: 'OK', 306: 'BACK'}
    for code, action in bindings.items():
        if (not isinstance(code, str) or not re.fullmatch(r'[1-9][0-9]{0,2}', code)
                or int(code) > KEY_MAX or not isinstance(action, str) or action not in CODES):
            return None
        result[int(code)] = action
    return config['enabled'], excluded, result


def probe_policy():
    parsed = parse_policy(luna(POLICY))
    if parsed is None:
        print('getPolicy unavailable or invalid; mapping OFF')
        return 1
    print('getPolicy valid; global=%s' % ('ON' if parsed[0] else 'OFF'))
    return 0


def resolve(config, app, edge):
    parsed = parse_policy(config)
    if parsed is None:
        return None
    enabled, excluded, result = parsed
    if not enabled or app in excluded:
        return None
    typ, code, value = edge
    return result.get(code) if typ == 1 and value == 1 else HATS.get(edge)


def authorize(read, edge):
    # No cached positive OR negative decision. Avoid invoking other services when denied.
    app = app_id(read(FOREGROUND))
    if not app:
        return None
    action = resolve(read(POLICY), app, edge)
    if action is None:
        return None
    power = read(POWER)
    if not success(power) or power.get('state') != 'Active':
        return None
    return action if app_id(read(FOREGROUND)) == app else None

MAX_AGE = 0.45              # seconds, including time spent in all reads
MIN_INTERVAL = 0.065        # cap even input-triggered failed requests


class LostSync(OSError):
    pass


class Mapper:
    """Snapshot physical state at attach; emit taps, never persistent virtual holds."""
    def __init__(self, decide, emit, clock, alive, held, hats):
        self.decide, self.emit = decide, emit
        self.clock, self.alive = clock, alive
        self.held, self.hats = set(held), dict(hats)
        self.watermark = clock()
        self.next_check = self.watermark
        self.pending = None

    def feed(self, stamp, typ, code, value):
        if typ == 0:
            if code == 3:    # SYN_DROPPED: pump discards through next SYN_REPORT.
                self.pending = None
                raise LostSync('evdev lost synchronization')
            if code == 0:
                self.commit()
            return
        if typ == 1 and 0 < code <= KEY_MAX:
            if value == 0:
                self.held.discard(code)
                return
            if value != 1 or code in self.held:
                return
            self.held.add(code)
        elif typ == 3 and code in (16, 17) and value in (-1, 0, 1):
            old = self.hats[code]
            self.hats[code] = value
            if not value or value == old:
                return
        else:
            return
        if self.pending is None:
            self.pending = (stamp, (typ, code, value))

    def commit(self):
        candidate, self.pending = self.pending, None
        if candidate is None:
            return
        stamp, edge = candidate
        now = self.clock()
        if stamp <= self.watermark or not 0 <= now - stamp <= MAX_AGE or now < self.next_check:
            return
        self.next_check = now + MIN_INTERVAL
        action = self.decide(edge)
        self.watermark = self.clock()   # sacrifice any presses queued during authorization
        if action in CODES and 0 <= self.watermark - stamp <= MAX_AGE and self.alive():
            self.emit(action)

MAX_REPLY = 32768
CALL_TIMEOUT = 0.4


def bounded_reply(child, deadline, ready=select.select, read=os.read, clock=time.monotonic):
    fd = child.stdout.fileno()
    buf = bytearray()
    while True:
        remaining = deadline - clock()
        if remaining <= 0 or not ready([fd], [], [], remaining)[0]:
            raise TimeoutError('LS2 timeout')
        block = read(fd, min(4096, MAX_REPLY + 1 - len(buf)))
        if not block:
            return bytes(buf)
        buf.extend(block)
        if len(buf) > MAX_REPLY:
            raise ValueError('LS2 reply too large')


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate JSON key')
        obj[key] = value
    return obj


def invalid_constant(_):
    raise ValueError('not JSON')


def luna(uri):
    if uri not in (POLICY, FOREGROUND, POWER):
        return None
    child = None
    try:
        deadline = time.monotonic() + CALL_TIMEOUT
        child = subprocess.Popen(['/usr/bin/luna-send', '-n', '1', uri, '{}'], cwd='/',
                                 env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}, shell=False,
                                 close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
        raw = bounded_reply(child, deadline)
        if child.wait(timeout=max(0, deadline - time.monotonic())) != 0:
            return None
        obj = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields,
                         parse_constant=invalid_constant)
        return obj if isinstance(obj, dict) else None
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        return None
    finally:
        if child is not None:
            child.stdout.close()
            if child.poll() is None:
                child.kill()
                child.wait()

# ARM/x86 Linux asm-generic ioctl ABI; little endian only. No evdev output API.
NAME = 'DualSense Wireless Controller'
IDENTITY = (5, 0x054c, 0x0ce6)
EVENT = struct.Struct('@llHHi')
CLOCK_BOOTTIME = 7
UINPUT_SETUP = struct.Struct('=4H80sI')


def control(fd, request, arg):
    return fcntl.ioctl(fd, request, arg)


def evget(fd, nr, size):
    buffer = bytearray(size)
    control(fd, (2 << 30) | (size << 16) | (ord('E') << 8) | nr, buffer)
    return bytes(buffer)


def attr(path):
    with open(path, 'r', encoding='ascii') as f:
        data = f.read(129)
    if len(data) > 128:
        raise ValueError('invalid sysfs attribute')
    return data.rstrip('\n')


def candidates():
    root = '/sys/class/input/'
    for name in sorted(os.listdir(root)):
        if not re.fullmatch('event[0-9]{1,6}', name):
            continue
        dev = root + name + '/device/'
        try:
            if (tuple(attr(dev + 'id/' + k) for k in ('bustype','vendor','product')) !=
                    ('0005','054c','0ce6') or attr(dev + 'name') != NAME):
                continue
            number = attr(root + name + '/dev')
            if re.fullmatch(r'13:[0-9]{1,7}', number):
                yield '/dev/input/' + name, (13, int(number[3:]))
        except (OSError, ValueError):
            continue


def open_node(path, access, numbers):
    """Verify kernel device number both before open and on the actual descriptor."""
    def correct(metadata):
        return (stat.S_ISCHR(metadata.st_mode) and
                (os.major(metadata.st_rdev), os.minor(metadata.st_rdev)) == numbers)
    if not correct(os.lstat(path)):
        raise OSError('wrong device node')
    fd = os.open(path, access | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        if not correct(os.fstat(fd)):
            raise OSError('device node changed')
        return fd
    except BaseException:
        os.close(fd)
        raise


def snapshot(fd):
    actual = struct.unpack('=4H', evget(fd, 2, 8))[:3]
    name = evget(fd, 6, 128).split(b'\x00', 1)[0]
    if actual != IDENTITY or name != NAME.encode('ascii'):
        raise OSError('identity mismatch')
    keys = int.from_bytes(evget(fd, 0x21, 96), 'little')
    axes = int.from_bytes(evget(fd, 0x23, 8), 'little')
    if not (keys >> 305 & 1 and keys >> 306 & 1 and axes >> 16 & 1 and axes >> 17 & 1):
        raise OSError('not gamepad interface')
    # Set clock just on this read-only evdev client; includes time in suspend.
    control(fd, 0x400445a0, struct.pack('=i', CLOCK_BOOTTIME))
    held_bits = int.from_bytes(evget(fd, 0x18, 96), 'little')   # EVIOCGKEY
    held = {n for n in range(1, KEY_MAX + 1) if held_bits >> n & 1}
    hats = {}
    for axis in (16, 17):
        val, lo, hi = struct.unpack('=6i', evget(fd, 0x40 + axis, 24))[:3]
        if (lo, hi) != (-1, 1) or val not in (-1, 0, 1):
            raise OSError('unsupported hat')
        hats[axis] = val
    return held, hats


class Keyboard:
    def __init__(self):
        self.fd = open_node('/dev/uinput', os.O_WRONLY, (10, 223))
        try:
            control(self.fd, 0x40045564, 1)      # UI_SET_EVBIT(EV_KEY), no EV_REP
            for key in sorted(set(CODES.values())):
                control(self.fd, 0x40045565, key)  # UI_SET_KEYBIT
            setup = UINPUT_SETUP.pack(6, 0, 0, 1, b'Gamepad Mapper virtual keyboard', 0)
            control(self.fd, 0x405c5503, setup)  # UI_DEV_SETUP: BUS_VIRTUAL
            control(self.fd, 0x5501, 0)          # UI_DEV_CREATE
        except BaseException:
            os.close(self.fd)
            raise

    def tap(self, action):
        if action not in CODES:
            raise ValueError('unsupported action')
        key = CODES[action]
        # Never keep the virtual key held until a later physical release/policy read.
        syn = EVENT.pack(0, 0, 0, 0, 0)
        data = EVENT.pack(0, 0, 1, key, 1) + syn + EVENT.pack(0, 0, 1, key, 0) + syn
        if os.write(self.fd, data) != len(data):
            raise OSError('short uinput write')  # session is destroyed; no retry of a partial tap

    def close(self):
        try:
            control(self.fd, 0x5502, 0)          # UI_DEV_DESTROY
        finally:
            os.close(self.fd)

def boot_clock():
    return time.clock_gettime(CLOCK_BOOTTIME)


def make_poll(fd):
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return poller


def pump(fd, held, hats, keyboard):
    poller = make_poll(fd)
    def alive():
        return not any(flags & (8 | 16 | 32) for _, flags in poller.poll(0))
    def fresh(keys, axes):
        return Mapper(lambda edge: authorize(luna, edge), keyboard.tap, boot_clock, alive, keys, axes)
    machine = fresh(held, hats)
    # Do not replay enumeration-time input while the compositor opens the new keyboard.
    machine.watermark += 0.5
    while True:
        events = poller.poll()              # block indefinitely while connected, no idle LS2 polls
        if any(flags & (8 | 16 | 32) for _, flags in events):
            return
        if not any(flags & 1 for _, flags in events):
            continue
        try:
            data = os.read(fd, EVENT.size * 64)
        except BlockingIOError:
            continue
        if not data:
            return
        if len(data) % EVENT.size:
            raise OSError('incomplete evdev record')
        for sec, usec, typ, code, value in EVENT.iter_unpack(data):
            if machine is None:
                if typ == 0 and code == 0:
                    machine = fresh(*snapshot(fd))
                    break  # discard remaining records from this already buffered read
                continue
            try:
                machine.feed(sec + usec / 1000000.0, typ, code, value)
            except LostSync:
                machine = None



def one_session():
    nodes = list(candidates())
    if len(nodes) != 1:
        return
    path, numbers = nodes[0]
    fd = open_node(path, os.O_RDONLY, numbers)
    try:
        held, hats = snapshot(fd)
        with closing(Keyboard()) as keyboard:
            pump(fd, held, hats, keyboard)
    finally:
        os.close(fd)


def main(args):
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        print('use python3 -I -B worker.py [--check]', file=sys.stderr)
        return 2
    if args == ['--check']:
        ok = (len(CODES) == 32 and len(set(CODES.values())) == 32 and
              all(0 < n <= KEY_MAX for n in CODES.values()) and UINPUT_SETUP.size == 92 and
              EVENT.size in (16, 24) and resolve({'returnValue': True, 'enabled': True,
                  'excluded': [HOTARU]}, 'example.app', (1, 305, 1)) == 'OK')
        print('offline check: %s; no device or bus opened' % ('OK' if ok else 'failed'))
        return 0 if ok else 1
    if args == ['--probe-policy'] and sys.platform == 'linux':
        return probe_policy()
    if args or sys.platform != 'linux' or sys.byteorder != 'little':
        print('requires little-endian Linux; usage: worker.py [--check|--probe-policy]', file=sys.stderr)
        return 2
    if os.uname().machine not in ('armv7l','armv8l','aarch64','x86_64','i386','i686'):
        print('unsupported ioctl ABI', file=sys.stderr)
        return 2
    import signal
    def stop(_signum, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            try:
                one_session()
            except OSError:
                pass                        # unplug, unavailable uinput or lost sync: stay OFF
            time.sleep(2)                   # disconnected/unavailable only
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))


