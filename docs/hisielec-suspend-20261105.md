# HisiELEC suspend investigation (2026-11-05)

## Smart standby follow-up (2026-11-06)

End-to-end smart standby/wake was subsequently confirmed on the board:
stopping Kodi created the standby flag, GPU became suspended, HDMI reported
`ThreadRun: NO / OPEN STOP`, and the AI receiver stayed active. The user
pressed the remote power key and confirmed picture recovery and working
direction keys. The watcher logged `event4: power key 116 -> wake`.
Post-wake checks found both services active, GPU active, HDMI
`ThreadRun: YES / OPEN START`, and the standby flag cleared. This verifies
the existing smart standby path plus the installed watcher repair; it does
not demonstrate whole-system sleep or a measured wattage reduction.

The input watcher hotplug bug was fixed in the adjacent HisiELEC project's
`native/hisielec-powerd.c`: remove disconnected descriptors from epoll, close
them, ignore removed slots when checking known paths, and reuse freed slots.
64 simulated disconnect/reconnect cycles passed; the ARM64 binary was built
and installed with the original backed up at
`/root/hisielec-suspend-backup-20261105/powerd-before-hotplug-fix`.
Installed SHA256:
`c7012ff7b5f2a4cc5e8d54da5dd1f1d674b65a09e279c9e7b1fd9e784479b99e`.
This supersedes the older note below saying the daemon remains unfixed.

Direct measurement of the existing standby path showed GPU runtime_usage
changing from 3 to 0 and runtime_status from active to suspended after Kodi
stopped. The USB receiver remained active. Kodi was then restarted. CPU
cpufreq is unavailable and GPU devfreq exposes only 400 MHz; changing the
governor alone would not establish additional power savings. Electrical
power consumption has not been measured.

The subsequent end-to-end remote power-key standby test could not start:
SSH to 192.168.5.28 returned `No route to host`. No remote command from that
attempt executed. Confirm connectivity before further board work.

## Latest board results (supersede candidate-only status below)

The diagnostic kernel `6.12.0-20261105` was installed with user approval and
booted successfully. Matching GPU modules and kernel-release.txt were also
installed in `/opt/hisielec/modules`, preserving the launcher's version check.
Original application GPU modules and the full 32 MiB boot partition are saved
on the SD card under
`/mnt/media/5e0d38b8-3882-4723-b6e2-81a5d48ac16c/hisielec-suspend-backup-20261105`.
The boot partition also has a local copy in the diagnostic output directory;
both copies match SHA256
`686fcf5511d921b2d5b9c2c023f78efba0937d9d91bcf1eaaabd3807173a1b0c`.
A rollback must restore BOTH the boot image and the application's old GPU
module directory/version record.

`pm_test=devices` returned successfully but does not call the display's
resume_noirq callback. Use `pm_test=platform` for this legacy callback layout:
that test returned status 0 and logged `DISP resume OK`, `HDMI Resume OK`,
`VO resume OK`, and completion of noirq resume. This tests callbacks without
entering real platform sleep; it does not establish deep-sleep wakeup.

USBmon captured the actual AI receiver (bus 1, device 4) accepting
SET_FEATURE(DEVICE_REMOTE_WAKEUP):

```
S Co:1:004:0 s 00 03 0001 0000 0000 0
C Co:1:004:0 0 0
```

The user tested both direction and power keys, reporting no response.
The 180-second runtime test recorded no transition back to active before
automatic cleanup. Cleanup restored `control=on`; that software-induced
resume is not evidence of remote wakeup. Failure remains localized to this
receiver/Hub/host path; the capture alone cannot identify the faulty component.

An additional hotplug bug was exposed: hisielec-powerd retained disconnected
event descriptors and continuously logged ENODEV, filling syslog to 2.8 GB.
Restarting the service stopped the flood. The complete syslog was compressed
and verified on the SD card before truncating the original; root free space
returned to about 2.6 GB. The daemon source has NOT yet been fixed, so avoid
further receiver hotplug without restarting the watcher afterward.

Board: Hi3798MV200, ARM64, Debian 12, original kernel `6.12.0-20261104`.

## Display register backup fault

The serial console captured an alignment fault in `__memcpy`, called by
`VDP_RegSave` / `PF_VDP_RegSave` / `DISP_Suspend` in `hi_vou`. The faulting
Device-mapped address corresponded to VDP registers at physical `0xf8ccf4f4`.
Suspend had not completed, so the initial unresponsive-remote tests did not
establish whether USB wakeup works.

The MV200 register-copy helper now uses `VDP_RegRead` / `VDP_RegWrite` for
each 32-bit register, in both the save and restore paths. This also avoids
ordinary memcpy accesses to the MMZ backup mapping. Register ranges and
save/restore order are unchanged.

Both the SDK `-histb` build and the board's original `-20261104` build passed.
Disassembly confirms the accessors use `ldr w0` / `str w1`. After installing
and rebooting, the board loaded the new module and Kodi ran normally. A
subsequent s2idle attempt passed `DISP suspend OK` without the original Oops.
Successful resume and deep suspend have **not** been established.

Board backup: `/root/hisielec-suspend-backup-20261105/hi_vou.ko`.
Installed fixed module SHA256:
`4b8a9fff220ef1ce11a65068562b0b4b0674d2f07ea642d198997f15c31d59b7`.

To roll back on this kernel, restore that backup to
`/lib/modules/6.12.0-20261104/kernel/drivers/histb612/hi_vou.ko`, run
`depmod -a 6.12.0-20261104`, sync, and reboot. Do not try to unload the live
display stack.

## Actual remote and USB topology

Input monitoring with Kodi temporarily stopped identified the user's
direction keys on the **AI Smart control** receiver, USB `568a:8849`.
Unplugging the external receiver removed this device; the Telink
`248a:820d` BLE receiver remained connected. The earlier tests enabled
the Telink branch, so they did not test the user's actual wakeup path.

Both tested external USB sockets use the same EHCI controller and Hub:

```
f9890000.usb (generic EHCI)
  usb1
    1-1 (05e3:0608 Hub)
      1-1.3 -> 1-1.2 (568a:8849 AI receiver, after moving sockets)
```

Both the AI receiver and Hub advertise USB remote wakeup. The EHCI platform
device has no `power/wakeup` attribute and its live DT has only compatible,
interrupts, name, reg, and status properties. This is a separate platform
wakeup limitation to investigate; setting the USB root Hub's wakeup alone
does not establish controller wakeup capability.

## Receiver-only runtime suspend test

This test kept the system, Kodi and picture running. Only the AI receiver
was configured with `power/wakeup=enabled`, `power/control=auto` and a
3-second autosuspend delay. The user confirmed pressing direction keys
while the receiver was suspended: picture remained visible but menus did
not respond. Runtime active time stayed at 77015 ms throughout the press
interval. Forcing `power/control=on` resumed the device and the user
confirmed menu navigation worked again.

This establishes failure of remote wakeup on the tested receiver/Hub/host
path, not which component causes it. The root Hub and parent Hub were
active. Do not infer receiver firmware failure solely from this result.
Restore the original power settings after tests. Moving to the other
tested socket did not bypass this Hub.

## Next diagnostic build

The original kernel disables PM_DEBUG, USB_MON, DYNAMIC_DEBUG, RTC_CLASS,
PSTORE and FTRACE. An isolated candidate was built and package-validated under
`out/hi3798mv200_6.12/suspend-debug-20261105`, with release
`6.12.0-20261105`, PM_DEBUG, PM_ADVANCED_DEBUG, DYNAMIC_DEBUG and USB_MON=m.
It includes matching vendor/GPU modules and the VDP copy fix. The FIP is
15,146,772 bytes, below the 32 MiB kernel-partition size. All 178 package
file hashes and the module vermagic/dependency checks passed. It has not
been installed or boot-tested on the board. The transferable archive is
`hisielec-6.12.0-20261105-pmdebug.tar.gz` in that output directory.

Use PM test modes before attempting another full system sleep. USB capture
can establish whether SET_FEATURE(DEVICE_REMOTE_WAKEUP) completes before
the receiver runtime-suspends. Keep the working kernel and module backup
available. Candidate build/package validation is separate from board
validation; do not describe a locally built candidate as tested on hardware.

### First checks after booting the diagnostic candidate

Keep a serial log. Start with the device-only PM test, which exercises
suspend/resume callbacks and returns automatically rather than relying on
USB wakeup:

```sh
echo N > /sys/module/printk/parameters/console_suspend
echo 0 > /sys/power/pm_async
echo 1 > /sys/power/pm_print_times
echo devices > /sys/power/pm_test
echo mem > /sys/power/state
echo none > /sys/power/pm_test
```

If that succeeds, capture USB bus 1 before another receiver-only runtime
suspend test:

```sh
modprobe usbmon
cat /sys/kernel/debug/usb/usbmon/1u > /tmp/ai-receiver-usbmon.log &
```

Find the receiver again by VID/PID; do not assume its port or USB device
number remains unchanged after replugging. Check for the receiver's
SET_FEATURE request (`bmRequestType=00`, `bRequest=03`, `wValue=0001`,
`wIndex=0000`) and its completion status before port suspend. Stop capture
and restore the receiver's original runtime settings after the test.
Do not use an observed `active` transition caused by writing
`power/control=on` as evidence of remote-initiated wakeup.
