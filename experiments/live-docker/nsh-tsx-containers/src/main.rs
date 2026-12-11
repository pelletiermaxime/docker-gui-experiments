use nsh_core::prelude::{Registry, native_module};
use nsh_platform_linux::{AppOptions, AppSource, Appearance, Bundle};

mod bridge;

#[native_module("ferrydock/docker")]
fn docker(registry: &mut Registry) {
    registry.module::<bridge::Docker>();
}

fn main() -> impl std::process::Termination {
    env_logger::init();
    nsh_platform_linux::set_ui_sets(vec![nsh_base::registry(), registry()]);
    nsh_platform_linux::run_app(
        AppSource::Bundle(Bundle::source(
            include_str!(concat!(env!("OUT_DIR"), "/app.js")).into(),
        )),
        AppOptions {
            app_id: "dev.ferrydock.experiments.nsh.tsx".into(),
            title: "FerryDock · Live NSH TSX".into(),
            size: (1000, 680),
            appearance: Appearance::Dark,
            ..Default::default()
        },
    )
}
