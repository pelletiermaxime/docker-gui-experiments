# Blood · live Docker containers

This Linux experiment uses Blood 0.0.19, its native `ui` and `ui.app` packages,
and wgpu-native 29. It requests all containers at launch and on Refresh or F5.
Search matches name, image and state. Use the wheel or Page Up and Page Down
to scroll the virtualized rows.

## Build and run

Install [Blood](https://github.com/anomalyco/blood), Clang 19 or newer with
LLD, binutils, a Vulkan driver and the development files for Wayland, XCB,
xkbcommon, FreeType, HarfBuzz, Fontconfig and wgpu-native v29. The measured
CachyOS package `wgpu-native 29.0.1.1-1` supplies the headers and both libraries.

From this directory, run

```sh
blood pkg fetch
./build.sh
./build/blood
```

For the same UI with wgpu linked from its static archive, run

```sh
./build.sh static
./build/blood-static
```

Set `WGPU_ARCHIVE` if Clang cannot locate `libwgpu_native.a`. Both executables
still use system libraries for fonts, windowing and the Vulkan driver.
The script checks for the headers and verifies the expected shared-library
dependency with `readelf`. Run `blood check` and `blood lint` normally.

The pinned Linux UI uses inline assembly to declare ELF library dependencies.
Blood 0.0.19 disables it in dependency builds. The project-local `blood-clang`
adapter enables it only for the pinned UI package's Linux C sources. Changing
the UI revision requires reviewing that exception. No system or cache patch
is needed.

## Docker access

The default endpoint is `unix:///var/run/docker.sock`. Override it with
`DOCKER_HOST=unix:///absolute/socket/path`. This client supports local Unix
sockets only. It has no Docker CLI, SDK, context discovery or version negotiation.
It issues a single read-only `GET /v1.45/containers/json?all=1` per load.
The daemon must accept API 1.45. The worker uses a nonblocking socket, a
10-second I/O deadline, a 64 MiB HTTP response limit and a 20,000-row limit
after JSON decoding. Failures leave the previous list and query visible.
Closing during a pending read can wait for the worker's deadline.

## Measurements

See the [Blood build and size report](../../../.verification/gui-live-comparison/blood.html).
The [active list comparison](../../../.verification/active-list-comparison/rapport.html#scroll-blood)
covers scrolling and filtering on native Wayland using the [synthetic workload](../ACTIVE-LIST.md).

For clean build timings, use a fresh source directory for each run with
`package.lock` and the fetched packages present, without a project store.
Time `./build.sh dynamic` or `./build.sh static`, then repeat the identical
command for the no-change rebuild. The development timings include failed
compiler and package commands. Blood installation is excluded.

From this directory, the following measures three launches of each binary
on XWayland. The ignored output includes screenshots of real container names.

```sh
export DOCKER_HOST=unix:///var/run/docker.sock
for run in 1 2 3; do
  for app in blood blood-static; do
    python ../measure.py "$app" "build/$app" --output build/runtime --run "$run"
  done
done
```
