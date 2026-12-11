mod docker;

use docker::Row;
use nsh_base::button;
use nsh_core::{element::input, prelude::*};
use nsh_platform_linux::{AppOptions, AppSource, Root};
use std::rc::Rc;

const TITLE: &str = "FerryDock · Live NSH";
const WIDTHS: [f32; 4] = [220.0, 300.0, 100.0, 280.0];
const ROW_HEIGHT: f32 = 32.0;

fn main() -> impl std::process::Termination {
    nsh_platform_linux::run_app(
        AppSource::Rust(Root::of::<App>()),
        AppOptions {
            app_id: "dev.ferrydock.experiments.nsh".into(),
            title: TITLE.into(),
            size: (1000, 680),
            appearance: Appearance::Dark,
            ..Default::default()
        },
    )
}

#[component]
fn App() -> impl IntoElement {
    nsh_core::element::desktop::window()
        .id("main")
        .title(TITLE)
        .content(containers)
}

fn containers() -> impl IntoElement {
    let rows = signal(Vec::<Rc<Row>>::new());
    let query = signal(String::new());
    let busy = signal(false);
    let error = signal(String::new());
    let refresh = move || {
        if busy.get_untracked() {
            return;
        }
        busy.set(true);
        error.set(String::new());
        spawn(async move {
            let result = blocking(docker::load).await;
            batch(|| {
                match result {
                    Ok(Ok(data)) => rows.set(data.into_iter().map(Rc::new).collect()),
                    Ok(Err(err)) => error.set(format!("Cannot load containers: {err:#}")),
                    Err(err) => error.set(format!("Docker worker failed: {err}")),
                };
                busy.set(false);
            });
        });
    };
    refresh();

    let visible = computed(move || {
        let needle = query.with(|value| value.trim().to_lowercase());
        rows.with(|rows| {
            rows.iter()
                .filter(|row| row.matches(&needle))
                .cloned()
                .collect::<Vec<_>>()
        })
    });
    let header = ["Name", "Image", "State", "Status"]
        .into_iter()
        .zip(WIDTHS)
        .fold(row_view().bg(rgb(0x253039)), |row, (name, width)| {
            row.child(cell(name, width))
        });

    view()
        .flex_1()
        .p(px(24.0))
        .gap(px(10.0))
        .bg(rgb(0x171d21))
        .child(
            view()
                .h(px(34.0))
                .flex_row()
                .justify_between()
                .items_center()
                .child(text("Containers").text_size(px(26.0)).text_color(white()))
                .child(text("Rust · NSH · Bollard").text_color(rgb(0xa0b5be))),
        )
        .child(
            view()
                .h(px(36.0))
                .flex_row()
                .gap(px(12.0))
                .child(
                    input()
                        .flex_1()
                        .px(px(10.0))
                        .rounded(px(5.0))
                        .bg(rgb(0x242e35))
                        .text_color(white())
                        .text_size(px(14.0))
                        .label("Container search")
                        .placeholder("Search name, image, state…")
                        .value(query)
                        .on_change(move |value: &str| query.set(value.to_owned())),
                )
                .child(
                    button()
                        .w(px(108.0))
                        .items_center()
                        .justify_center()
                        .rounded(px(5.0))
                        .bg(rgb(0x2a414c))
                        .accessibility_label("Refresh")
                        .disabled(busy)
                        .disabled_style(|style| style.opacity(0.5))
                        .on_press(refresh)
                        .child(text("Refresh").text_color(white())),
                ),
        )
        .child(
            text(move || {
                if busy.get() {
                    "Loading…".into()
                } else {
                    format!(
                        "{} / {} containers · all states · live Bollard API",
                        visible.with(Vec::len),
                        rows.with(Vec::len)
                    )
                }
            })
            .text_size(px(14.0))
            .text_color(rgb(0xaebec2)),
        )
        .child(when(
            move || error.with(|message| !message.is_empty()),
            move || {
                text(move || error.get())
                    .text_size(px(14.0))
                    .text_color(rgb(0xffa4a4))
            },
        ))
        .child(
            view().flex_1().child(header).child(
                list(
                    move || visible.with(Vec::len),
                    move |at| {
                        let row =
                            computed(move || visible.with(|rows| rows.get(at.index()).cloned()));
                        let field = move |get: fn(&Row) -> &String| {
                            move || {
                                row.with(|row| row.as_deref().map(get).cloned().unwrap_or_default())
                            }
                        };
                        row_view()
                            .bg(move || {
                                if at.index() % 2 == 0 {
                                    rgb(0x1c2429)
                                } else {
                                    rgb(0x20292e)
                                }
                            })
                            .child(cell(field(|row| &row.name), WIDTHS[0]))
                            .child(cell(field(|row| &row.image), WIDTHS[1]))
                            .child(cell(field(|row| &row.state), WIDTHS[2]))
                            .child(cell(field(|row| &row.status), WIDTHS[3]))
                    },
                )
                .estimated_item_size(px(ROW_HEIGHT))
                .flex_1(),
            ),
        )
}

fn row_view() -> View {
    view()
        .h(px(ROW_HEIGHT))
        .flex_shrink_0()
        .flex_row()
        .items_center()
        .px(px(8.0))
}

fn cell(value: impl IntoReactive<SharedString>, width: f32) -> Text {
    text(value)
        .w(px(width))
        .flex_shrink_0()
        .pr(px(10.0))
        .truncate()
        .text_size(px(14.0))
        .text_color(rgb(0xe5ebee))
}
