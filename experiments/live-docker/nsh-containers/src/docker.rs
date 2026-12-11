use bollard::{Docker, query_parameters::ListContainersOptionsBuilder};
use sha2::{Digest, Sha256};
use std::time::{Duration, Instant};

#[derive(PartialEq)]
pub struct Row {
    pub name: String,
    pub image: String,
    pub state: String,
    pub status: String,
    search: [String; 3],
}

impl Row {
    pub fn matches(&self, query: &str) -> bool {
        self.search.iter().any(|value| value.contains(query))
    }
}

pub fn load() -> anyhow::Result<Vec<Row>> {
    let started = Instant::now();
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?;
    let (rows, mut ids) = runtime.block_on(async {
        tokio::time::timeout(Duration::from_secs(10), async {
            let docker = Docker::connect_with_defaults()?.negotiate_version().await?;
            let summaries = docker
                .list_containers(Some(
                    ListContainersOptionsBuilder::default().all(true).build(),
                ))
                .await?;
            anyhow::ensure!(
                summaries.len() <= 20_000,
                "Docker returned more than 20000 containers"
            );
            let mut rows = Vec::with_capacity(summaries.len());
            let mut ids = Vec::with_capacity(summaries.len());
            for item in summaries {
                ids.push(item.id.unwrap_or_default());
                let name = item
                    .names
                    .unwrap_or_default()
                    .iter()
                    .map(|name| name.trim_start_matches('/'))
                    .collect::<Vec<_>>()
                    .join(", ");
                let image = item.image.unwrap_or_default();
                let state = item
                    .state
                    .map(|state| state.to_string())
                    .unwrap_or_default();
                let search = [&name, &image, &state].map(|value| value.to_lowercase());
                rows.push(Row {
                    name,
                    image,
                    state,
                    status: item.status.unwrap_or_default(),
                    search,
                });
            }
            Ok::<_, anyhow::Error>((rows, ids))
        })
        .await
        .map_err(|_| anyhow::anyhow!("Docker request exceeded 10 seconds"))?
    })?;
    ids.sort_unstable();
    eprintln!(
        "containers={} elapsed_ms={} ids_sha256={:x}",
        rows.len(),
        started.elapsed().as_millis(),
        Sha256::digest(ids.join("\n"))
    );
    Ok(rows)
}
