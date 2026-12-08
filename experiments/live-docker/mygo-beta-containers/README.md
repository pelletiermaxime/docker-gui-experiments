# Live containers · Go + MyGo 1.0 beta

The same read-only list as [MyGo 0.8.1](../mygo-containers/README.md), with
MyGo `v1.0.0-beta.6` (`5762a626949accfbaa42a811c9313c00acd76139`) and the same
official Moby Go client `v0.6.2`. The beta is a separate app so the earlier
source, dependencies, and measured results stay reproducible.

MyGo 1.0 views are mounted once. The query and loaded rows feed a memo that
drives the keyed, virtualized table and visible count. Refresh is a click
handler, and the Docker goroutine uses `Context.Post` to publish its result
on the UI thread. The ten-second timeout, all-states request, 20,000-row
retention limit, and preservation of the last successful list are unchanged.

Read the [beta announcement](https://mygo.run/blog/introducing-mygo-1-0-beta),
[migration guide](https://mygo.run/docs/ui/migration), and
[beta.6 changes](https://github.com/egoist/mygo/releases/tag/v1.0.0-beta.6).
Upstream's `mygo migrate-ui` CLI can rewrite syntax and flag manual steps.
The port here explicitly models state and events rather than mechanically
rebuilding the old view on every change.

## Build and launch

Go 1.27.3 or newer, GTK 4.14 or newer, a Vulkan-capable Linux graphics stack
for the measured GPU path, and access to Docker Engine. No Bun, WebKitGTK,
or local MyGo checkout is needed for this native-only app.

```sh
cd experiments/live-docker/mygo-beta-containers
CGO_ENABLED=0 go build -mod=readonly -buildvcs=false -p 4 -trimpath \
  -tags mygo_noinspector -ldflags '-s -w -X github.com/egoist/mygo.production=1' \
  -o build/mygo-beta-containers .
env -u DISPLAY GDK_BACKEND=wayland ./build/mygo-beta-containers
```

## Reproduce the report entry

From the repository root, prefetch Go dependencies, then run the existing
benchmark harness in sequence. The KDE Plasma Wayland driver needs `kdotool`,
Spectacle, PyGObject/AT-SPI, and `ydotoold` with user access to `/dev/uinput`.
It uses a temporary keyboard, confirms the experiment window is active before
sending input, and captures that window only. The renderer diagnostic is
separate from resource sampling. Existing build-run directories are not reused.
The shared gallery uses a separate capture with example names and images so
the report does not show local project metadata. Measurements use live data.

```sh
(cd experiments/live-docker/mygo-beta-containers && go mod download)
python experiments/live-docker/benchmark.py mygo-beta
python experiments/live-docker/verify_wayland.py functional mygo-beta
python experiments/live-docker/verify_wayland.py renderer mygo-beta
for run in 1 2 3; do
  python experiments/live-docker/verify_wayland.py measure mygo-beta --run "$run" || break
done
python experiments/live-docker/verify_wayland.py gallery mygo-beta
python experiments/live-docker/summarize_wayland.py --mygo-beta
python .verification/gui-live-comparison/build_report.py
```

See the [report entry](../../../.verification/gui-live-comparison/rapport.html#mygo-beta)
and [raw evidence](../../../.verification/mygo-beta-20261207/summary.json).
The earlier 0.8.1 measurement used COSMIC, OpenGL, a different Go toolchain,
and a different Docker inventory. The results are not a controlled attribution
of any performance change to MyGo alone.
