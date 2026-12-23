# Active list comparison

[Open the separate report](../../.verification/active-list-comparison/rapport.html).
It compares MyGo 0.8.1, MyGo 1.0.0-beta.6, gpui-pre 0.3.11, Slint 1.18.1
with software rendering and FemtoVG/WGPU, NSH 0.9.0 in Rust and TSX, and
Blood 0.0.19 with dynamic and static wgpu on a seeded
1,000-container inventory. It does not change the earlier idle results.

The driver supplies a private Unix socket serving Docker negotiation and list
requests only. It verifies all IDs, calibrates the visible count for `w` (800
matches), `q` (25 matches), and an empty query, then records ten samples for
each key action per run. Scrolling starts from row zero in a separate fresh
window and uses calibrated wheel input to cover 5,760 pixels in two seconds
(180 rows at 32 px, or 160 Slint rows at 36 px). App order rotates across three
rounds. A KDE capture stream watches only the verified
experiment window. The timing ends at a captured frame, not at a panel photon
or the end of an in-process function.

## Reproduce on the measured KDE host

Use KDE Wayland with an accessible 120 or 144 Hz HDMI output at logical position
`0,0` and scale 1, access to `/dev/uinput`, and no concurrent desktop input.
The driver expects KWin's window screencast and fake-input interfaces, `kdotool`,
GStreamer/PipeWire, PyGObject, NumPy, Pillow, Python evdev, Tesseract, a C
compiler, and Wayland development tools. The capture and temporary input
device stop at the end of each run. The protocol does not access real Docker.

Build the live release binaries documented in [MyGo 0.8.1](mygo-containers/README.md),
[MyGo beta](mygo-beta-containers/README.md), and [GPUI](gpui-containers/README.md).
Before measurement, put the stripped 0.8.1 binary at
`.verification/active-list-comparison/bin/mygo-081` and the stripped beta at
`.verification/mygo-beta-20261207/bin/mygo-beta`. For GPUI the driver expects
`.verification/active-list-comparison/builds/gpui-target/release/gpui-live-containers`,
which this Cargo command produces from the repository root:

```sh
CARGO_TARGET_DIR="$PWD/.verification/active-list-comparison/builds/gpui-target" \
  cargo build --release --locked -j 4 --manifest-path experiments/live-docker/gpui-containers/Cargo.toml
CARGO_TARGET_DIR="$PWD/.verification/active-list-comparison/builds/slint-target" SLINT_STYLE=fluent \
  cargo build --release --locked -j 4 --no-default-features --features software,femtovg-wgpu \
  --manifest-path experiments/live-docker/slint-renderers/Cargo.toml
bash experiments/live-docker/prepare-active-capture.sh
for round in 1 2 3; do
  python experiments/live-docker/active_list_benchmark.py all --matched-speed --round "$round" || exit
  python experiments/live-docker/active_list_benchmark.py all --filter-only --round "$round" || exit
done
python .verification/active-list-comparison/build_report.py
```

To reproduce the NSH rows, build the pinned binary from the
[Rust instructions](nsh-containers/README.md) or [TSX instructions](nsh-tsx-containers/README.md)
and substitute `nsh` or `nsh-tsx` for `all` in both commands.

For Blood, [build both executables](blood-containers/README.md) and run
the two commands with each of `blood` and `blood-static` in place of `all`.
Run dynamic first in rounds 1 and 3 and static first in round 2 for each
workload. Both use 160 high-resolution wheel units per input slot.
NSH and Blood ran at 120 Hz on the same scale-1 output. Earlier runs used
144 Hz, which can affect the observed frame gaps and filter latency.

Use `slint` instead of `all` to rerun just the two Slint modes. They run from
the same release binary. The driver selects `software` or `femtovg-wgpu` at
launch, requests Intel Vulkan for WGPU, and checks the loaded driver in every
run. The archived renderer names come from a separate diagnostic pilot, not
from the timed passes.

For the row-hover A/B, `bash experiments/live-docker/prepare-slint-hover.sh`
builds a separate binary from private copies of the app and Slint compiler.
The patch adds a runtime toggle for the row’s hover styling and leaves wheel
routing and pointer handling unchanged. Run `slint --hover-check --round N`
for each of the three rounds. The driver verifies the toggle on a stationary
row, uses the same pointer location and scroll input in both conditions, and
records changes in the row text separately from changes in the full list crop.
The hover runs are archived in `hover-slint-*.json` and are not part of the report.

The driver verifies row positions from window captures every 250 ms, not just
from the final frame. The `--wheel-units` override is for single-app pilot
calibration only. The original same-wheel-input traces remain archived in the
initial per-app run files, but are not included in the report. Those files also
provide the filtering results until replaced with standalone `filter-*.json`.

Raw frame timestamps, wheel dispatch times, filter latencies and binary hashes
are in the per-run JSON. The report summarizes the main runs and includes synthetic
window captures. A `--pilot` run writes only to the ignored `builds/` directory.
