#!/usr/bin/env python3
"""Drive isolated Docker lists and measure changes in KWin window frames."""
import argparse
import contextlib
import hashlib
import http.server
import json
import os
from pathlib import Path
import re
import select
import socketserver
from statistics import median
import subprocess
import tempfile
import threading
import time

import gi
import numpy as np
from evdev import UInput, ecodes
from PIL import Image

for namespace in ("Gst", "GstApp", "GstVideo"):
    gi.require_version(namespace, "1.0")
from gi.repository import Gst, GstVideo

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".verification/active-list-comparison"
SLINT_BINARY = OUT / "builds/slint-target/release/slint-renderer-containers"
SLINT_HOVER_BINARY = SLINT_BINARY.with_name("slint-hover-containers")
SLINT_RENDERERS = {"slint-software": "software", "slint-wgpu": "femtovg-wgpu"}
NSH_TITLES = {"nsh": "FerryDock · Live NSH", "nsh-tsx": "FerryDock · Live NSH TSX"}
BLOOD = ("blood", "blood-static")
BINS = {
    **{name: (ROOT / "experiments/live-docker/blood-containers/build" / name, "FerryDock · Blood · live Docker") for name in BLOOD},
    "mygo-081": (OUT / "bin/mygo-081", "FerryDock · MyGo · live Docker"),
    "mygo-beta": (ROOT / ".verification/mygo-beta-20261207/bin/mygo-beta", "FerryDock · MyGo 1.0 beta · live Docker"),
    "gpui": (OUT / "builds/gpui-target/release/gpui-live-containers", "FerryDock · Live GPUI"),
    **{name: (ROOT / f".verification/{name}-live-comparison/bin/{name}", title) for name, title in NSH_TITLES.items()},
    **{name: (SLINT_BINARY, "FerryDock · Live Slint") for name in SLINT_RENDERERS},
}
TOTAL = 1000
CASES = (("broad", 17, 800), ("clear_broad", 14, TOTAL), ("narrow", 16, 25), ("clear_narrow", 14, TOTAL))
ROWS = [
    {"Id": hashlib.sha256(f"fixture-{i}".encode()).hexdigest(),
     "Names": [f"/{'queue' if i % 40 == 0 else 'api' if i % 5 == 0 else 'worker'}-{i:04}"],
     "Image": f"example/{('api', 'redis', 'postgres', 'relay')[i % 4]}:1.2",
     "State": "exited" if i % 7 == 0 else "running",
     "Status": "Exited (0) 2 days ago" if i % 7 == 0 else f"Up {1 + i % 9} hours"}
    for i in range(TOTAL)
]
FIXTURE = json.dumps(ROWS).encode()
IDS_HASH = hashlib.sha256("\n".join(sorted(row["Id"] for row in ROWS)).encode()).hexdigest()
SCROLL_EVENTS, SCROLL_HZ = 120, 60
MATCHED_WHEEL_UNITS = {"blood": 160, "blood-static": 160, "mygo-081": 77, "mygo-beta": 115, "gpui": 91,
                       "slint-software": 96, "slint-wgpu": 96, "nsh": 94, "nsh-tsx": 94}
CHECKPOINT_MS = tuple(range(250, 2000, 250))
FILTER_REPS = 10
POSITION = (400, 200)  # HDMI-A-1 logical coordinates at scale 1.


class DockerStub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, head=False):
        route = re.sub(r"^/v[\d.]+(?=/)", "", self.path.split("?", 1)[0])
        if route == "/_ping":
            body, kind = b"OK", "text/plain"
        elif route == "/version":
            body, kind = b'{"ApiVersion":"1.53","MinAPIVersion":"1.24"}', "application/json"
        elif route == "/containers/json" and not head:
            self.server.listings += 1
            body, kind = FIXTURE, "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Api-Version", "1.53")
        self.send_header("Ostype", "linux")
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_GET(self):
        self.reply()

    def do_HEAD(self):
        self.reply(head=True)


def command(*args):
    return subprocess.check_output(args, text=True, timeout=10).strip()


def wait_for(fn, seconds=8):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        result = fn()
        if result:
            return result
        time.sleep(0.05)
    raise TimeoutError(f"Condition not met: {fn.__name__}")


def ocr(image, mode=6, tsv=False):
    from io import BytesIO
    png = BytesIO()
    image.save(png, format="PNG")
    args = ["tesseract", "stdin", "stdout", "--psm", str(mode)]
    if tsv:
        args.append("tsv")
    return subprocess.check_output(args, input=png.getvalue(), stderr=subprocess.DEVNULL, timeout=4).decode().strip()


def view_count_roi(image):
    # The count is the only line containing '1000 / 1000' before any table rows.
    header = image.crop((0, 60, min(image.width, 960), 220)).resize((1920, 320))
    words = [line.split("\t") for line in ocr(header, tsv=True).splitlines()[1:]]
    for word in words:
        if len(word) > 11 and word[11].lower() == "containers":
            line = [w for w in words if w[1:5] == word[1:5] and len(w) > 11 and w[11]]
            joined = " ".join(w[11] for w in line)
            if not re.search(r"1[,.]?000\s*/\s*1[,.]?000", joined):
                continue
            y = 60 + min(int(w[7]) for w in line) // 2 - 4
            bottom = 60 + max(int(w[7]) + int(w[9]) for w in line) // 2 + 4
            return (16, y, 215, bottom)
    raise RuntimeError("Could not locate the 1000 / 1000 count in the captured window")


class WindowStream:
    def __init__(self, window_id):
        self.window_id = window_id
        self.helper = None
        self.pipeline = None
        self.frame_ready = threading.Condition()
        self.frames = []
        self.latest = None
        self.status_roi = None
        self.error = None
        self.row_deadlines = []
        self.row_crops = []
        self.previous_text = None
        self.text_frames = []

    def __enter__(self):
        self.helper = subprocess.Popen([OUT / "builds/kde-window", self.window_id], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, text=True, bufsize=1)
        try:
            serial = self.reply()
            self.pipeline = Gst.parse_launch(
                f"pipewiresrc target-object={serial} ! video/x-raw,format=(string){{BGRx,BGRA,RGBx,RGBA}} "
                "! appsink name=frames emit-signals=true sync=false max-buffers=3 drop=false"
            )
            self.pipeline.get_by_name("frames").connect("new-sample", self.on_sample)
            self.pipeline.set_state(Gst.State.PLAYING)
            wait_for(self.latest_sample)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        if self.pipeline:
            self.pipeline.set_state(Gst.State.NULL)
        if self.helper:
            self.helper.stdin.close()
            try:
                self.helper.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.helper.kill()
                self.helper.wait()
            self.helper.stdout.close()

    def check(self):
        if self.error:
            raise self.error
        if self.pipeline:
            error = self.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
            if error:
                raise RuntimeError(error.parse_error())

    def reply(self):
        if not select.select([self.helper.stdout], [], [], 4)[0]:
            raise TimeoutError("KWin helper did not answer")
        line = self.helper.stdout.readline().strip()
        if not line.isdecimal():
            raise RuntimeError(f"KWin helper returned {line!r}")
        return int(line)

    def send(self, event):
        self.helper.stdin.write(event + "\n")
        self.helper.stdin.flush()
        return self.reply()

    def latest_sample(self):
        self.check()
        with self.frame_ready:
            return self.latest

    @contextlib.contextmanager
    def pixels(self, sample):
        buffer = sample.get_buffer()
        info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
        ok, mapped = buffer.map(Gst.MapFlags.READ)
        if not ok:
            raise RuntimeError("Could not map the window frame")
        try:
            yield np.ndarray((info.height, info.width, 4), dtype=np.uint8, buffer=mapped.data,
                             offset=info.offset[0], strides=(info.stride[0], 4, 1)), info.finfo.name
        finally:
            buffer.unmap(mapped)

    def image(self):
        with self.pixels(self.latest_sample()) as (pixels, fmt):
            return Image.fromarray(pixels[:, :, [2, 1, 0] if fmt.startswith("BGR") else [0, 1, 2]].copy())

    @staticmethod
    def digest(pixels):
        return hashlib.blake2b(pixels.tobytes(), digest_size=8).hexdigest()

    def on_sample(self, sink):
        sample = sink.emit("pull-sample")
        arrival = time.monotonic_ns()
        try:
            with self.pixels(sample) as (pixels, _):
                roi = self.status_roi
                status = self.digest(pixels[roi[1]:roi[3], roi[0]:roi[2], :3]) if roi else None
                content = self.digest(pixels[230:610:2, 28:268:2, :3])
                if self.row_deadlines and arrival >= self.row_deadlines[0]:
                    target = self.row_deadlines.pop(0)
                    self.row_crops.append((target, arrival, pixels[224:625, 22:238, 1].copy()))
                moved = False
                if self.previous_text is not None:
                    mask = row_text_mask(pixels)
                    moved = text_change(self.previous_text, mask) >= 0.035
                    self.previous_text = mask
            pts = sample.get_buffer().pts
            with self.frame_ready:
                self.latest = sample
                self.frames.append((arrival, pts, status, content))
                if moved:
                    self.text_frames.append((arrival, pts))
                self.frame_ready.notify_all()
        except Exception as exc:
            self.error = exc
            return Gst.FlowReturn.ERROR
        return Gst.FlowReturn.OK

    def wait_status(self, marker, signature):
        limit = time.monotonic() + 2
        with self.frame_ready:
            while time.monotonic() < limit:
                for frame in self.frames:
                    if frame[0] >= marker and frame[2] == signature:
                        return frame[0]
                self.frame_ready.wait(timeout=0.04)
        self.check()
        raise TimeoutError("The expected count did not appear in the window stream")


def cpu_ticks(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[11]) + int(fields[12])


def check_focus(window):
    if command("kdotool", "getactivewindow") != window:
        raise RuntimeError("The experiment window lost focus; no more input was sent")


def check_count(image, roi, count):
    cropped = image.crop(roi)
    text = ocr(cropped.resize((cropped.width * 3, cropped.height * 3)), mode=7)
    normalized = text.replace(",", "").replace(".", "").replace(" ", "")
    if not re.match(rf"^{count}[\/|]1000", normalized):
        raise AssertionError(f"Expected {count}/1000, saw {text!r}")


def first_row(image):
    # OCR several rows, since a partially clipped first row might be unreadable.
    text = ocr(image.crop((20, 180, 240, 490)))
    matches = re.findall(r"(?:queue|api|worker)-\s*(\d{4})", text, re.I)
    if not matches:
        raise RuntimeError(f"Could not identify a fixture row: {text!r}")
    return int(matches[0])


def turn_wheel(mouse, notches):
    marker = time.monotonic_ns()
    # Real wheel reports carry both the legacy notch and its high-resolution units.
    mouse.write(ecodes.EV_REL, ecodes.REL_WHEEL, notches)
    mouse.write(ecodes.EV_REL, ecodes.REL_WHEEL_HI_RES, 120 * notches)
    mouse.syn()
    return marker


def row_text_mask(pixels):
    # Bright portions of the Name glyphs. The dark Fluent hover fill is excluded.
    return pixels[236:612, 30:180, 1] >= 140


def text_change(before, after):
    return np.count_nonzero(before ^ after) / max(1, np.count_nonzero(before | after))


def matched_wheel(mouse, units, i, fractional):
    # GTK gives these wheels whole detents. Spread them evenly over the slots
    # rather than assuming smaller high-resolution deltas move the same way.
    detents = ((i + 1) * units) // 120 - (i * units) // 120
    if not fractional:
        return turn_wheel(mouse, -detents) if detents else time.monotonic_ns()
    marker = time.monotonic_ns()
    if detents:
        mouse.write(ecodes.EV_REL, ecodes.REL_WHEEL, -detents)
    mouse.write(ecodes.EV_REL, ecodes.REL_WHEEL_HI_RES, -units)
    mouse.syn()
    return marker


def row_positions(strip):
    text = ocr(strip.resize((strip.width * 2, strip.height * 2)), tsv=True)
    rows = []
    for line in text.splitlines()[1:]:
        parts = line.split("\t")
        match = re.fullmatch(r"(?:queue|api|worker)-(\d{4})", parts[-1], re.I)
        if match and len(parts) == 12:
            rows.append((int(match[1]), (int(parts[7]) + int(parts[9]) / 2) / 2))
    if len(rows) < 5:
        raise RuntimeError(f"Need at least five readable row IDs to verify scroll position: {rows}")
    return rows


def checkpoint_positions(stream, initial, final, start):
    def strip(image):
        return image.crop((22, 224, 238, 625)).getchannel("G")

    rows = row_positions(strip(initial))
    pitch = median((yb - ya) / (b - a) for (a, ya), (b, yb) in zip(rows, rows[1:]) if b > a)
    assert 24 < pitch < 48, pitch

    def offset(image):
        return median(row - y / pitch for row, y in row_positions(image))

    origin = median(row - y / pitch for row, y in rows)
    checkpoints = [{"target_ms": (target - start) / 1e6, "capture_ms": (arrived - start) / 1e6,
                    "rows": offset(Image.fromarray(crop)) - origin}
                   for target, arrived, crop in stream.row_crops]
    assert len(checkpoints) == len(CHECKPOINT_MS), checkpoints
    assert all(point["capture_ms"] - point["target_ms"] < 45 for point in checkpoints), checkpoints
    return checkpoints, offset(strip(final)) - origin, pitch


def measure_filtering(stream, image, window, x, y, pilot):
    roi = view_count_roi(image)
    stream.status_roi = roi
    check_count(image, roi, TOTAL)
    check_focus(window)
    stream.send(f"M {x + 100} {y + roi[1] - 34}")
    stream.send("B")

    # Learn and OCR the actual count pixels for each state before timed trials.
    signatures = {}
    for label, key, count in CASES:
        marker = stream.send(f"K {key}")
        wait_for(lambda: stream.frames[-1][0] >= marker)
        time.sleep(0.15)
        check_count(stream.image(), roi, count)
        signatures[label] = stream.frames[-1][2]
    assert len(set(signatures.values())) == 3

    results = []
    for _ in range(2 if pilot else FILTER_REPS):
        check_focus(window)
        for label, key, count in CASES:
            marker = stream.send(f"K {key}")
            arrived = stream.wait_status(marker, signatures[label])
            results.append({"case": label, "expected_count": count, "latency_ms": (arrived - marker) / 1e6})
            time.sleep(0.08)
    return results


def measure_scroll(stream, image, window, x, y, mouse, pid, screenshot, units=None, fractional=False, hover=None):
    before = first_row(image)
    assert before == 0, before
    check_focus(window)
    if hover is not None:
        stream.send(f"M {x + 350} {y + 75}")
        time.sleep(0.18)
        neutral = np.asarray(stream.image())
        # Probe an odd row. The dark palette gives even rows the same color as hover.
        stream.send(f"M {x + 350} {y + 425}")
        time.sleep(0.18)
        over_rows = np.asarray(stream.image())
        changed = int(np.count_nonzero(np.any(neutral[236:612, 30:900] != over_rows[236:612, 30:900], axis=2)))
        difference = float(text_change(row_text_mask(neutral), row_text_mask(over_rows)))
        assert (changed > 1000 if hover == "on" else changed < 50), (hover, changed)
        assert difference < 0.035, (hover, difference)
    # Generate motion even when the previous pass left the pointer at the target.
    stream.send(f"M {x + 350} {y + 75}")
    stream.send(f"M {x + 350} {y + 390}")
    time.sleep(0.18)
    check_focus(window)
    if hover is not None:
        stream.previous_text = row_text_mask(np.asarray(stream.image()))
    first_frame_index = len(stream.frames) - 1
    ticks = cpu_ticks(pid)
    start = time.monotonic_ns()
    if units is not None:
        stream.row_deadlines = [start + ms * 1_000_000 for ms in CHECKPOINT_MS]
    inputs = []
    for i in range(SCROLL_EVENTS):
        deadline = start + i * 1_000_000_000 // SCROLL_HZ
        time.sleep(max(0, (deadline - time.monotonic_ns()) / 1e9))
        inputs.append(turn_wheel(mouse, -1) if units is None else matched_wheel(mouse, units, i, fractional))
    end = time.monotonic_ns()
    cpu = (cpu_ticks(pid) - ticks) / os.sysconf("SC_CLK_TCK")
    time.sleep(0.45)
    check_focus(window)
    after_image = stream.image()
    after = first_row(after_image)
    assert before + 10 < after < TOTAL - 20, (before, after)
    if screenshot:
        after_image.save(screenshot)

    prior = None
    frames = []
    for arrived, pts, _, content in stream.frames[first_frame_index:]:
        if inputs[0] <= arrived <= inputs[-1] and content != prior:
            frames.append({"arrival_ms": (arrived - inputs[0]) / 1e6, "pts_ns": pts})
        prior = content
    if len(frames) < 10 or any(b["pts_ns"] <= a["pts_ns"] for a, b in zip(frames, frames[1:])):
        raise RuntimeError("Not enough distinct scrolling frames with valid monotonic stream timestamps")
    result = {"first_readable_row_before": before, "first_readable_row_after": after,
              "input_times_ms": [(t - inputs[0]) / 1e6 for t in inputs], "content_frames": frames,
              "app_cpu_percent_one_core": 100 * cpu / ((end - start) / 1e9)}
    if units is not None:
        checkpoints, settled, pitch = checkpoint_positions(stream, image, after_image, start)
        result.update(average_wheel_units_per_slot=units, wheel_mode="fractional" if fractional else "spread-notches",
                      checkpoints=checkpoints, settled_rows=settled, row_height_pixels=pitch)
    if hover is not None:
        result.update(hover=hover, hover_probe={"changed_pixels": changed, "text_mask_difference": difference},
                      text_motion_frames=[{"arrival_ms": (arrived - inputs[0]) / 1e6, "pts_ns": pts}
                                          for arrived, pts in stream.text_frames if inputs[0] <= arrived <= inputs[-1]])
    return result


def scenario(name, run, phase, pilot=False, units=None, hover=None):
    binary, title = BINS[name]
    stem = f"{name}-{run}" if units is None else f"pace-{name}-{run}"
    if hover is not None:
        binary = SLINT_HOVER_BINARY
        stem = f"hover-{name}-{hover}-{run}"
    events = {ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_WHEEL_HI_RES],
              ecodes.EV_KEY: [ecodes.BTN_LEFT]}
    with tempfile.TemporaryDirectory(prefix="fd-active-") as temp, (OUT / "builds" / f"{stem}-{phase}.log").open("w+") as log, \
            UInput(events, name="FerryDock benchmark mouse") as mouse:
        sock = Path(temp) / "docker.sock"
        with socketserver.UnixStreamServer(str(sock), DockerStub) as server:
            server.listings = 0
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            env = dict(os.environ, DOCKER_HOST=f"unix://{sock}", GDK_BACKEND="wayland", GDK_SCALE="1",
                       GTK_A11Y="none", NO_AT_BRIDGE="1", WINIT_UNIX_BACKEND="wayland")
            for key in ("DISPLAY", "DOCKER_API_VERSION", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "MYGO_GPU", "MYGO_FRAME_STATS",
                        "SLINT_DEBUG_PERFORMANCE", "FERRYDOCK_ROW_HOVER"):
                env.pop(key, None)
            if name in SLINT_RENDERERS:
                env.update(FERRYDOCK_SLINT_BACKEND="winit", FERRYDOCK_SLINT_RENDERER=SLINT_RENDERERS[name],
                           WGPU_BACKEND="vulkan", WGPU_ADAPTER_NAME="Intel")
                if hover is not None:
                    env["FERRYDOCK_ROW_HOVER"] = hover
                if pilot and hover is None:
                    env["SLINT_DEBUG_PERFORMANCE"] = "refresh_lazy,console"
            if name in NSH_TITLES:
                env["GSK_RENDERER"] = "vulkan"
            app = subprocess.Popen([binary], env=env, stdout=log, stderr=log)
            try:
                def ready():
                    data = Path(log.name).read_text()
                    if app.poll() is not None:
                        raise RuntimeError(f"{name} exited before loading: {data[-600:]}")
                    if name == "gpui" or name in SLINT_RENDERERS:
                        match = re.search(r"Docker load: count=1000 .* ids=([^\n]+)", data)
                        return match and hashlib.sha256(match[1].replace(",", "\n").encode()).hexdigest() == IDS_HASH
                    if name in NSH_TITLES:
                        return bool(re.search(rf"^containers=1000 elapsed_ms=\d+ ids_sha256={IDS_HASH}$", data, re.M))
                    return f"containers=1000 ids_sha256={IDS_HASH}" in data

                wait_for(ready)

                def find_window():
                    ids = command("kdotool", "search", "--all", "--pid", str(app.pid), "--title", f"^{title}$").splitlines()
                    return ids[0] if len(ids) == 1 else None

                window = wait_for(find_window)
                command("kdotool", "windowmove", window, *map(str, POSITION))
                command("kdotool", "windowactivate", window)
                wait_for(lambda: command("kdotool", "getactivewindow") == window)
                def on_measured_output():
                    geometry = command("kdotool", "getwindowgeometry", window)
                    position = re.search(r"Position: (-?[\d.]+),\s*(-?[\d.]+)", geometry)
                    size = re.search(r"Geometry: ([\d.]+)x([\d.]+)", geometry)
                    if not position or not size:
                        return None
                    x, y, width, height = [round(float(value)) for value in (*position.groups(), *size.groups())]
                    if 0 <= x <= 2560 - width and 0 <= y <= 1440 - height:
                        return geometry, x, y, width, height
                    # KWin can finish placing a new window after the first move.
                    command("kdotool", "windowmove", window, *map(str, POSITION))

                geometry, x, y, width, height = wait_for(on_measured_output)
                with WindowStream(window) as stream:
                    def scaled_to_output():
                        caps = stream.latest_sample().get_caps().get_structure(0)
                        return abs(caps.get_value("width") - width) <= 1 and abs(caps.get_value("height") - height) <= 1

                    wait_for(scaled_to_output)
                    geometry, x, y, _, _ = wait_for(on_measured_output)
                    image = stream.image()
                    image_path = OUT / "builds" / f"{stem}-{phase}-initial.png"
                    image.save(image_path)
                    if pilot:
                        print(json.dumps({"app": name, "phase": phase, "geometry": geometry, "capture": image.size}))
                    command("kdotool", "windowactivate", window)
                    wait_for(lambda: command("kdotool", "getactivewindow") == window)
                    if phase == "filtering":
                        data = measure_filtering(stream, image, window, x, y, pilot)
                    else:
                        screenshot = (OUT / "builds" if pilot else OUT) / f"{stem}-scrolled.png" if pilot or (run == 1 and hover is None) else None
                        data = measure_scroll(stream, image, window, x, y, mouse, app.pid, screenshot, units,
                                              fractional=name in BLOOD or name == "gpui" or name in NSH_TITLES or name in SLINT_RENDERERS, hover=hover)
                        if not pilot and run == 1 and hover is None:
                            image.save(OUT / f"{stem}-initial.png")
                    assert server.listings == 1
                    record = {"app": name, "run": run,
                              "fixture_count": TOTAL, "fixture_ids_sha256": IDS_HASH,
                              "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                              "capture_pixels": list(image.size), "capture_caps": stream.latest_sample().get_caps().to_string(),
                              "window_geometry": geometry, phase: data}
                    if name in BLOOD:
                        maps = Path(f"/proc/{app.pid}/maps").read_text().splitlines()
                        libs = sorted({Path(line.split()[-1]).name for line in maps if "/libwgpu_native" in line or "/libvulkan_" in line})
                        assert (name == "blood") == any(lib.startswith("libwgpu_native") for lib in libs), libs
                        record["graphics_libraries"] = libs
                    if name in NSH_TITLES:
                        library_maps = Path(f"/proc/{app.pid}/maps").read_text().splitlines()
                        drivers = sorted({Path(line.split()[-1]).name for line in library_maps if "/libvulkan_" in line})
                        assert "libvulkan_intel.so" in drivers, drivers
                        record.update(gsk_renderer="vulkan", vulkan_drivers=drivers)
                    if name in SLINT_RENDERERS:
                        maps = Path(f"/proc/{app.pid}/maps").read_text().splitlines()
                        vulkan = sorted({line.split()[-1] for line in maps if "/libvulkan" in line})
                        assert (name == "slint-wgpu") == any("libvulkan_intel.so" in path for path in vulkan), vulkan
                        record.update(renderer=SLINT_RENDERERS[name], vulkan_libraries=vulkan)
                        if pilot and hover is None:
                            diagnostics = re.findall(r"Slint: Build config: release; Backend: .+", Path(log.name).read_text())
                            expected = "Backend: software" if name == "slint-software" else "FemtoVG renderer with WGPU backend"
                            assert any(expected.lower() in line.lower() for line in diagnostics), diagnostics
                            record["renderer_diagnostic"] = diagnostics
                    return record
            finally:
                if app.poll() is None:
                    app.terminate()
                    app.wait(timeout=5)
                server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", choices=(*BINS, "slint", "all"))
    parser.add_argument("--round", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--pilot", action="store_true")
    workload = parser.add_mutually_exclusive_group()
    workload.add_argument("--matched-speed", action="store_true", help="Run only the calibrated scroll comparison")
    workload.add_argument("--filter-only", action="store_true", help="Run only the filtering comparison")
    workload.add_argument("--hover-check", action="store_true", help="Compare Slint row highlighting on and off")
    parser.add_argument("--wheel-units", type=int, help="Override the calibrated delta for a single-app pilot; 120 is one notch")
    args = parser.parse_args()
    if args.hover_check and args.app not in (*SLINT_RENDERERS, "slint"):
        parser.error("--hover-check requires Slint")
    if args.wheel_units is not None and not (args.matched_speed and args.pilot and args.app in BINS and 1 <= args.wheel_units <= 360):
        parser.error("--wheel-units requires a single-app --matched-speed --pilot and a value in [1, 360]")
    if os.environ.get("XDG_SESSION_TYPE") != "wayland" or os.environ.get("XDG_CURRENT_DESKTOP") != "KDE":
        parser.error("This benchmark requires a KDE Wayland session")
    Gst.init(None)
    before = command("kdotool", "getactivewindow")
    try:
        if args.app == "all":
            apps = [name for name, (binary, _) in BINS.items() if name not in (*NSH_TITLES, *BLOOD) or binary.is_file()]
        else:
            apps = list(SLINT_RENDERERS) if args.app == "slint" else [args.app]
        shift = (args.round - 1) % len(apps)
        order = apps[shift:] + apps[:shift]
        for name in order:
            print(f"Benchmarking {name}, round {args.round}", flush=True)
            save_dir = OUT / "builds" if args.pilot else OUT
            if args.hover_check:
                for hover in (("on", "off") if args.round % 2 else ("off", "on")):
                    record = scenario(name, args.round, "scroll", args.pilot, units=MATCHED_WHEEL_UNITS[name], hover=hover)
                    (save_dir / f"hover-{name}-{hover}-{args.round}.json").write_text(json.dumps(record, indent=2) + "\n")
                    scroll = record["scroll"]
                    print(f"{name}, hover {hover}: {scroll['hover_probe']['changed_pixels']} pixels in static hover probe, "
                          f"{len(scroll['text_motion_frames'])} text-motion frames, {scroll['settled_rows']:.1f} settled rows", flush=True)
                continue
            if args.filter_only:
                record = scenario(name, args.round, "filtering", args.pilot)
                (save_dir / f"filter-{name}-{args.round}.json").write_text(json.dumps(record, indent=2) + "\n")
                print(f"{name}: {len(record['filtering'])} filter actions", flush=True)
                continue
            if args.matched_speed:
                units = args.wheel_units or MATCHED_WHEEL_UNITS[name]
                record = scenario(name, args.round, "scroll", args.pilot, units=units)
                stem = f"pace-{name}-{units}" if args.pilot else f"pace-{name}-{args.round}"
                (save_dir / f"{stem}.json").write_text(json.dumps(record, indent=2) + "\n")
                print(f"{name}: {units} units, positions "
                      f"{[round(point['rows'], 1) for point in record['scroll']['checkpoints']]}, "
                      f"settled {record['scroll']['settled_rows']:.1f}", flush=True)
                continue
            record = scenario(name, args.round, "scroll", args.pilot)
            filter_run = scenario(name, args.round, "filtering", args.pilot)
            assert all(record[key] == filter_run[key] for key in ("binary_sha256", "fixture_ids_sha256", "capture_pixels", "capture_caps"))
            record["filtering"] = filter_run["filtering"]
            (save_dir / f"{name}-{args.round}.json").write_text(json.dumps(record, indent=2) + "\n")
            print(f"{name}: {len(record['filtering'])} filter actions, {len(record['scroll']['content_frames'])} scroll frames", flush=True)
    finally:
        if before:
            # Restore the previous window if present. Do not close or alter it.
            with contextlib.suppress(subprocess.CalledProcessError, subprocess.TimeoutExpired):
                command("kdotool", "windowactivate", before)
