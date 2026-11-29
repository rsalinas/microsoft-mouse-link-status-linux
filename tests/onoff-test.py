#!/usr/bin/python3 -I
"""Guided test (2.5 min): does the receiver notice when the mouse is switched off/on?

Every second it reads (GET_FEATURE only, never SET) the receiver's vendor feature
reports and prints only changes; meanwhile it prints every input report from all
three interfaces. It tells you itself, with a beep, when to switch the mouse off
and on, so events line up with what you did.

    sudo python3 -I tests/onoff-test.py | tee onoff.log
"""
import fcntl, os, select, sys, time

VID, PID = "045E", "07A5"
# Feature reports declared by the 045e:07a5 descriptors, per USB interface.
FEATURES = {1: (0x12, 0x17), 2: (0x20, 0x22, 0x23, 0x24, 0x25, 0x26, 0x28, 0xa2, 0xa3, 0xa4, 0xa5)}
N = 64  # ponytail: generous read size; the receiver returns as much as asked
HIDIOCGFEATURE = (3 << 30) | (N << 16) | (ord("H") << 8) | 0x07
# (second, instruction): what to do from that moment on
STEPS = [(0, "Leave the mouse ON and still."),
         (20, ">>> Switch the mouse OFF now <<<  (and leave it alone)"),
         (110, ">>> Switch the mouse ON now <<<  (without moving it)"),
         (150, None)]


def find_receiver():
    """{usb interface number: /dev/hidrawN} for the receiver."""
    found = {}
    for h in sorted(os.listdir("/sys/class/hidraw")):
        dev = os.path.realpath(f"/sys/class/hidraw/{h}/device")  # .../1-2:1.<iface>/0003:045E:07A5.000N
        if os.path.basename(dev).startswith(f"0003:{VID}:{PID}."):
            found[int(os.path.dirname(dev).rsplit(".", 1)[1])] = f"/dev/{h}"
    return found


iface = find_receiver()
if not iface:
    sys.exit(f"no {VID.lower()}:{PID.lower()} receiver found")
fds = {n: os.open(path, os.O_RDWR) for n, path in iface.items()}
print("Receiver interfaces:", ", ".join(f"{n}={p}" for n, p in sorted(iface.items())), flush=True)


def feature(n, rid):
    buf = bytearray(N); buf[0] = rid
    try:
        got = bytes(buf[:fcntl.ioctl(fds[n], HIDIOCGFEATURE, buf)])
        # 0x28 declares 3 data bytes; beyond them the receiver returns undocumented bytes: keep them out of logs
        return (got[:4] if rid == 0x28 else got).hex(" ")
    except OSError as e:
        return f"error {e.strerror}"


def say(el, msg):
    print(f"{el:6.1f}s {time.strftime('%T')} {msg}", flush=True)


print(f"Guided test, {STEPS[-1][0]} s. Follow the instructions printed here.", flush=True)
t0 = time.time(); last = {}; step = 0; tick = 0
while True:
    el = time.time() - t0
    if el >= STEPS[step][0]:
        msg = STEPS[step][1]
        if msg is None:
            break
        print("\a", end=""); say(el, f"===== {msg}")
        step += 1
    if el >= tick:  # once a second: features, and a countdown every 10 s
        for n, ids in FEATURES.items():
            if n not in fds:
                continue
            for rid in ids:
                v = feature(n, rid)
                if last.get((n, rid)) != v:
                    if (n, rid) in last or rid == 0x28:  # at start, show only 0x28
                        say(el, f"{'CHANGE ' if (n, rid) in last else 'initial'} if{n} feature {rid:#04x}: {v}")
                    last[(n, rid)] = v
        left = STEPS[step][0] - el
        if tick % 10 == 0 and left > 1:
            say(el, f"(next step in {left:.0f} s)")
        tick += 1
    for fd in select.select(list(fds.values()), [], [], max(0, tick - (time.time() - t0)))[0]:
        n = next(k for k, v in fds.items() if v == fd)
        say(time.time() - t0, f"INPUT   if{n} {os.read(fd, 64).hex(' ')}")
print("\aDone. You can touch the mouse now.", flush=True)
