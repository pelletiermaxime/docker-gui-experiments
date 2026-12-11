# Live Docker containers with NSH TSX

This is the TSX sibling of [the Rust-only NSH app](../nsh-containers/README.md).
Both use NSH 0.9.0, GTK 4 and the same read-only Bollard 0.21.1 loader. Here the
UI, filter and virtualized row bindings run in QuickJS. The `ferrydock/docker`
module exposes one async `Docker.list()` call. It retains the same 10-second
deadline, and a failed Refresh leaves the last successful rows visible.

Cargo compiles `App.tsx` with NSH's `compile_module` and embeds the generated
JavaScript in the release executable. There is no Node, browser or WebView at
runtime, and no NSH CLI or package-manager step for this single TSX module.
The binary links system GTK. Building requires Rust 1.100.0, GTK 4 development
packages, a C toolchain and libclang for the QuickJS bindings.

```sh
out="$PWD/.verification/nsh-tsx-live-comparison"
mkdir -p "$out/bin"
CARGO_TARGET_DIR="$out/builds/target" cargo build --release --locked -j 4 \
  --manifest-path experiments/live-docker/nsh-tsx-containers/Cargo.toml
install -m 755 "$out/builds/target/release/nsh-tsx-live-containers" "$out/bin/nsh-tsx"
env -u DISPLAY GDK_BACKEND=wayland GSK_RENDERER=vulkan "$out/bin/nsh-tsx"
```

The [live report](../../../.verification/gui-live-comparison/rapport.html#nsh-tsx)
uses the real Docker inventory. The [active list report](../../../.verification/active-list-comparison/rapport.html#scroll-nsh-tsx)
uses the same 1,000 synthetic containers and 120 Hz output as Rust NSH. To
reproduce, substitute `nsh-tsx` for `nsh` in the existing [idle](../nsh-containers/README.md)
and [active](../ACTIVE-LIST.md) driver commands. The live interaction check is
`python experiments/live-docker/verify_wayland.py functional nsh-tsx`.
