"""Render the synthetic interaction experiment, independently of the idle report."""
import base64
import json
import re
from fractions import Fraction
from pathlib import Path
from statistics import median, quantiles

OUT = Path(__file__).resolve().parent
APPS = {
    "mygo-081": ("MyGo 0.8.1", "GTK 3 / OpenGL", "Go 1.27.4-X:nodwarf5", "1dfa5a1f912b"),
    "mygo-beta": ("MyGo 1.0.0-beta.6", "GTK 4 / Vulkan", "Go 1.27.4-X:nodwarf5", "5762a626949a"),
    "gpui": ("GPUI-pre 0.3.11", "wgpu / Vulkan", "Rust 1.100.0", "Cargo.lock"),
}
SLINT = {
    "slint-software": ("Slint 1.18.1 · software", "Winit / CPU", "Rust 1.100.0", "Cargo.lock"),
    "slint-wgpu": ("Slint 1.18.1 · FemtoVG", "Winit / WGPU / Vulkan", "Rust 1.100.0", "Cargo.lock"),
}
if any(OUT.glob("pace-slint-*.json")):
    APPS.update(SLINT)
NSH = {
    "nsh": ("NSH 0.9.0", "GTK 4 / Vulkan", "Rust 1.100.0", "v0.9.0"),
    "nsh-tsx": ("NSH 0.9.0 · TSX", "GTK 4 / Vulkan · QuickJS", "Rust 1.100.0 + NSH TSX compiler", "v0.9.0"),
}
APPS.update({key: app for key, app in NSH.items() if (OUT / f"pace-{key}-1.json").exists()})
CASES = {"broad": 800, "clear_broad": 1000, "narrow": 25, "clear_narrow": 1000}
TARGET_PIXELS = 5760  # 180 rows at 32 px in the original three implementations.


def stats(values):
    return {"median": median(values), "p95": quantiles(values, n=100, method="inclusive")[94],
            "min": min(values), "max": max(values), "n": len(values)}


def capture_hz(run):
    return float(Fraction(re.search(r"max-framerate=\(fraction\)(\d+/\d+)", run["capture_caps"])[1]))


def matched_speed(data):
    result = {"duration_seconds": 2, "target_pixels": TARGET_PIXELS, "input_slots_per_second": 60, "apps": {}}
    cells = []
    for key, base in data["apps"].items():
        runs = [json.loads((OUT / f"pace-{key}-{n}.json").read_text()) for n in (1, 2, 3)]
        gaps, rates, updates, cpu, finishes, errors = [], [], [], [], [], []
        pixel_rates, pixel_finishes, pixel_errors = [], [], []
        for run, original in zip(runs, base["runs"]):
            assert all(run[k] == original[k] for k in ("app", "run", "binary_sha256", "fixture_ids_sha256"))
            assert capture_hz(run) == capture_hz(original)
            assert all(abs(a - b) <= 1 for a, b in zip(run["capture_pixels"], original["capture_pixels"]))
            scroll = run["scroll"]
            pitch = scroll["row_height_pixels"]
            assert scroll["first_readable_row_before"] == 0 and 24 < pitch < 48
            points = scroll["checkpoints"]
            assert [point["target_ms"] for point in points] == list(range(250, 2000, 250))
            frames, inputs = scroll["content_frames"], scroll["input_times_ms"]
            assert len(inputs) == 120 and abs(inputs[-1] - 119 * 1000 / 60) < 10
            gaps.extend((b["pts_ns"] - a["pts_ns"]) / 1e6 for a, b in zip(frames, frames[1:]))
            updates.append(1000 * len(frames) / inputs[-1])
            cpu.append(scroll["app_cpu_percent_one_core"])
            rate = 1000 * (points[-1]["rows"] - points[0]["rows"]) / (points[-1]["capture_ms"] - points[0]["capture_ms"])
            rates.append(rate)
            pixel_rates.append(rate * pitch)
            finishes.append(scroll["settled_rows"])
            pixel_finishes.append(scroll["settled_rows"] * pitch)
            for point in points:
                offset = abs(point["rows"] * pitch - TARGET_PIXELS * point["capture_ms"] / 2000)
                pixel_errors.append(offset)
                errors.append(offset / pitch)
        assert gaps and min(gaps) > 0
        app = {"mid_run_rows_per_second": stats(rates), "settled_rows": stats(finishes), "max_checkpoint_error_rows": max(errors),
               "mid_run_pixels_per_second": stats(pixel_rates), "settled_pixels": stats(pixel_finishes), "max_checkpoint_error_pixels": max(pixel_errors),
               "scroll_frame_interval_ms": stats(gaps), "scroll_content_updates_per_second": stats(updates),
               "scroll_app_cpu_percent_one_core": stats(cpu), "runs": runs}
        result["apps"][key] = app
        values = (f"{median(pixel_rates):,.0f}", f"{median(updates):.1f}",
                  f'{app["scroll_frame_interval_ms"]["p95"]:.1f}', f"{median(cpu):.1f}%")
        cells.append(f'<tr id="scroll-{key}"><th scope="row">{base["name"]}<br><small>{base["display_hz"]:.0f} Hz</small></th>' + "".join(f'<td>{value}</td>' for value in values) + '</tr>')
    data["matched_speed"] = result
    speeds = [app["mid_run_pixels_per_second"]["median"] for app in result["apps"].values()]
    old, beta = (result["apps"][key] for key in ("mygo-081", "mygo-beta"))
    old_updates = old["scroll_content_updates_per_second"]["median"]
    beta_updates = beta["scroll_content_updates_per_second"]["median"]
    finish_min = min(app["settled_pixels"]["min"] for app in result["apps"].values())
    finish_max = max(app["settled_pixels"]["max"] for app in result["apps"].values())
    slint_note = ""
    if SLINT.keys() <= result["apps"].keys():
        soft, gpu = (result["apps"][key] for key in SLINT)
        assert len({run["binary_sha256"] for app in (soft, gpu) for run in app["runs"]}) == 1
        evidence = json.loads((OUT / "slint-renderer-observation.json").read_text())
        for observation in evidence["modes"]:
            key = observation["app"]
            for run in (*result["apps"][key]["runs"], *data["apps"][key]["runs"]):
                assert all(run[k] == observation[k] for k in ("binary_sha256", "renderer", "vulkan_libraries"))
        data["slint_renderer_observation"] = evidence
        soft_cpu, gpu_cpu = (app["scroll_app_cpu_percent_one_core"]["median"] for app in (soft, gpu))
        soft_updates, gpu_updates = (app["scroll_content_updates_per_second"]["median"] for app in (soft, gpu))
        slint_note = f'''<p><strong>Same Slint binary, two renderers.</strong> Software produced {soft_updates:.0f} visible updates/s at {soft_cpu:.1f}% of one CPU core. FemtoVG/WGPU produced {gpu_updates:.0f} updates/s at {gpu_cpu:.1f}%.</p>'''
    return f'''<section id="matched-speed"><h2>Scrolling</h2>
<p>At roughly <strong>2,880 pixels/s</strong>, the MyGo beta showed <strong>{beta_updates:.0f} visible updates/s</strong>, versus <strong>{old_updates:.0f}</strong> for 0.8.1, with shorter gaps between updates.</p>
<div class="table"><table><thead><tr><th scope="col">App</th><th scope="col">Pixels/s</th><th scope="col">Visible updates/s</th><th scope="col">p95 gap (ms)</th><th scope="col">App CPU · 1 core</th></tr></thead><tbody>{''.join(cells)}</tbody></table></div>
{slint_note}
<p class="muted">The target was 5,760 px in two seconds (180 rows at 32 px). Pixel speed keeps the comparison fair when row heights differ. Passes ended at {finish_min:,.0f}–{finish_max:,.0f} px, with median speeds of {min(speeds):,.0f}–{max(speeds):,.0f} px/s. Positions were checked every 250 ms. Updates count changes in the captured list, not monitor refreshes.</p></section>'''


data = {"fixture_count": 1000, "rounds": 3, "display_hz": 144,
        "system": "KDE Plasma / native Wayland, scale 1, HDMI-A-1",
        "cpu": "Intel Core Ultra 7 155H", "kwin": "6.8.4", "pipewire": "1.6.12", "apps": {}}
filter_rows = []
gallery = []
fixtures = set()
for app, (name, renderer, compiler, revision) in APPS.items():
    runs = []
    for n in (1, 2, 3):
        path = OUT / f"filter-{app}-{n}.json"
        run = json.loads((path if path.exists() else OUT / f"{app}-{n}.json").read_text())
        run.pop("scroll", None)  # The original scroll traces remain in the individual run files.
        runs.append(run)
    assert all(run["app"] == app and run["fixture_count"] == 1000 for run in runs)
    assert len({run["binary_sha256"] for run in runs}) == 1
    fixtures.update(run["fixture_ids_sha256"] for run in runs)
    rates = {capture_hz(run) for run in runs}
    assert len(rates) == 1
    hz = rates.pop()
    assert hz > 0 and (app in NSH or round(hz) == 144)
    for run in runs:
        for case, expected in CASES.items():
            matches = [sample for sample in run["filtering"] if sample["case"] == case]
            assert len(matches) == 10 and all(s["expected_count"] == expected and s["latency_ms"] > 0 for s in matches)
    keys = {case: stats([s["latency_ms"] for run in runs for s in run["filtering"] if s["case"] == case]) for case in CASES}
    data["apps"][app] = {"name": name, "renderer": renderer, "compiler": compiler, "revision": revision,
                         "display_hz": hz, "filter_latency_ms": keys, "runs": runs}
    filters = "".join(f'<td>{entry["median"]:.1f} / {entry["p95"]:.1f}</td>' for entry in keys.values())
    filter_rows.append(f'<tr><th scope="row">{name}<br><small>{hz:.0f} Hz</small></th>{filters}</tr>')
    screenshot = base64.b64encode((OUT / f"pace-{app}-1-scrolled.png").read_bytes()).decode()
    gallery.append(f'<figure><img src="data:image/png;base64,{screenshot}" alt="{name} after the matched-speed run">'
                   f'<figcaption><strong>{name}</strong> · {renderer}<br>{compiler} · {revision}</figcaption></figure>')
assert len(fixtures) == 1
data["fixture_ids_sha256"] = fixtures.pop()
data["measurement_date"] = "2026-12-07"
matched_section = matched_speed(data)
raw = json.dumps(data, indent=2) + "\n"
(OUT / "summary.json").write_text(raw)
download = base64.b64encode(raw.encode()).decode()
old, beta = [data["apps"][app] for app in ("mygo-081", "mygo-beta")]
old_filter_p95 = old["filter_latency_ms"]["narrow"]["p95"]
beta_filter_p95 = beta["filter_latency_ms"]["narrow"]["p95"]
filter_note = f"The two MyGo builds had nearly identical medians. The beta had a longer tail on the narrow query ({beta_filter_p95:.1f} ms p95 versus {old_filter_p95:.1f} ms on 0.8.1)."
if SLINT.keys() <= data["apps"].keys():
    soft, gpu = (data["apps"][key]["filter_latency_ms"] for key in SLINT)
    filter_note = (f'Slint software was quicker on the broad query ({soft["broad"]["median"]:.1f} vs. {gpu["broad"]["median"]:.1f} ms). '
                   f'FemtoVG/WGPU was quicker on the narrow query ({gpu["narrow"]["median"]:.1f} vs. {soft["narrow"]["median"]:.1f} ms).')
nsh_note = ""
if "nsh" in data["apps"]:
    hz = data["apps"]["nsh"]["display_hz"]
    display_note = " The display rate can affect measured latency and visible updates." if round(hz) != 144 else ""
    nsh_note = f'<p><strong>NSH was added on December 10 at {hz:.0f} Hz.</strong> The archived runs used 144 Hz. NSH used the same synthetic inventory, input schedule and capture method.{display_note} See the <a href="../gui-live-comparison/rapport.html#nsh">idle measurements</a> for its size and memory.</p>'
if "nsh-tsx" in data["apps"]:
    hz = data["apps"]["nsh-tsx"]["display_hz"]
    nsh_note += f'<p><strong>NSH TSX used {hz:.0f} Hz.</strong> It uses the same GTK/Vulkan renderer and Bollard loader as Rust NSH, with filtering and recycled row bindings in QuickJS. See <a href="../gui-live-comparison/rapport.html#nsh-tsx">its executable and idle measurements</a>.</p>'
page = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>FerryDock · Active list benchmark</title><style>
:root{{color-scheme:dark;font:16px/1.55 system-ui,sans-serif;background:#111821;color:#e6edf5}}
body{{margin:0}} main{{max-width:1080px;margin:auto;padding:46px 20px}} h1{{font-size:clamp(2.2rem,6vw,4.1rem);line-height:1.05;margin:12px 0}} h2{{margin:2.2rem 0 .6rem}} p{{max-width:78ch}}
a,.eyebrow{{color:#85e2bf}} .eyebrow{{text-transform:uppercase;letter-spacing:.12em;font-size:.8rem}}
.table{{overflow-x:auto;border:1px solid #394b5d;border-radius:12px}} table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{text-align:left;padding:12px;border-bottom:1px solid #394b5d}} thead{{background:#223244}} tbody tr:last-child>*{{border:0}}
.muted,footer{{color:#abbccd}} .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:14px}}
figure{{margin:0;background:#192533;border:1px solid #394b5d;border-radius:12px;overflow:hidden}} figcaption{{padding:10px 14px}} img{{display:block;width:100%;height:auto}}
details,footer{{margin-top:2rem}} summary{{cursor:pointer}} a{{overflow-wrap:anywhere}}
</style></head><body><main>
<p class="eyebrow">FerryDock experiments / December 7, 2026</p><h1>1,000 containers in motion</h1>
<p>{"MyGo, GPUI, and two Slint renderers" if SLINT.keys() <= APPS.keys() else "MyGo 0.8.1, MyGo 1.0 beta, and GPUI"}{", plus NSH in Rust and TSX" if "nsh-tsx" in APPS else ", plus NSH" if "nsh" in APPS else ""} on KDE Wayland. Each app used the same 1,000 fake containers.</p>
{nsh_note}
{matched_section}
<section><h2>Filtering latency</h2><p>Milliseconds from dispatching the key to receiving the first KWin window frame showing the expected count. Each cell is <strong>median / p95</strong>, 30 observations per action per app.</p>
<div class="table"><table><thead><tr><th scope="col">App</th><th scope="col">Broad · 800 rows</th><th scope="col">Clear broad · 1,000</th><th scope="col">Narrow · 25 rows</th><th scope="col">Clear narrow · 1,000</th></tr></thead><tbody>{''.join(filter_rows)}</tbody></table></div>
<p class="muted">{filter_note}</p></section>
<details><summary>Method and window captures</summary>
<p>Three passes per app, with rotating app order and a fresh release window for each workload. The apps read the same 1,000 IDs over a private read-only socket. Wheel input was calibrated per app. CPU and frame gaps cover active input, not the glide after it. Input and capture overhead are included, and results compare the full app stacks rather than the toolkits alone.</p>
<p>Archived host: KWin 6.8.4, PipeWire 1.6.12, Intel Core Ultra 7 155H, and a 144 Hz output at scale 1. The captures below show the matched scroll finish.</p>
{"<p>Both Slint modes use the same release binary and 36 px rows. Separate diagnostics identified the software and FemtoVG/WGPU renderers. Only the WGPU process mapped Intel’s Vulkan driver. The other apps use 32 px rows, so scrolling is matched in pixels.</p>" if SLINT.keys() <= APPS.keys() else ""}<div class="grid">{''.join(gallery)}</div></details>
<p><a href="data:application/json;base64,{download}" download="ferrydock-active-list-results.json">Download measurement data</a> · <a href="../../experiments/live-docker/ACTIVE-LIST.md">Reproduction</a> · <a href="../gui-live-comparison/rapport.html">Live Docker / idle comparison</a></p>
<footer>Archive report · synthetic data only</footer></main></body></html>'''
(OUT / "rapport.html").write_text(page + "\n")
print(f"Wrote {OUT / 'rapport.html'} with matched-speed scrolling and filtering results.")
