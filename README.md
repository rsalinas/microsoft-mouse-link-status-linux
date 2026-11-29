# Is my Microsoft wireless mouse switched on? Ask the receiver (045e:07a5), on Linux

**TL;DR.** The Microsoft 2.4 GHz receiver `045e:07a5` ("Wireless Receiver 1461C")
tells the host whether its mouse is switched on, even while the mouse sits
untouched. Linux just doesn't show it anywhere: no `power_supply`, nothing in
UPower. You can read it from two vendor reports on **USB interface 2**:

- **Feature report `0x28`**: you can read it at any time with `HIDIOCGFEATURE`.
  In **byte 1, bit `0x10`**, set means the mouse is on and linked, and clear
  means it is off.
- **Input report `0x21`**: the receiver sends it by itself. You get
  `21 14 00 00` **every 2 s** while the mouse is on, and a single `21 04 00 00`
  about 4 s after you switch it off.

This held with the mouse on and untouched for 20 minutes: the mouse does not drop
the link when it goes idle.

```console
$ ./mouse-connected
on
```

These are black-box observations from 2026-11-29, with one receiver and one mouse.
It is an undocumented vendor protocol, so treat this as notes, not a spec. Reports
from other receivers or mice are welcome.

## Files

| File | What it does |
|---|---|
| [`mouse-connected`](mouse-connected) | Asks the receiver once (read-only) and prints `on`/`off`; exit 0/1, or 2 if it cannot tell. Python stdlib only. |
| [`70-ms-mouse-receiver.rules`](70-ms-mouse-receiver.rules) | udev rule: lets the logged-in user read interface 2 without root, as `/dev/ms-mouse-receiver`. |
| [`tests/onoff-test.py`](tests/onoff-test.py) | Guided 2.5-minute test. It tells you when to switch the mouse off and on, and logs every report and every feature change on a timeline. |
| [`tests/idle-test.py`](tests/idle-test.py) | Guided idle test (default 20 min). It only listens, counts heartbeats, and keeps track of how long the mouse has been still. |

## Quick start

```sh
sudo install -m 644 70-ms-mouse-receiver.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger -s hidraw
./mouse-connected            # "on" / "off"
```

Without the udev rule, run it as root. It finds the receiver in sysfs by itself.

## Tested setup

| | |
|---|---|
| Receiver | `045e:07a5`, lsusb: "Microsoft Corp. Wireless Receiver 1461C", USB product string "Microsoft® 2.4GHz Transceiver v9.0", bcdDevice `0797` |
| Mouse | the one paired with that receiver (model not recorded) |
| OS | Ubuntu 26.04.1 LTS, kernel 7.0.0-44-generic |
| Driver | `hid-generic` on all three interfaces (no vendor driver bound) |

## The receiver's three HID interfaces

The hidraw numbers depend on the machine. Identify the interfaces by
`bInterfaceNumber`, which udev exposes as `ID_USB_INTERFACE_NUM`.

| USB interface | What it is | Reports seen |
|---|---|---|
| 0 | keyboard (boot protocol) | none in these tests |
| 1 | mouse | input `0x1a` (below); vendor features `0x12`, `0x17` (unchanged on/off) |
| 2 | consumer / system control + vendor page `0xff00` | **input `0x21`**, **feature `0x28`**; vendor features `0x20`, `0x22`–`0x26`, `0xa2`–`0xa5` (unchanged on/off) |

Mouse input report `0x1a` (interface 1), according to its descriptor:
`1a BB XX XX YY YY WW WW PP PP`. `XX XX` and `YY YY` are int16 LE deltas,
`WW WW` is the wheel and `PP PP` is AC Pan (int16 LE). `BB`, the buttons byte:

| Bit | Mask | Meaning (HID button page) | Linux |
|---|---|---|---|
| 0 | `0x01` | button 1, left | `BTN_LEFT` |
| 1 | `0x02` | button 2, right | `BTN_RIGHT` |
| 2 | `0x04` | button 3, middle | `BTN_MIDDLE` |
| 3 | `0x08` | button 4, side / back | `BTN_SIDE` |
| 4 | `0x10` | button 5, extra / forward | `BTN_EXTRA` |
| 5–7 | `0xe0` | padding | — |

## Report `0x21`: link status, pushed

The descriptor declares it as an input report on vendor page `0xff00` with 3 data
bytes.

| Mouse | Reports seen |
|---|---|
| on (moving or idle) | `21 14 00 00` every 2.0 s, a steady 30 per minute for 20 min without touching it |
| switched off | `1a 00 …` straight away (all buttons released, no motion), then `21 04 00 00` once about 4 s later, then silence |
| switched on | `21 14 00 00` straight away, then back to the 2 s rhythm |

Byte 1, bit by bit, as seen in all our captures (the same byte as in report `0x28`):

| Bit | Mask | Seen | Meaning |
|---|---|---|---|
| 4 | `0x10` | set while the mouse is on, clear when off | **mouse linked** |
| 2 | `0x04` | always set | unknown |
| 0, 1, 3, 5, 6, 7 | `0xeb` | always clear | unknown |

Bytes 2–3 were always `00`.
- The heartbeat comes on its own. In the 20-minute run the host sent nothing to
  the receiver (no feature reads), and it still arrived every 2 s.

## Report `0x28`: link status, on demand

The descriptor declares it as a feature report on vendor page `0xff00` with 3
data bytes. **Byte 1 matches report `0x21`**: `0x14` when the mouse is on and
`0x04` when it is off. In a capture that logged both, the value changed in the
same second as the `0x21` report did.

- Read it with GET_FEATURE (`HIDIOCGFEATURE`). It is answered by the receiver,
  so reading it doesn't wake the mouse or depend on it moving.
- **Ask for exactly 4 bytes** (the report id plus 3). If you ask for 64, the
  receiver returns 64. The extra bytes fall outside the declared report, are
  undocumented, and were constant across all reads, so they are not reproduced
  here.
- Only GET was used, never SET_FEATURE. These are undocumented vendor reports,
  and writing to one could change how the receiver is configured.

```python
import fcntl, os
fd = os.open("/dev/ms-mouse-receiver", os.O_RDWR)  # or the hidraw of interface 2
buf = bytearray(4); buf[0] = 0x28
fcntl.ioctl(fd, (3 << 30) | (4 << 16) | (ord("H") << 8) | 0x07, buf)  # HIDIOCGFEATURE(4)
print("on" if buf[1] & 0x10 else "off")
```

If you'd rather not ask at all, listen instead: read the hidraw of interface 2
(each `read()` returns one report) and track bit `0x10` of byte 1 in the `0x21`
reports. No heartbeat for well over 2 s also means the link is gone.

## What "every 2 s" does and does not tell you

These are **USB reports from the receiver to the host**. This setup can't see
the radio traffic between the mouse and the receiver. What we can say:

- The receiver notices that the mouse is gone within about 4 s, even when the
  mouse was idle. So, while idle, the mouse and the receiver must exchange
  something at least every few seconds.
- The actual radio rate, and whether each `0x21` report relays a mouse packet or
  comes from the receiver's own timer, is **unknown**.

## Timeline of one guided run

Here is one run of what became `tests/onoff-test.py` (seconds since start; the
script told the user when to switch the mouse off and on, and when each
instruction appeared):

```
  0.0s  instruction: leave the mouse ON and still
  0.0s  feature 0x28: 28 14 00 00
  1.5s  if2 21 14 00 00      (every 2 s: 3.5, 5.5 … 19.5, 21.5)
 20.0s  instruction: switch the mouse OFF now
 23.3s  if1 1a 00 00 00 00 00 00 00 00 00   <- switch-off (after reaction time): all buttons up
 27.5s  if2 21 04 00 00      <- link lost (~4 s later); no more 0x21 reports
 28.0s  feature 0x28 changed: 28 04 00 00
110.0s  instruction: switch the mouse ON now
117.0s  if2 21 14 00 00      <- link back
117.0s  feature 0x28 changed: 28 14 00 00
118.5s  if2 21 14 00 00      (every 2 s again)
```

## Non-root access

[`70-ms-mouse-receiver.rules`](70-ms-mouse-receiver.rules):

```
SUBSYSTEM=="hidraw", ENV{ID_VENDOR_ID}=="045e", ENV{ID_MODEL_ID}=="07a5", ENV{ID_USB_INTERFACE_NUM}=="02", TAG+="uaccess", SYMLINK+="ms-mouse-receiver"
```

- The `ID_*` variables come from `usb_id`, which `60-persistent-hidraw.rules`
  imports. `uaccess` is applied later, in `73-seat-late.rules`, so the file
  must sort before it.
- `ATTRS{idProduct}` plus `ATTRS{bInterfaceNumber}` would not work: udev requires
  all `ATTRS` in a rule to match the *same* parent device, and those two live on
  different ones (the USB device and the USB interface).
- Only interface 2 is opened up. Interface 0 is a keyboard interface, and
  opening it would let every process of the logged-in user read the keystrokes
  of a keyboard paired with the receiver.

## Pitfalls we hit while finding this

- **`od -w64 /dev/hidrawN` prints nothing.** `od` waits until it has 64 bytes
  before printing a line, and a status report has only 4. Use a reader that
  prints each `read()`.
- **On/off snapshots lie if you don't control the state.** Our first test
  (snapshot, "switch it off and press Enter", snapshot) showed `0x28` flipping
  only once in five runs, and in the "wrong" direction. The mouse had been left
  off from the previous run. A watcher that logs changes on a timeline, and tells
  you when to flip the switch, settles it in one run. That is why the tests here
  are guided.
- **Check that the mouse is still for the whole idle test.** `tests/idle-test.py`
  logs every non-heartbeat report as "mouse touched" and keeps the longest still
  stretch.

## Open questions

- What bit `0x04` of `0x21`/`0x28` means, and what the other vendor feature
  reports hold. Battery level would be the obvious candidate, but none of them
  changed between on and off.
- Whether other Microsoft 2.4 GHz receivers (other product ids), or other mice
  paired with this one, behave the same. Untested.
- A kernel `hid-microsoft` quirk could expose this as a connection status, for
  example through `power_supply`/UPower like Logitech's `hid-logitech-dj`. That
  does not exist today.

## Why

To get reminded to switch the mouse off when the PC is left locked or goes to
sleep. A timer starts when the GNOME session locks; when it fires, it runs
`mouse-connected` once and sends an alert only if the mouse is still on.

## License

MIT, see [LICENSE](LICENSE).
