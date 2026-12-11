#[allow(dead_code)] // The sibling loader also exposes the Rust UI's filter helper.
#[path = "../../nsh-containers/src/docker.rs"]
mod docker;

use nsh_core::prelude::*;

#[derive(JsObject)]
pub struct ContainerRow {
    pub name: String,
    pub image: String,
    pub state: String,
    pub status: String,
}

#[module]
pub struct Docker;

#[module]
impl Docker {
    /// List all container states through the same read-only Bollard loader as the Rust app.
    pub async fn list() -> Result<Vec<ContainerRow>, String> {
        let data = blocking(docker::load)
            .await
            .map_err(|err| format!("Docker worker failed: {err}"))?
            .map_err(|err| format!("Cannot load containers: {err:#}"))?;
        Ok(data
            .into_iter()
            .map(|row| ContainerRow {
                name: row.name,
                image: row.image,
                state: row.state,
                status: row.status,
            })
            .collect())
    }
}
