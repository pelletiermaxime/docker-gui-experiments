use std::{env, fs, path::PathBuf};

fn main() {
    println!("cargo:rerun-if-changed=App.tsx");
    let source = fs::read_to_string("App.tsx").expect("read App.tsx");
    let sets = [nsh_base::registry().into()];
    let code = nsh_bundler::compile_module("App.tsx", &source, &sets)
        .unwrap_or_else(|err| panic!("{err}"));
    fs::write(
        PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("app.js"),
        code,
    )
    .unwrap();
}
