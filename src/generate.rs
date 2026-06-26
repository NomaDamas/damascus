//! Best-of-N candidate generation — the test-time-scaling lever. We spend extra
//! inference (multiple samples at rising temperatures, optionally across an
//! ensemble of models) instead of relying on one strong model.

use anyhow::Result;
use futures::stream::{self, StreamExt};
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};
use tokio::process::Command;
use tokio::time::{timeout, Duration};

use crate::config::Config;
use crate::edits::{parse_blocks_fallback, EditBlock};
use crate::provider::{ChatProvider, ChatRequest, Message, ModelRef};

/// A single generated candidate for a step.
#[derive(Debug, Clone)]
pub struct Candidate {
    pub index: usize,
    pub raw: String,
    pub blocks: Vec<EditBlock>,
    pub temperature: f32,
    /// Which model in the ensemble produced this candidate.
    pub model: String,
}

/// Generate `n` candidates concurrently for the given drafter messages. Each
/// sample uses a slightly higher temperature for diversity. Samples whose output
/// contains no parseable edit blocks are dropped (they cannot be verified).
pub async fn sample_candidates(
    provider: &dyn ChatProvider,
    models: &[ModelRef],
    cfg: &Config,
    system: String,
    user: String,
    n: usize,
    default_path: Option<String>,
) -> Vec<Candidate> {
    let temps = cfg.scaling.track_temperatures(n);
    let concurrency = cfg.scaling.concurrency.max(1);
    let max_tokens = cfg.scaling.max_tokens;

    let pool: Vec<ModelRef> = if models.is_empty() {
        return Vec::new();
    } else {
        models.to_vec()
    };
    type SampleOut = Option<(String, Vec<EditBlock>, f32, String)>;
    let results: Vec<SampleOut> = stream::iter(temps.into_iter().enumerate())
        .map(|(i, temp)| {
            let dp = default_path.clone();
            // Spread samples across the ensemble round-robin.
            let model = pool[i % pool.len()].clone();
            let model_name = model.to_string();
            let req = ChatRequest {
                model,
                messages: vec![Message::system(system.clone()), Message::user(user.clone())],
                temperature: temp,
                max_tokens,
            };
            async move {
                match provider.complete(req).await {
                    Ok(raw) => {
                        let blocks = parse_blocks_fallback(&raw, dp.as_deref());
                        if blocks.is_empty() {
                            None
                        } else {
                            Some((raw, blocks, temp, model_name))
                        }
                    }
                    Err(_) => None,
                }
            }
        })
        .buffer_unordered(concurrency)
        .collect()
        .await;

    results
        .into_iter()
        .flatten()
        .enumerate()
        .map(|(index, (raw, blocks, temperature, model))| Candidate {
            index,
            raw,
            blocks,
            temperature,
            model,
        })
        .collect()
}

/// One reflexion repair attempt: a single sample conditioned on the failure log.
pub async fn repair_once(
    provider: &dyn ChatProvider,
    model: &ModelRef,
    cfg: &Config,
    system: String,
    user: String,
    temperature: f32,
    default_path: Option<String>,
) -> Result<Option<Candidate>> {
    let req = ChatRequest {
        model: model.clone(),
        messages: vec![Message::system(system), Message::user(user)],
        temperature,
        max_tokens: cfg.scaling.max_tokens,
    };
    let raw = provider.complete(req).await?;
    let blocks = parse_blocks_fallback(&raw, default_path.as_deref());
    if blocks.is_empty() {
        return Ok(None);
    }
    Ok(Some(Candidate {
        index: 0,
        raw,
        blocks,
        temperature,
        model: model.to_string(),
    }))
}
fn extract_python_program(text: &str) -> String {
    let mut lines = text.lines();
    let mut in_fence = false;
    let mut body = String::new();
    for line in lines.by_ref() {
        if !in_fence {
            if line.trim_start().starts_with("```") {
                in_fence = true;
            }
            continue;
        }
        if line.trim_start().starts_with("```") {
            return body;
        }
        body.push_str(line);
        body.push('\n');
    }
    if body.trim().is_empty() {
        text.trim().to_string()
    } else {
        body
    }
}

/// Code-exec solver: ask the model to write a Python helper that prints the full
/// corrected target file, execute it, and wrap stdout as a full-file replacement.
/// The normal prefilter/verifier still decides whether the candidate is valid.
pub async fn code_exec_candidate(
    provider: &dyn ChatProvider,
    model: &ModelRef,
    cfg: &Config,
    root: &Path,
    target_path: &str,
    system: String,
    user: String,
) -> Option<Candidate> {
    let current = std::fs::read_to_string(root.join(target_path)).ok()?;
    let req = ChatRequest {
        model: model.clone(),
        messages: vec![Message::system(system), Message::user(user)],
        temperature: 0.1,
        max_tokens: cfg.scaling.max_tokens,
    };
    let raw = provider.complete(req).await.ok()?;
    let program = extract_python_program(&raw);
    if program.trim().is_empty() {
        return None;
    }
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .ok()?
        .as_nanos();
    let dir = std::env::temp_dir().join(format!("damascus-code-exec-{nonce}"));
    std::fs::create_dir_all(&dir).ok()?;
    let script = dir.join("solver.py");
    std::fs::write(&script, program).ok()?;
    let out_res = timeout(
        Duration::from_secs(10),
        Command::new("python3")
            .arg(&script)
            .current_dir(&dir)
            .env_clear()
            .kill_on_drop(true)
            .output(),
    )
    .await;
    let _ = std::fs::remove_dir_all(&dir);
    let out = out_res.ok()?.ok()?;
    if !out.status.success() {
        return None;
    }
    let replace = String::from_utf8(out.stdout).ok()?;
    if replace.trim().is_empty() || replace == current {
        return None;
    }
    Some(Candidate {
        index: usize::MAX - 1,
        raw,
        blocks: vec![EditBlock {
            path: target_path.to_string(),
            search: current,
            replace,
        }],
        temperature: 0.1,
        model: format!("code-exec:{}", model),
    })
}

/// Mixture-of-Agents fusion: one aggregator sample that synthesizes a single
/// candidate from the peer drafts. Returns None if it yields no parseable edits.
pub async fn aggregate_candidates(
    provider: &dyn ChatProvider,
    model: &ModelRef,
    cfg: &Config,
    system: String,
    user: String,
    default_path: Option<String>,
) -> Option<Candidate> {
    let req = ChatRequest {
        model: model.clone(),
        messages: vec![Message::system(system), Message::user(user)],
        temperature: 0.2,
        max_tokens: cfg.scaling.max_tokens,
    };
    let raw = provider.complete(req).await.ok()?;
    let blocks = parse_blocks_fallback(&raw, default_path.as_deref());
    if blocks.is_empty() {
        return None;
    }
    Some(Candidate {
        index: usize::MAX,
        raw,
        blocks,
        temperature: 0.2,
        model: format!("moa:{}", model),
    })
}
