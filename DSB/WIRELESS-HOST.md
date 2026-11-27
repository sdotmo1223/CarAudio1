# WIRELESS — running the bridge on a host at the amplifier

**Why this document exists:** `DreTunes.exe --host <addr>` is only useful if there is
something at the other end. This is the bring-up: what to put at the amp, what to install,
what to verify, and what is still missing.

Read `OPEN-QUESTIONS.md` Q19 first if you are here because of Bluetooth. The short version:

> **There is no Bluetooth control path on this DSP.** The control link is USB bulk
> (`VID 0x1483 / PID 0x1095`, EP1 OUT `0x01` / EP1 IN `0x81`) and was confirmed against live
> hardware. The Bluetooth the DSP8.6iA *does* have is an **audio input source**
> (`DP12_BlueToothAndUsb`, source index 4) — `multiFlag` bit0 reports that, not a transport.
> DS18's app-based Bluetooth tuning is for its Bluetooth models (DSP8.8BT and siblings); for
> the DSP8.6iA DS18 documents PC tuning over USB-C and Bluetooth as audio streaming.

So "wireless" here means: **a small host at the amplifier, reachable over Wi-Fi**, running the
same bridge the laptop runs today. The phone (or the laptop) talks HTTP to that host. Nothing
about the DSP protocol changes — it is still USB at the last metre.

```
   phone / laptop ── Wi-Fi ──▶ host at the amp ── USB (1483:1095) ──▶ DSP
                                ds18-bridge  :8585
                                rta.exe      :8586  (only if the mic is plugged in there)
```

## The three paths, and which to pick

| Path | Works today? | Cost | Best for |
|---|---|---|---|
| **A. Windows mini-PC at the amp** | **Yes — no code change** | ~$120–200 (used mini-PC) + 12 V→19 V supply | The fastest route to a working wireless rig: same binaries, same PowerShell tooling. |
| **B. Raspberry Pi (Linux)** | **No — needs a port** (bounded; see §B) | ~$35–45 | An always-on, low-power rig with real logging. The port is real work, not a rewrite. |
| **C. ESP32-S3 USB-host → Wi-Fi** | **No — needs firmware** | ~$25–40 | The end state: 1–3 W, instant boot, no OS to corrupt. Needs a ~300-line USB class driver. |

**A** gets you off the cable this weekend. **C** is where this should end up. **B** sits in
between and is the sensible stepping stone because it reuses the existing C# code.

---

## Path A — Windows mini-PC at the amplifier (do this first)

### A1. Hardware

- Any x86-64 Windows 10/11 box: a used Lenovo M710q / HP 800 G3 Mini / Beelink, 8 GB RAM.
  It does not need a GPU, a battery, or a screen after setup.
- **Power:** the amp is 12 V; a mini-PC wants 19 V. Use a 12 V→19 V DC-DC converter rated for
  the PC's brick (typically 65–90 W) **or** a 12 V→120 V inverter (wasteful, noisy — avoid).
  Take the feed from the same distribution block as the amps, **fused**, and switch it with
  ignition so the PC does not drain the battery.
- USB: the amp's own USB socket, one cable. A **data** cable — a charge-only cable enumerates
  nothing and `ds18-bridge` will correctly report `device not enumerated`.

### A2. Install

```powershell
# 1. copy the repo (or git clone) anywhere on the mini-PC, e.g. C:\ds18-bridge
# 2. build once, on that machine, with the stock compiler (no SDK needed)
cd C:\ds18-bridge
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1        # ds18-bridge.exe
powershell -NoProfile -ExecutionPolicy Bypass -File .\build-rta.ps1    # rta.exe (optional)

# 3. the vendor DLLs must sit next to the exe (build.ps1 copies them if it can find them)
dir bin\LibHoneyWg.dll, bin\LibUsbDotNet.dll
```

The USB driver must be installed on that machine too — the vendor's libusb-win32 driver
(`libusbDspAi`). Plug the amp in, open Device Manager, confirm the device shows under
**libusb-win32 devices** as `USB\VID_1483&PID_1095`. If it enumerates as an unknown device,
the driver is the fault, not the bridge — the exe's own error text names it
(`libusbDspAi driver is probably stopped`, `src/DspClient.cs`). `doctor.ps1` is not a driver
check: it compares what the amp reports *over HTTP*, so it only means anything once the bridge
is up and talking to the device.

### A3. Run it as a service, not a window

The defaults are already what a host at the amp wants — bridge on 8585, RTA on 8586:

```powershell
# the bridge: the daemon the phone page and DreTunes both talk to
C:\ds18-bridge\bin\ds18-bridge.exe --serve

# optional, only if the measurement mic is plugged into THIS machine:
C:\ds18-bridge\bin\rta.exe --inputs 2
```

**Binding is the step that fails silently.** The bridge asks Windows for `http://*:8585/` so
another machine can reach it, and Windows only grants a wildcard prefix to an elevated process
or a URL reservation. If it is refused, the bridge falls back to `http://localhost:8585/` —
reachable from its own console, invisible to the phone. Read the banner: it prints
`scope : LAN (reachable from the phone)` or, on the fallback, `scope : this PC only` plus the
command to fix it. Fix it once, from an elevated prompt:

```powershell
netsh http add urlacl url=http://*:8585/ user=Everyone
```

(or just run the bridge elevated — then the wildcard binds and there is nothing to reserve).
`rta.exe` does not have this problem: it binds `IPAddress.Any` on a raw socket and prints
`rta: http://localhost:8586/rta.json` either way.

For a real install use **NSSM** or a Task Scheduler task, elevated, with "Restart on failure",
so it comes back after a USB re-enumeration or a reboot. Ctrl+C does stop the bridge cleanly —
what it will not do is come back by itself, which is the task's job.

### A4. Open exactly two ports, and nothing else

```powershell
# elevated prompt on the mini-PC
netsh advfirewall firewall add rule name="ds18-bridge 8585" dir=in action=allow protocol=TCP localport=8585
netsh advfirewall firewall add rule name="ds18-rta 8586"    dir=in action=allow protocol=TCP localport=8586
```

**Do not port-forward these to the internet.** The bridge has no authentication — anyone who
can reach the port can write tunes to the amplifier. It serves its page same-origin and sends
no CORS header; `rta.exe` is the one that sends `Access-Control-Allow-Origin: *`, so the :8585
page can read :8586 across origins. Both belong on the LAN only.

### A5. Give it a fixed address

A DHCP reservation on your router is the least fragile option. If the car has no router, turn
the mini-PC into a hotspot (Windows Mobile Hotspot works; so does `netsh wlan set hostednetwork`
on older builds) and note the address it hands out — it is usually `192.168.137.1`.

### A6. Point the app at it

```powershell
DreTunes.exe --host 192.168.1.50          # bridge :8585, rta :8586
DreTunes.exe --host 192.168.1.50:9000     # bridge :9000, rta :9001
```

or write the address once and forget it:

```powershell
mkdir "$env:LOCALAPPDATA\DreTunes" -Force
"192.168.1.50" | Set-Content "$env:LOCALAPPDATA\DreTunes\host.txt"
```

With a host set, the app **starts nothing locally**: the header and rail say `LAN <host>`, the
Showcase calls it `Bridge <host>`, and the footer says `no bridge on <host>` when it is down.
That label is the check — if the app still says `bridge :8585`, it is talking to a local
process, not to the car.

### A7. Verify — in this order, from the phone

1. On the mini-PC's console, the banner must say `scope : LAN (reachable from the phone)` and
   list a `Phone : http://<ip>:8585/` line. If it says `this PC only`, stop and fix A3 — the
   phone test cannot pass yet.
2. `http://192.168.1.50:8585/api/info` in the phone browser → JSON with the device state.
   No JSON with a LAN scope means: firewall, wrong IP, or the bridge is not running.
3. `http://192.168.1.50:8586/rta.json` → only if `rta.exe` runs on that host (see A8).
4. Open the phone page the bridge already serves, and do **one read-only** action (a status
   read). Do not start with a write.
5. In DreTunes, the header should show `LAN 192.168.1.50:8585`, and Rig → Readiness should
   report the DSP live. A write (swap/mute) is the last thing to test, not the first.

### A8. Bridge at the amp, microphone on the laptop

`--host` moves both daemons together (bridge on its port, RTA on the next one). When the mic
stays on the laptop — the usual case, because the UMIK is the thing you carry — move the RTA
back explicitly:

```powershell
DreTunes.exe --host 10.0.0.5 --rta-host 127.0.0.1
```

`--rta-host` also takes a real address (`--rta-host 192.168.1.50:8600`) if the mic is on a
third machine, and a line in `%LOCALAPPDATA%\DreTunes\rta-host.txt` does the same without
arguments. `127.0.0.1` is deliberately *not* normalised away here: "follow the bridge" and
"the mic is here" are different answers, and the window says which it is — the rail prints
`bridge <host>` and `rta :8586` separately, and the footer reads `LAN <host> · mic local`.

What it will not do: start a daemon whose address is off this machine. If the RTA is remote
and silent, that is a readiness row, not a reason to spawn a second one.

### A9. Failure modes worth recognising

| Symptom | Cause |
|---|---|
| `device not enumerated (VID_1483&PID_1095)` | charge-only cable, amp not powered, or the libusb driver is not bound |
| `device not found` appears, then works after replug | the amp re-enumerated on ignition; the link watcher re-opens it within ~5 s, but a wedged handle it cannot recover — restart the task |
| Phone cannot connect, `curl` on the host itself works | the listener fell back to `http://localhost` — no URL ACL and not elevated (A3) |
| Bridge answers, DSP reads fail | EP1 contention: a second host (the vendor app, another bridge) is reading the same endpoint |
| Works, then stops after a Windows update | the machine rebooted; the task must restart the bridge (NSSM/Task Scheduler) |
| Address stops working | DHCP moved it; set a reservation, or write the new address to `host.txt` |

---

## Path B — Raspberry Pi (port required, bounded)

**What the evidence already establishes** (REA `inspect_managed_artifact` on
`bin\LibHoneyWg.dll`, SHA-256 `66966355…`, plus `src\DspMath.cs`):

- `LibHoneyWg.dll` is **managed, IL-only, anycpu**, metadata `v2.0.50727` — not a native DLL.
- Its only native imports are **`user32.dll` and `mscoree.dll`** — UI and COM. The biquad math
  used by this project (`StaticFunc.EqGetCoff`, `HlpGetCoff`) is IL, not a driver.
- `LibUsbDotNet` is managed too, and has a **libusb-1.0 backend on Linux**.

So the port is: retarget two managed assemblies to modern .NET, replace the WinForms/System.Drawing
surface you do not need, and let LibUsbDotNet find `libusb-1.0.so`. **Not** a Wine exercise —
do not attempt Wine + box86 in a car.

### B1. What has to be done (none of it is done yet)

1. **Retarget**: create a `net8.0` project for `src/*.cs` + `LibUsbDotNet` + `LibHoneyWg`.
   Metadata 2.0 assemblies load on modern .NET only if their API surface exists; expect a
   handful of `System.Drawing`/`Resources` references in `LibHoneyWg` to be trimmed or stubbed
   (the app only calls `StaticFunc`).
2. **Replace the driver assumption**: `DspClient.cs` opens the device with LibUsbDotNet's
   `UsbDeviceFinder` (libusb-win32 on Windows). On Linux the same API goes through
   `libusb-1.0`; the endpoints (`0x01` out, `0x81` in), the 64-byte read chunk
   (`DspClient.ReadChunk`) and the frame layout in `Protocol.cs` are unchanged.
3. **udev rule** so the service runs as a normal user:
   ```
   # /etc/udev/rules.d/60-ds18-dsp.rules
   SUBSYSTEM=="usb", ATTR{idVendor}=="1483", ATTR{idProduct}=="1095", MODE="0660", TAG+="uaccess"
   ```
4. **Service**: `systemd` unit running `dotnet /opt/ds18/bridge.dll --serve --port 8585`,
   `Restart=always`.
5. **Wi-Fi without a router**: `hostapd` + `dnsmasq` soft-AP on the Pi, so the phone joins the
   car's own network and `http://10.0.0.1:8585` always works.
6. **Survive ignition**: 12 V→5 V buck with enough headroom for cranking dips, and a
   read-only/overlay root filesystem so a power cut cannot corrupt the card. Push tunes to the
   amp immediately; do not rely on local state surviving a cut. Note the one conflict: the mic
   cal files and `rta-inputs.txt` are written next to `rta.exe`, so on a read-only root the
   write fails (logged, non-fatal) and weights/alignment fall back to their defaults on the
   next start — run `rta.exe` from a writable directory, or accept the reset.

### B2. Why not just run the Windows build under Mono/Wine on the Pi

Because the failure mode is a car. Mono will run much of .NET Framework, but Win32 P/Invoke and
WinForms are exactly what it does not carry, and Wine on ARM needs an x86 emulation layer
(box64) and a 4K-page kernel. Every one of those is a silent-degradation risk on a device you
cannot see or reboot from the driver's seat.

---

## Path C — ESP32-S3 USB-host → Wi-Fi (the end state)

Not built. What is documented and what it would take:

- **ESP-IDF's USB Host stack supports bulk transfers** on ESP32-S3 (Full-Speed) and ESP32-P4
  (High-Speed), and vendor-specific devices are handled by writing a **class driver** — the
  stock `usb_host_lib` example is literally a pseudo class driver that opens a device and sends
  an OUT transfer to EP1. This device needs exactly one bulk OUT (`0x01`) and one bulk IN
  (`0x81`), which is inside that envelope.
- **Precedent for the shape** (USB-host → network on S3, phone-friendly):
  `betaflight/bridge` (USB host → TCP + WebSocket, built for phone configuration),
  `tostmann/cdc2net`, `ESDN83/esp-ha-usb-gateway`. **All of them are CDC-ACM/serial**; none
  bridges a vendor-specific bulk device, so the class driver is yours to write.
- **Watch the VBUS trap**: ESP32-S3-DevKitC-1 does *not* supply 5 V on its USB-OTG connector.
  Use a board with a real host port (`ESP32-S3-USB-OTG`, `ESP32-P4-Function-EV-Board`).
- Work: open on `USB_HOST_CLIENT_EVENT_NEW_DEV`, claim interface 0, submit transfers with your
  own timeouts (the stack has none), serve `POST /preset` + the existing phone page over
  `esp_http_server`, soft-AP so no router is needed.
- Sniff the Windows traffic **once** (USBPcap/Wireshark) so the init/commit sequence is known
  before writing firmware. That capture is the same artefact a Pi port would need.

---

## Phone-only tune import — what the research settled

Full ranking lives in the research pass; the parts that change a decision:

1. **The phone cannot be the USB host and be wireless at the same time.** Android can be a USB
   host (`UsbManager.bulkTransfer`, and WebUSB works in Chrome for Android 61+ — never on iOS,
   and broken inside Android WebView), but that is a **cable** solution. Keep it as the
   fallback/diagnostic path: a file picker → 64-byte frames → `transferOut(1, …)` from a phone
   with a $5 OTG adapter.
2. **USB-over-IP does not help on a phone.** VirtualHere, USB Network Gate and the popular
   Android USB/IP app are all **servers** on Android; the clients are Windows/macOS/Linux, and
   AOSP does not ship `CONFIG_USBIP_HOST`. There is nothing on the phone to attach the remote
   device to.
3. **A BLE/SPP dongle in the amp's USB port cannot work.** The amp is a vendor-specific USB
   *device*; a transparent-UART adapter needs a UART, and there is no tty to bridge. It would
   have to be a USB **host** MCU — i.e. Path C.
4. **So phone-only import = a host at the amp + the phone's browser.** That is Path A today
   (phone browser → mini-PC → USB → DSP) and Path C later. The existing `web\index.html` phone
   page is already the UI, and the endpoint that accepts a **tune file** and walks it onto the
   amp now exists — see below.

### The endpoint that makes it work: `POST /api/tune`

```
POST /api/tune?name=<file>.idsp[&mem=N][&ack=1]
body: the .idsp itself, raw bytes (not multipart, not JSON)
```

From the phone, over the page's own origin:

```js
const res = await fetch("/api/tune?name=" + encodeURIComponent(file.name),
                        { method: "POST", body: file });
const r = await res.json();   // r.verdict, r.level, r.diff, r.snapshot, r.steps
```

It runs the same sequence as `app/src/Swap.cs`, in the same order, with the same tolerances
(Fc ±1 Hz, gain ±0.15 dB, Q ±0.06) and the same verdict words: **`verified`**,
**`EQ verified, levels unproven`**, **`readback disagrees`**, or `ok:false` with a reason.

What it refuses, before writing anything:

- a body that is not an `.idsp` (`root is <x>, expected <DP12_Param>`);
- a **flat** memory block — 31 zero-gain bands per path would silence the correction in the car;
- a memory the device is **not playing**, unless `ack=1` says you meant it;
- a name with folders in it, or anything that resolves outside the tunes folder.

The uploaded file is stored in the served tunes folder **before** applying, so a refused apply
still leaves it in the library for `/api/review`. `mem` defaults to whatever the device reports
as playing. The revert snapshot is written to `evidence/tune-before-<stamp>.json` in the same
shape `apply-tune.ps1 -Restore` and the app's own snapshots use.

Two limits worth knowing. Command 11 is cross-checked against the bridge's mirror only — this
amplifier cannot echo it. And the page now has **two** tune controls, which are not the same
thing: *Upload & verify .idsp* (Tunes tab, "Send a tune to the amplifier") posts to this endpoint
and shows the device's verdict, while the older *Choose .idsp file* parses in the browser and
writes from the page. Use the first when you want to know whether the write landed.

The parser and both comparators live in `src/TuneModel.cs`, which the desktop app compiles in,
so `DreTunes.exe --selftest` covers them — 22 checks over the real files in `web\`, the
crossover-vs-eq trap, the tolerances and the mirror. No device needed.

---

## Verification checklist (print this)

- [ ] `curl http://<host>:8585/api/info` from the phone returns JSON
- [ ] `curl http://<host>:8586/rta.json` returns JSON (only if `rta.exe` runs there)
- [ ] DreTunes header says `LAN <host>` — not `bridge :8585`
- [ ] Rig → Readiness shows the DSP live, and `doctor.ps1` passes against the live bridge
- [ ] One read-only action works from the phone page
- [ ] `fetch("/api/tune?name=x.idsp", {method:"POST", body:file})` returns a **verdict**, not
      just `ok` — and a deliberate wrong-memory upload without `ack=1` is refused
- [ ] One swap works: the verdict says `EQ verified by readback on all 8 paths`, not
      `readback disagrees` and not `unproven`
- [ ] Pull the amp's USB and replug: the service recovers without touching the phone
- [ ] Reboot the host: the phone page comes back on its own
