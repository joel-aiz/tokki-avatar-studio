//! The avatar engine: an avatar assembled from its items' rigs (a data bundle written by
//! pipeline/engine_bundle.py), moved by face channels, feelings, the gaze and the limbs, drawn into a pixel buffer.
mod accessory;
pub mod actor;
mod assemble;
pub mod body;
mod bundle;
mod catalog;
pub mod chat;
mod controls;
pub mod curves;
pub mod direction;
mod draw;
mod engine;
pub mod face;
pub mod feeling;
mod geom;
pub mod hair;
#[cfg(feature = "gpu")]
pub mod gpu;
pub mod judge;
pub mod line;
pub mod mood;
mod motion;
pub mod mouth;
mod pose;
pub mod performance;
pub mod pynum;
pub mod pyrandom;
pub mod rules;
pub mod text;
mod v2;
mod worn;

pub use assemble::{assemble, Scene, SceneHair, SceneItem, SceneLayer};
pub use bundle::*;
pub use controls::Controls;
pub use draw::{Frame, Line, Shape};
pub use engine::{AvatarEngine, Side, MAX_BLEND};
pub use pose::Pose;
pub use v2::{Kit as V2Kit, V2_FORMAT};
pub use worn::{WornBody, BODY_FORMAT};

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
    #[error("unknown clip: {0}")]
    UnknownClip(String),
    #[error("acting plan: {0}")]
    Performance(String),
    #[error("acting plan format version {0} (this engine reads {})", performance::PERFORMANCE_FORMAT)]
    UnsupportedPerformance(u32),
    /// A line the actor cannot read: a tag without a name, a level that is no number, a name the rules do not know.
    #[error("acting input: {0}")]
    Input(String),
}
