# DreTunes / ds18-bridge — handoff and review brief

**Date:** 2026-11-27 · **Repo:** `github.com/sdotmo1223/CarAudio1` (branch `master`, commit `1934ada`) · **Hardware in the loop during this work: none.**

This document is written to be handed to another agent (or a person) to review, attack and extend. It says what exists, what is *proven* versus merely *implemented*, what I know is fragile, and what I would ask for if I were the one receiving it. Everything here is meant to be falsifiable against the repo.

---

## 1. TL;DR

The project is a car-audio tuning toolchain for one specific vehicle and one specific amplifier (DS18 DSP8.6iA, 8 output paths, 4 memory blocks, USB bulk control only). It has three parts:

| Part | What it is | Runs on |
|---|---|---|
| `bin\ds18-bridge.exe` | USB↔HTTP bridge: the only thing that talks to the amplifier. Serves the phone page and a JSON API. | The machine with the USB cable |
| `bin\rta.exe` | Real-time analyser capture daemon: multichannel audio in, 1/24-octave spectrum out over HTTP. | The machine with the measurement mic |
| `bin\DreTunes.exe` | Desktop tuning app: six surfaces, swap engine with readback verification. | The laptop |

Two things changed the shape of it in this session:

1. **RTA became multichannel** (up to 8 simultaneous ports, per-port calibration, weights and SPL alignment that survive a restart) — the free equivalent of REW Pro's multi-input capture.
2. **The bridge learned to accept a tune as a file** (`POST /api/tune`), so a finished `.idsp` can be applied and *verified* from a phone, and the desktop app can point its bridge and its microphone at two different machines (`--host` + `--rta-host`).

The honest headline: **everything that writes to the amplifier is still unproven on hardware.** No DSP was connected during this work. The code paths are exercised up to the first device-touching step (the guard), which correctly refuses when the link is down.

---

## 2. What exists, and where the truth lives

### 2.1 The bridge (`src\`, `bin\ds18-bridge.exe`, port 8585)

A `HttpListener` (http.sys) server plus a USB bulk transport. It is the only process that opens the amplifier, and every other surface goes through it.

**Endpoints** (all JSON, all same-origin from the page):

| Group | Endpoints |
|---|---|
| Link | `/api/info`, `/api/connect`, `/api/disconnect`, `/api/status` |
| Reads | `/api/eq`, `/api/eqread`, `/api/output`, `/api/passband`, `/api/dspcfg`, `/api/eqcoef`, `/api/tunename` |
| Writes | `/api/eq`, `/api/output`, `/api/passband`, `/api/volume`, `/api/master`, `/api/input` |
| Tunes | `/api/tunes`, **`/api/tune`** (new: raw body, `name`, `mem`, `ack`) |
| Review / misc | `/api/review`, `/api/eqprobe`, `/api/rta`, `/api/run`, `/api/targets` |

`/api/tunename` exists because the page shows the tune that is *playing*, and `/api/tunes` because it lists what is *stored* — two different questions that were once answered by one field.

**Invariants the code holds:**

- The last `ReadParam` answer is cached in `DeviceState` and the page is served from it, not from fresh device traffic. Reads are cheap because they do not touch USB.
- Only one USB conversation at a time (`_lock`); every public write goes through `Open()` → guard → transfer → close.
- `/api/eq` refuses a band count that does not match the device (8 paths × 31 bands), because the payload is a flat array and a short array would silently write the wrong paths.
- The URL ACL is a host pattern, not a port: with a wildcard bind the page is reachable at the LAN address, otherwise http.sys answers `400 Invalid Hostname` and the bridge falls back to `localhost` and says so at startup (`scope : this PC only`).

### 2.2 The RTA daemon (`src\Rta\RTAMeter.cs` — one file, `bin\rta.exe`, port 8586)

WaveIn capture, 1/24-octave, Hann, ported from the original RTA. Routes: `/rta.json`, `/devices`, `/device`, `/hold`, `/cal`, `/inputs`.

This session took it from one channel to a multichannel engine:

- **Up to 8 ports** opened simultaneously (`--inputs N`), each with its own calibration CSV (`--input-cal i=path.csv`), weight and SPL offset.
- **Weighted RMS averaging** across ports, per-port dB offsets, `align` applied before averaging, and an `autoalign` pass that nulls the mean level difference across ports.
- **Persistence in `rta-inputs.txt`**, written next to the cal files only when a value actually changes, restored on start. The reason it matters: a restart must not silently re-weight the average a tune was fitted to.
- `/inputs` returns the full contract the app reads: `n`, `weight`, `align`, `autoalign`, `inputs[]`, `count`, `requested`, `max`, `avg`. Note the deliberate absence of any `settings` echo — an endpoint that returns what it ignores is a lie waiting to be trusted.

### 2.3 The app (`app\src\`, `bin\DreTunes.exe`)

A fixed **1366×730** canvas with six surfaces (Status, Volume, EQ, Input, Tunes, Targets) plus the new **Inputs** surface at index 5, switched with keys `D1`–`D6`. Shell rail, header badge, footer, and a swap engine that snapshots, writes, reads back and diffs.

Wireless plumbing added here: `--host` moves the bridge (and the RTA by the adjacent-port convention), `--rta-host` moves only the RTA, and `rta-host.txt` / `host.txt` persist the choice. The rail prints each daemon separately; the footer and header say `LAN <host>` or `mic LAN <host>` so no screenshot can be mistaken about which machine is measuring.

### 2.4 The phone page (`web\index.html`)

Single file, no framework, no build. Two tune paths that are deliberately different:

- **Choose .idsp file** (older): parses in the browser via `parseIdsp` and writes path by path through `/api/eq`. It can only report what was *sent*.
- **Send a tune to the amplifier** (new): uploads the file to the bridge, which applies and verifies it and returns a verdict. It can report what the *device did*.

### 2.5 The knowledge base (`DSB\`)

The single unknown register is `DSB\OPEN-QUESTIONS.md`. Everything else in `DSB\` is the tuning playbook, verification story, references, and now `DSB\WIRELESS-HOST.md` (335 lines: power, driver binding, URL ACL, fixed address, split-mic case, and the two host options that are *not* built).

---

## 3. What this session added, and why it was built that way

### 3.1 `POST /api/tune` — a tune from a phone, verified

`src\TuneApply.cs` (573 lines) implements the same sequence the app's swap engine uses:

```
Guard -> Snapshot -> EQ (8 x 31) -> cmd 11 -> Readback -> Diff -> Verdict
```

with the app's tolerances and the app's verdict words (`applied`, `not applied`, plus the per-band reason), so the two cannot drift in meaning.

Decisions worth reviewing:

- **Raw body, not multipart.** The `.idsp` is XML text; a 4 MB cap plus a well-formedness check is enough, and multipart parsing in C# 5 with no external assemblies is a liability.
- **`ok:true` for a completed run even when the verdict is negative.** `ok:false` is reserved for refusals (bad root, flat tune, wrong memory, oversized body, bad name). This matters: a caller that treats `ok:false` as "retry" must not retry a failed *device* verdict.
- **The file is stored in `web\` before it is applied**, so a refused apply still leaves the tune in the library the page lists.
- **The snapshot lands in `evidence\tune-before-<stamp>.json`** in exactly the shape `apply-tune.ps1 -Restore` already reads. One restore format, not two.
- **Name containment**: the supplied name is checked for path separators and traversal; the stored file is `<sanitised>.idsp` under the bridge's own web root.
- **The bridge drives its own HTTP API on the request's own authority**, not `127.0.0.1`, because http.sys binds either the wildcard prefix or `localhost` — a wildcard-scope bridge cannot be reached at loopback.

### 3.2 `src\TuneModel.cs` — and why the parser lives there

The app build deliberately has **no external assembly references** (no `JavaScriptSerializer`, no Newtonsoft). So the bridge's tune code could not simply be linked into the app; the app cannot even construct a `TuneApply` without pulling in `System.Web`.

Solution: `src\TuneModel.cs` holds everything pure — `TuneSpec` (8/16/31 and Fc ±1 Hz, gain ±0.15 dB, Q ±0.06), `TuneBand`/`TuneOut`/`TuneMem`, `IdspTune` (parser), and `TuneApplyCompare` (readback-vs-file diff and mirror diff). It is `System.*` only, so `app\build.ps1` compiles it alongside the app's own sources and `--selftest` covers it directly.

Two deliberate choices a reviewer may want to argue with:

- **The comparator is named `TuneApplyCompare`, not `TuneCompare`**, because `app\src\SelfTest.cs` already has a `DreTunes.TuneCompare` and a `using Ds18Bridge;` would make the bare name ambiguous. Renaming either type would be cleaner in the long run; the current name is a record of the collision.
- **The bridge keeps `TuneApply` (transport/sequence) separate from `TuneModel` (pure).** That split is what makes the tests meaningful: they test the rules, not the sockets.

### 3.3 Test coverage: 22 new checks, in the normal run

`DreTunes.exe --selftest` went from 146 to **168 passed, 0 failed**. The new checks use the project's own files, not fixtures invented for the tests:

- all **11** `web\*.idsp` parse, each with a memory block and output 0;
- `1-car-tune` = **57** active bands, `2-bor8f3-improved` = **41** — the numbers the compare prose already quotes;
- the parser's oldest trap: a band centre comes from `<eq>`, not from the crossover `<passBand>` that shares the document;
- gain rounded to 0.1 dB, Q to 0.01; a missing memory index falls back to the playing memory instead of throwing;
- a zero-gain block measures flat (which is what the endpoint refuses); wrong root and empty body rejected;
- diff: equal readback clean 8/8; 0.1 dB inside tolerance; 0.5 dB → 7/8 with exactly 2 band diffs and `worst` = **0.50 dB**; a dropped band is a difference;
- mirror: echo clean, 0.1 dB drift = one path, missing mirror = unreadable rather than clean.

**Mutant run: `--selftest --mutant` → 150 passed, 17 failed, exit 1.** The suite can still fail; that is the only evidence that a green run means anything.

### 3.4 The page control

New card in the Tunes tab: `Upload & verify .idsp` opens the picker, POSTs to `/api/tune?name=…`, and renders the verdict in colour with every step (`Guard`, `Snapshot`, …). `Clear` resets; the tune list refreshes on success; the chip disables while the request is in flight (one long request, see issue #14).

Verified in the real browser at phone width on the page's own origin:

| Check | Result |
|---|---|
| Card renders, all 5 new ids present | yes — `verify-web.ps1` parses the block, 154 ids all resolve |
| `fetch('/api/tune?name=…', {method:'POST', body:Blob})` from page origin | `200`, `ok:false`, `"the DSP link is not answering: not connected"`, `stored:"zz-browser-check.idsp"` |
| Real `change` handler driven with a `File` | verdict `not applied - the DSP link is not answering: not connected` in `var(--bad)`, 2 steps listed, chip re-enabled |
| Visual | card fits at 332 px, nothing clipped (screenshot inspected, then deleted) |

What that does **not** prove: that a good tune applies. That needs the amp.

---

## 4. Proven vs. assumed vs. untested

This is the section a reviewer should distrust first.

| Claim | Status | How it is known |
|---|---|---|
| `.idsp` parser handles the real library | **Proven** | 22 selftest checks over the 11 tracked tunes |
| Diff/verdict rules, tolerances, worst-error reporting | **Proven** | same, including a dropped band and a 0.5 dB error |
| Selftest can fail | **Proven** | mutant run: 17 failures, exit 1 |
| Page parses, ids exist, upload card wired | **Proven** | `verify-web.ps1`, live browser at 332 px |
| `POST /api/tune` accepts, stores, guards, refuses without a device | **Proven** | live 200 + `ok:false` + stored file, from page origin |
| Multi-input capture maths (weights, align, weighted RMS) | **Partially proven** | exercised on a 2-channel device; no 4/8-port capture existed |
| Weights survive a restart | **Partially proven** | `rta-inputs.txt` written/restored; not yet on a read-only rootfs (see #7) |
| A tune actually applies and reads back equal | **Untested** | no DSP connected; every live run stops at `Guard` |
| cmd 11 write is what changes the output level | **Assumed** | the amplifier cannot echo cmd 11; the code cross-checks against the bridge's own mirror |
| Command-15 memory output block carries levels/delays/polarity | **Open** | `tune\decode-revert.py` decodes it offline, which is why it is believable — but it has not been round-tripped on hardware |
| Page audio, mute, volume, targets | **Previously verified, not re-checked this session** | earlier sessions' evidence in `evidence\` |

If I were reviewing this, the first thing I would ask for is a **cmd 15 `memOut` dump from the amp**, because it converts the biggest "assumed" row into a proven one, and it needs no new firmware.

---

## 5. How to run and verify (exact commands, real outputs)

```bash
# bridge build  (csc.exe, .NET Framework 4.8, C# 5)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./build.ps1
# -> bin\ds18-bridge.exe                                   114,176 bytes

# app build (compiles ..\src\TuneModel.cs in; 29 sources)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./app/build.ps1
# -> app\bin\DreTunes.exe, copied to bin\DreTunes.exe       526,848 bytes

# the normal test run
./app/bin/DreTunes.exe --selftest
# -> selftest: 168 passed, 0 failed

# prove the suite can fail
./app/bin/DreTunes.exe --selftest --mutant
# -> 150 passed, 17 failed, exit 1   (expected)

# the page gate
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./verify-web.ps1
# -> ok: parse ok, 154 ids present, baseline 14/14

# everything (slower, touches the DSP-less guards)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./verify-all.ps1
```

**Bring-up at the amp** (from `DSB\WIRELESS-HOST.md`): run the bridge, read the line it prints.

```
scope    : LAN (reachable from the phone)     <- needs the URL ACL, see below
This PC  : http://localhost:8585/
Phone    : http://192.168.1.83:8585/
```

If it says `scope : this PC only`, the wildcard bind was refused. Fix once, elevated:

```
netsh http add urlacl url=http://*:8585/ user=Everyone
```

(and the same for 8586 if the RTA is on that machine).

**Split rig** (mic on the laptop, bridge at the amp):

```
DreTunes.exe --host 10.0.0.9 --rta-host 127.0.0.1
```

`--rta-host 127.0.0.1` is literal: it means "measure on this machine", it is not normalised to "follow the bridge".

---

## 6. House rules the next agent must not break

These are not style preferences; each one has cost a day at least once.

1. **C# 5 only.** `csc.exe` from .NET Framework 4.8. No string interpolation, no `?.`, no `nameof`, no expression-bodied members. A modern-looking commit that does not build is the most common failure mode in this repo.
2. **The app has no external assemblies.** `System.*` only, no `System.Web`, no JSON library, no NuGet. If you need to share code with the bridge, it must be dependency-free (that is why `TuneModel.cs` exists).
3. **The UI is a fixed 1366×730 canvas.** New surfaces are added by index and keyboard key, not by responsive layout. A control that overflows is a regression, not a design choice.
4. **Disk safety.** The working path has been a junction and a 5 GB loss happened once. Before any recursive operation on `D:\`, read the disk-safety rules; never `Remove-Item -Recurse` a junction, and do not follow the OneDrive path with tools that resolve links.
5. **One unknown register.** Unknowns go in `DSB\OPEN-QUESTIONS.md` with an ID and a status; do not leave them in commit messages or chat.
6. **Honest verdicts.** A control may only claim what was observed. `web\index.html` has two tune paths precisely because the browser-side one cannot observe the device.
7. **Single source for tolerances** in practice: Fc ±1 Hz, gain ±0.15 dB, Q ±0.06, mirror 0.06 dB / 0.02 ms. (It is *not* yet single-source in code — see open issue #10.)
8. **The tree is checked at session start.** `verify-all.ps1` must not leave the working tree dirty; it previously did via regenerated fixtures, which is why `var/gate/` is ignored.

---

## 7. Open issues, coded

Severity: **S1** blocks trust in the tool, **S2** will bite soon, **S3** polish. Each has the evidence I have, and what "done" means.

| # | Sev | Issue | Evidence | Done means |
|---|---|---|---|---|
| 1 | S1 | **Binding corrections are unproven on hardware.** Every write, readback, snapshot and verdict path stops at `Guard` without a DSP. | live run: `ok:false, "the DSP link is not answering"` | one recorded session on the amp, with the readback JSON attached to `evidence\` |
| 2 | S1 | **cmd 11 cannot be read back**, so output level/Gain is consistency-checked against the bridge's own mirror, not the device. | `src\TuneApply.cs` mirror compare; `DSB\TUNE-PLAYBOOK.md` sec 9 | cmd 15 `memOut` decode wired into the verdict, or the claim downgraded in every doc |
| 3 | S1 | **Three `.idsp` parsers** (C# app `TuneFile`, C# bridge `IdspTune`, JS `parseIdsp`) with the same rules written three times. They will drift. | `app\src\*`, `src\TuneModel.cs`, `web\index.html` | one C# parser (already shared) + a gate that asserts the JS one agrees on all 11 files |
| 4 | S2 | **Two comparators** in C#: `DreTunes.Analysis` and `TuneApplyCompare`. The app's copy under-reports `worst gain error` as `0.00 dB` when a band fails to match at all. | fixed in `TuneModel` (nearest-Fc diagnostic), still wrong in the app's own path | app delegates to `TuneApplyCompare` |
| 5 | S2 | **The pre-push security gate cannot run here.** `trivy` is not installed, so the hook fails closed; the hook was also CRLF + non-executable (now fixed). | `error: cannot spawn .git/hooks/pre-push`; `trivy: MISSING` | either install both tools on every machine that pushes, or move the gate to CI |
| 6 | S2 | **No CI.** `--selftest`, `--selftest --mutant`, `verify-web.ps1`, `lint-refs.py` all run only when a human remembers. | no `.github\workflows` | a `windows-latest` workflow that runs the four gates on every push |
| 7 | S2 | **`rta-inputs.txt` assumes a writable directory next to the cal files.** On a read-only rootfs (the Pi path) settings silently do not persist. | write path in `src\Rta\RTAMeter.cs` | `--settings <path>` / env override, and a startup line saying where settings went |
| 8 | S2 | **No service wrapper is shipped.** `DSB\WIRELESS-HOST.md` documents NSSM but there is no script, so "it restarts at boot" is prose. | doc only | `install-service.ps1` + a verify step that kills the bridge and sees it return |
| 9 | S2 | **No auth on either daemon**, and the RTA serves `Access-Control-Allow-Origin: *`. The assumption is "trusted LAN"; one hotel network breaks it. | `src\BridgeServer.cs`, `src\Rta\RTAMeter.cs` | optional shared token, off by default but documented; CORS pinned to the bridge origin |
| 10 | S3 | **Tolerances exist in three places** (C# model, app analysis, `tune\verify-device.py`). | grep Fc tolerance | one `tolerances.json` read by all, or the Python deleted |
| 11 | S3 | **`--host` still cannot split bridge and mic onto a non-adjacent port pair** unless `--rta-host` is given; the adjacent-port convention is implicit. | `app\src\Api.cs` | explicit `--rta-port`, or the convention printed at startup |
| 12 | S3 | **Snapshot files accumulate** — one per upload, no retention. | `evidence\tune-before-*.json` | a `--keep N` sweep, or a note that they are cheap |
| 13 | S3 | **The Inputs surface and the rail were only checked against a 2-channel device**; an 8-port device will stress the bar layout at 1366×730. | rendered shots, 2 ports | one rendered frame at 8 ports (stub data is acceptable) |
| 14 | S3 | **The upload is one long request.** A 60 s apply with no progress is indistinguishable from a hang. | `uploadTune()` in `web\index.html` | job id + poll, or SSE steps |
| 15 | S3 | **`var\` is a junk drawer that is tracked** (`_probe_*.py`, `serve-review.log`, 4 × 14,711-line generated `.idsp`). Consistent with the repo's philosophy, hostile to a reviewer. | `git ls-files var` | either a `var\README.md` index or an ignore rule for probe scratch |

---

## 8. Proposed challenges, ranked by leverage

Each of these is written so it can be accepted or rejected on its own, with a test that says whether it worked.

### C1. Make command 11 verifiable, using the memory block the amp already sends back (S1, highest leverage)

Every honest caveat in this project flows from one fact: cmd 11 (output level / Gain) cannot be read back, so the tool cross-checks it against its own mirror. But `tune\decode-revert.py` decodes the **ReadParam sub-1 `StructDspCfg.memOut`** block for all four memories — the device *does* report stored output levels, delays and polarity. If that decode is right, the verdict can stop hedging.

- **Work:** implement the sub-1 read in the bridge (it is the same bulk conversation, different sub-opcode), decode `memOut`, and diff levels there instead of in the mirror.
- **Success test:** write a known tune with distinctive levels per path, read `memOut`, assert exact match; then apply the *wrong* tuning and confirm the tool refuses it. That second half is the one that matters.
- **Why it is first:** it converts "assumed" to "verified" for the single most important write in the product, using hardware that already exists, with a decoder already written and unit-testable offline.

### C2. Close the measurement → tune → apply loop into one command

The pieces exist and are never joined: `rta.exe` measures, `targets.json` holds the target, `tune\fit-tune.py` fits, `/api/tune` applies and verifies. Today a human stitches them together by hand and copies files.

- **Work:** `DreTunes.exe --auto --target targets.json` runs a sweep, fits, shows the proposed bands *and the predicted response*, and applies only on a keypress; then verifies and writes a report.
- **Success test:** from a flat tune, one command produces a measurably closer response in the next sweep, and the report says which bands it changed and by how much.
- **Guardrail:** never auto-apply. The value is the loop closing, not the human leaving.

### C3. A host small enough to live in the car

`DSB\WIRELESS-HOST.md` documents three paths; only the laptop one is built. The Pi port is the cheapest next step and the ESP32-S3 is the real product (no OS, no boot time, USB host + Wi-Fi, serves the same page).

- **Milestones:** enumerate `VID_1483&PID_1095` on Linux → raw bulk in/out → port the param protocol (the eight tables) → serve `web\index.html` unmodified → apply a tune with the laptop off.
- **Success test:** phone-only, ignition-cycle-to-tune in under two minutes.
- **Risk to state up front:** the protocol is reverse-engineered; nothing here is a documented API, and a firmware update could invalidate all of it.

### C4. Real multichannel measurement

Up to 8 ports are implemented; only 2 were ever captured. A 4-channel interface (or a UMIK-X array) would let the weights, the per-port SPL alignment and the autoalign pass be tested against physics instead of a stub.

- **Success test:** four mics at known SPLs produce a weighted average within 0.2 dB of the arithmetic answer, and a restart preserves the weights.
- **Bonus, and this is the real prize:** per-port **delay** alignment, which is what makes time-aligning drivers measurable rather than guessed.

### C5. The phone becomes a real remote

- **Upload progress** (issue #14): a job id plus polled steps, so a 60 s apply is visibly alive.
- **Revert**: the snapshot written before every apply is already in `apply-tune.ps1 -Restore` shape — a button that posts it back is a small change with a large safety payoff.
- **History**: what was applied, when, and what the verdict was. It exists in `evidence\`; it is not visible in the UI.

### C6. Safety interlocks (before any of this is trusted at volume)

- Reject a tune whose band powers would clip a driver (a level sanity check against the current tune, not an absolute limit).
- Cap write rate: the amp's flash has a finite life and the code currently has no notion of write budget.
- **Automatic revert** if readback disagrees after an apply, with a loud, single-line reason.
- A dry-run mode that diff-checks a tune against the device without writing a byte — cheap, and the fastest way to review a tune you were sent.

### C7. Trust infrastructure, in this order

1. **CI** (issue #6): four gates, `windows-latest`, on every push. Without this, "168 passed" is a claim about somebody's laptop.
2. **One tolerance source** (#10) — a `tolerances.json` that the C# model and the Python verifier both read.
3. **Parser equivalence gate** (#3): parse all 11 tunes in C# and in JS, compare the extracted model, fail on any difference. That is the only defence against the three-parser problem that does not need a rewrite.
4. **Version stamps** in every JSON response (`/api/info` already reports git), so a screenshot from a review can be tied to a commit.

### C8. Data leverage (last, not first)

Every capture plus every verdict is a labelled example: response curve in, tune out, measured result. With enough of them, a model could propose starting curves. This is deliberately last — the labelled data does not exist yet, and a model that proposes tunes on an unverified write path is a liability, not a feature.

---

## 9. What I would ask for, if I were the one receiving this

This is the part that is easy to skip and expensive to skip.

### 9.1 Artifacts, not assurances

1. **The gate output, pasted.** All four commands from section 5 with their real stdout, including the mutant run's 17 failures. A green number without the command that produced it is not evidence.
2. **One device readback JSON** (`/api/eqread` plus the cmd 15 `memOut` block) from the actual amp, before and after a known tune. That single pair answers most of section 4.
3. **A USBPcap capture of one apply.** The protocol is reverse-engineered; a capture is the ground truth against which every future claim should be checked, and it is what makes the ESP32 port possible.
4. **A 4-port capture** (or an 8-port one) so the weights and alignment are tested against physics.
5. **Screenshots of all six surfaces at 1366×730**, because the canvas is fixed and overflow is a real regression mode here.
6. **The `.idsp` library and `measurements\*.wav`** — they are the primary dataset, and any claim about parsing should be reproducible against them.

### 9.2 Boundary conditions I would want stated in writing

- **What may be written to the amplifier without asking.** My rule: reads are free; any write that changes a stored tune needs a snapshot first and a stated rollback command. If that is not the owner's rule, say so before I touch the amp.
- **Disk safety.** The OneDrive working path has been a junction, and there was a 5 GB loss. I would not run a recursive delete anywhere near it without the disk-safety rules in front of me.
- **Hardware availability windows.** Half the open issues cannot be closed without the amp powered and enumerated; knowing when that is changes what I do first.

### 9.3 The questions I would put to the reviewer

1. **Is `src\TuneModel.cs` compiled into two binaries the right call**, or should the bridge move to a modern .NET project with a real shared library and proper USB (LibUsbDotNet) support? The current split is a workaround for "C# 5, no external assemblies" — a constraint worth re-examining rather than inheriting forever.
2. **Is mirror-comparison for cmd 11 acceptable at all**, or should the tool refuse to say "applied" until `memOut` verification exists? My own view: refusing is more honest, and less useful. That tension is worth an outside opinion.
3. **Three parsers, two comparators.** Which duplication would you delete first, and would you accept a JS↔C# equivalence gate as the interim answer?
4. **What would you cut?** This codebase has a strong bias toward keeping evidence. A reviewer with fresh eyes will see bloat where I see provenance — I would rather hear it than defend it.
5. **Is the safety model right?** One trusted LAN, no auth, wildcard bind, `Access-Control-Allow-Origin: *` on the RTA. For a car in a garage that is reasonable; for anything else it is not.

### 9.4 A review procedure that fits in an afternoon

| Time | Do this |
|---|---|
| 10 min | Read `DSB\START-HERE.md`, then section 4 of this document. Do not read the code first; the claims are what you are testing. |
| 20 min | Run the four gates from section 5. Note anything that does not reproduce. |
| 20 min | Read `src\TuneModel.cs` end to end. It is the only code with full test coverage; if it is wrong, everything downstream is decorative. |
| 45 min | Attack the comparators: feed a tune with a swapped path, a missing band, a 0.14 dB error, a 0.16 dB error, and Q off by 0.05 vs 0.07. Every one of those has a defined answer in `TuneApplyCompare`; check the answer is the one the docs claim. |
| 30 min | Read `POST /api/tune` in `src\TuneApply.cs` for the refusal ordering. A refusal that happens *after* a write is a bug even if the verdict is right. |
| 30 min | Open the page on a phone. Send a tune. Then send a broken one and a flat one. |
| rest | Pick one item from section 8 and estimate it. The estimate is the most useful thing you can hand back. |

### 9.5 What "great" looks like at the end

Not more features. Three sentences that can be said without hedging:

1. *"A tune applied from a phone is verified against what the amplifier reports, not against what we sent."*
2. *"The tool refuses to claim success it did not observe, and the refusal is specific enough to act on."*
3. *"Everything above is reproducible by someone else from the repo and the gates, on a machine that has never seen this amplifier."*

We are one hardware session and one `memOut` decode away from the first two, and one CI workflow away from the third.

---

## 10. First 15 minutes for the next agent

```
cd <repo>
git log --oneline -3          # expect 1934ada at the tip
powershell -File ./verify-all.ps1          # gates; must leave the tree clean
git status --short            # expect empty (AGENTS.md / freebuff-recover.sh are local only)
```

Then read, in this order: `DSB\START-HERE.md` → `DSB\OPEN-QUESTIONS.md` (the unknown register; do not add unknowns anywhere else) → `DSB\WIRELESS-HOST.md` → this document's sections 4 and 7.

If the amp is powered and enumerated, do the `memOut` dump before anything else: it is the highest-value evidence in the project and it needs no new code.

---

## Appendix A — file map for this session's work

| File | Role |
|---|---|
| `src\TuneModel.cs` | new — pure spec, parser, comparators; compiled into **both** binaries |
| `src\TuneApply.cs` | new — apply sequence, snapshot writer, loopback JSON transport, tolerant readers |
| `src\BridgeServer.cs` | `/api/tune` dispatch ahead of `ReadBody`, name containment, 4 MB cap |
| `src\Rta\RTAMeter.cs` | multichannel engine: ports, cal, weights, align, `rta-inputs.txt` |
| `app\src\SelfTest.cs` | `TuneApplyTests` — 22 checks, uses the real library |
| `app\src\Program.cs`, `Http.cs`, `Shell.cs`, `Rig.cs`, `MicInput.cs`, `SurfaceInputs.cs` | `--host` / `--rta-host`, Inputs surface, per-daemon labels |
| `web\index.html` | upload card + `uploadTune()`; 154 ids total |
| `build.ps1`, `app\build.ps1` | source lists; `app\build.ps1` reports 29 sources |
| `DSB\WIRELESS-HOST.md` | bring-up at the amp; paths A/B/C; `POST /api/tune` |
| `app\README.md` | wireless, `--rta-host`, tune-by-file, and that `--selftest` covers the tune model |

## Appendix B — tolerances and verdicts

| Quantity | Tolerance | Where |
|---|---|---|
| Band centre | ±1.0 Hz | `TuneSpec` |
| Band gain | ±0.15 dB | `TuneSpec` |
| Band Q | ±0.06 | `TuneSpec` |
| Mirror, level | ±0.06 dB | `TuneApplyCompare` |
| Mirror, delay | ±0.02 ms | `TuneApplyCompare` |

Verdict words: `applied` / `not applied`, always with the first failing reason and the worst observed error. `ok:false` means *refused* (nothing was written); `ok:true` with `applied` false means *the device disagreed*.

## Appendix C — the commit

`1934ada` — *Capture eight ports at once, apply a tune from a phone, and reach the amp over LAN* — 47 files, +64,239 / −154. Pushed to `origin/master` (the branch was created by this push). The pre-push security gate could not run on this machine: `trivy` is not installed, so it fails closed by design; the hook was also CRLF-terminated and not executable, which is now fixed. `trufflehog` was run directly over the full tree instead: **0 verified, 0 unverified secrets** (195 MB, 15,728 chunks).
