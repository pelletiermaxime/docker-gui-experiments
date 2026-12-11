# Live Docker containers with NSH

This Rust-only [NSH v0.9.0](https://github.com/longbridge/nsh/releases/tag/v0.9.0)
app uses the Linux GTK 4 backend and the native, recycled `list` widget.
Bollard v0.21.1 queries every container state on a background worker. The UI
shows name, image, state and status. Search matches name, image and state
case-insensitively. Manual Refresh keeps the prior list if the request fails.
There is no polling and the app never changes Docker resources.

From the repository root, build with Rust 1.100.0 and the GTK 4 development
packages. The measured configuration also needs a working Wayland and Vulkan
stack. The standalone ELF links system libraries but bundles no JS runtime.

```sh
out="$PWD/.verification/nsh-live-comparison"
mkdir -p "$out/bin"
CARGO_TARGET_DIR="$out/builds/target" cargo build --release --locked -j 4 \
  --manifest-path experiments/live-docker/nsh-containers/Cargo.toml
install -m 755 "$out/builds/target/release/nsh-live-containers" "$out/bin/nsh"
env -u DISPLAY GDK_BACKEND=wayland GSK_RENDERER=vulkan "$out/bin/nsh"
```

The benchmark uses the same binary for both workloads. The idle driver reads
real Docker without changing it, checks the complete ID set against a separate
list request, and keeps real-inventory screenshots in an ignored directory.
The public gallery capture uses replacement names, images and status text.
The active-list driver uses a private Docker socket with 1,000 synthetic rows.

```sh
for run in 1 2 3; do
  python experiments/live-docker/verify_wayland.py measure nsh --run "$run" || exit
done
python experiments/live-docker/verify_wayland.py gallery nsh
python .verification/gui-live-comparison/build_report.py
```

[Live Docker and idle measurements](../../../.verification/gui-live-comparison/rapport.html#nsh) ·
[Active list workload and reproduction](../ACTIVE-LIST.md) ·
[Active list measurements](../../../.verification/active-list-comparison/rapport.html).
