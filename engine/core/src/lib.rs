//! The avatar engine: an avatar assembled from its items' rigs (a data bundle written by
//! pipeline/engine_bundle.py), moved by face channels, feelings, the gaze and the limbs, drawn into a pixel buffer.
mod assemble;
mod bundle;
mod catalog;

pub use assemble::{assemble, Scene, SceneItem, SceneLayer};
pub use bundle::*;

#[derive(Debug, thiserror::Error)]
pub enum EngineError {
    #[error("bundle format: {0}")]
    Format(String),
    #[error("bundle format version {0} (this engine reads {FORMAT_VERSION})")]
    UnsupportedVersion(u32),
    #[error("bundle file missing: {0}")]
    MissingFile(String),
    #[error("unknown channel: {0}")]
    UnknownChannel(String),
    #[error("unknown feeling: {0}")]
    UnknownFeeling(String),
}
