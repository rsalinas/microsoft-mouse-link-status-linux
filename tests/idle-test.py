#!/usr/bin/python3 -I
"""Guided test: mouse ON and untouched for a while (default 20 min).

Only LISTENS (no polling), except one GET_FEATURE 0x28 at start and end. Answers:
does the 2 s "21 14" heartbeat come on its own, and does the receiver report the
mouse as gone ("04") once the idle mouse falls asleep? Prints state changes and
any other report at once, and once a minute how long the mouse has been still.
Touching the mouse does not spoil the test: the longest still stretch is kept.

    sudo python3 -I tests/idle-test.py [minutes] | tee idle.log
"""
import fcntl, os, select, sys, time

VID, PID = "045E", "07A5"
DUR = float(sys.argv[1]) * 60 if len(sys.argv) > 1 else 20 * 60
HIDIOCGFEATURE = (3 << 30) | (4 << 16) | (ord("H") << 8) | 0x07


def find_receiver():
    """{usb interface number: /dev/hidrawN} for the receiver."""
    found = {}
    for h in sorted(os.listdir("/sys/class/hidraw")):
        dev = os.path.realpath(f"/sys/class/hidraw/{h}/device")  # .../1-2:1.<iface>/0003:045E:07A5.000N
        if os.path.basename(dev).startswith(f"0003:{VID}:{PID}."):
            found[int(os.path.dirname(dev).rsplit(".", 1)[1])] = f"/dev/{h}"
    return found


iface = find_receiver()
if 2 not in iface:
    sys.exit(f"no {VID.lower()}:{PID.lower()} receiver (interface 2) found")
fds = {os.open(path, os.O_RDWR): n for n, path in iface.items()}
status_fd = next(fd for fd, n in fds.items() if n == 2)


def linked(b):
    return f"{b:02x} ({'linked' if b & 0x10 else 'NOT LINKED'})"


def f28():
    buf = bytearray(4); buf[0] = 0x28
    fcntl.ioctl(status_fd, HIDIOCGFEATURE, buf)
    return linked(buf[1])


def mmss(x):
    return f"{int(x // 60)}:{int(x % 60):02d}"


def say(msg):
    print(f"{time.time() - t0:7.1f}s {time.strftime('%T')} {msg}", flush=True)


t0 = time.time()
print(f"\aIdle test, {DUR / 60:.0f} min. Leave the mouse ON and do NOT touch it until it says «Done».\n"
      "The keyboard is fine (unless it shares this receiver), and so is locking the session.", flush=True)
say(f"feature 0x28 at start: {f28()}")
state = None; beats = 0; last_beat = None; minute = 60
last_touch = 0.0; best = 0.0  # still = time since the last non-heartbeat report
while (el := time.time() - t0) < DUR:
    for fd in select.select(list(fds), [], [], max(0, min(minute, DUR) - el))[0]:
        r = os.read(fd, 64)
        if fds[fd] == 2 and r[0] == 0x21:
            beats += 1; last_beat = time.time() - t0
            if r[1] != state:
                say(f"STATE 0x21 -> {linked(r[1])}")
                state = r[1]
        else:
            now = time.time() - t0; best = max(best, now - last_touch)
            if now - last_touch > 2 or last_touch == 0.0:  # one line per touch, not one per report
                say(f"INPUT if{fds[fd]} {r.hex(' ')}  (mouse touched: still counter back to 0)")
            last_touch = now
    if time.time() - t0 >= minute:
        gap = f"last {time.time() - t0 - last_beat:.0f} s ago" if last_beat is not None else "none yet"
        still = time.time() - t0 - last_touch
        say(f"... still {mmss(still)} (best {mmss(max(best, still))}) | 0x21 heartbeats this minute: "
            f"{beats} ({gap}) | {(DUR - minute) / 60:.0f} min left")
        beats = 0; minute += 60
say(f"feature 0x28 at end: {f28()}")
say(f"Longest stretch with the mouse still: {mmss(max(best, time.time() - t0 - last_touch))}")
print("\aDone. You can touch the mouse now.", flush=True)
