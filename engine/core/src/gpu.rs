//! The GPU rasteriser (feature "gpu"): the shapes `draw::frame` poses, cut into triangles (lyon) and drawn with wgpu
//! on Metal or Vulkan, 4x multisampled, onto an app's layer (`GpuSurface`) or into a buffer (`Gpu::read`, the tests').
//! The poses, the bends and the colors are the CPU's (`draw::frame`): only the edges differ, a little.
//!
//! What it keeps from the CPU's drawing:
//! - every shape is laid over what is drawn at most once per sample (a stencil value of its own): a line's triangles
//!   overlap at its joins, and a see-through line (the clothes' outline, 15% black) would darken there;
//! - a line thinner than a pixel is drawn a pixel wide and fainter by as much (as tiny-skia draws a hairline);
//! - colors blend as they are written (no sRGB decoding), premultiplied, as tiny-skia blends them.
//! A device without Metal or Vulkan, or one failing on the way, gives an error: the app draws on the CPU then.
use crate::draw::{Frame, Line, Shape};
use lyon_tessellation::geom::point;
use lyon_tessellation::path::Path;
use lyon_tessellation::{
    BuffersBuilder, FillOptions, FillRule, FillTessellator, FillVertex, LineCap, LineJoin, StrokeOptions, StrokeTessellator,
    StrokeVertex, VertexBuffers,
};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

/// The samples a pixel has (4x is what every Metal and Vulkan device draws).
pub const SAMPLES: u32 = 4;
/// How far (px) a curve's triangles may stray from the curve.
const TOLERANCE: f32 = 0.05;
/// The draws a pass holds: a stencil value of 8 bits, 0 the cleared one.
const DRAWS_PER_PASS: usize = 255;
const STENCIL: wgpu::TextureFormat = wgpu::TextureFormat::Stencil8;
/// The format a buffer read back is in (the CPU's: RGBA, a byte a channel).
const READ_FORMAT: wgpu::TextureFormat = wgpu::TextureFormat::Rgba8Unorm;

const SHADER: &str = "
struct Out { @builtin(position) pos: vec4<f32>, @location(0) color: vec4<f32> };
@vertex fn vs(@location(0) pos: vec2<f32>, @location(1) color: vec4<f32>) -> Out {
    var o: Out;
    o.pos = vec4<f32>(pos, 0.0, 1.0);
    o.color = color;
    return o;
}
@fragment fn fs(i: Out) -> @location(0) vec4<f32> { return i.color; }
";

#[derive(Debug, thiserror::Error)]
pub enum GpuError {
    /// No Metal or Vulkan device, or one that would not open.
    #[error("no GPU: {0}")]
    Unavailable(String),
    /// The device failed or was lost after it opened: it is not used again.
    #[error("the GPU failed: {0}")]
    Failed(String),
    /// A size of 0 or above the device's largest texture.
    #[error("a size the GPU cannot draw: {0} x {1}")]
    Size(u32, u32),
    /// The layer cannot be drawn on (not a CAMetalLayer, or the device cannot present to it).
    #[error("the surface: {0}")]
    Surface(String),
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
struct Vertex {
    pos: [f32; 2],
    color: [f32; 4],
}

/// The GPU: one device, shared by every avatar drawn on it. Made once (`Gpu::new`), on any thread.
pub struct Gpu {
    instance: wgpu::Instance,
    adapter: wgpu::Adapter,
    device: wgpu::Device,
    queue: wgpu::Queue,
    shader: wgpu::ShaderModule,
    layout: wgpu::PipelineLayout,
    pipelines: Mutex<Vec<(wgpu::TextureFormat, wgpu::RenderPipeline)>>,
    /// set by the device's error and loss callbacks: a failed GPU draws nothing more
    failure: Arc<Mutex<Option<String>>>,
    failed: Arc<AtomicBool>,
}

impl Gpu {
    /// The GPU of this device: Metal (Apple) or Vulkan (others). An error when there is none or it will not open.
    pub fn new() -> Result<Gpu, GpuError> {
        let mut desc = wgpu::InstanceDescriptor::new_without_display_handle();
        desc.backends = wgpu::Backends::METAL | wgpu::Backends::VULKAN;
        let instance = wgpu::Instance::new(desc);
        let options = wgpu::RequestAdapterOptions { power_preference: wgpu::PowerPreference::LowPower, ..Default::default() };
        let adapter = pollster::block_on(instance.request_adapter(&options)).map_err(|e| GpuError::Unavailable(e.to_string()))?;
        let limits = wgpu::Limits::downlevel_defaults().using_resolution(adapter.limits());
        let device_desc = wgpu::DeviceDescriptor { label: Some("avatar"), required_limits: limits, ..Default::default() };
        let (device, queue) = pollster::block_on(adapter.request_device(&device_desc)).map_err(|e| GpuError::Unavailable(e.to_string()))?;
        let format_ok = |f: wgpu::TextureFormat| {
            let caps = adapter.get_texture_format_features(f);
            caps.allowed_usages.contains(wgpu::TextureUsages::RENDER_ATTACHMENT) && caps.flags.sample_count_supported(SAMPLES)
        };
        if !format_ok(READ_FORMAT) || !format_ok(STENCIL) {
            return Err(GpuError::Unavailable(format!("{SAMPLES}x multisampling is not offered")));
        }
        let failure: Arc<Mutex<Option<String>>> = Arc::new(Mutex::new(None));
        let failed = Arc::new(AtomicBool::new(false));
        let (f1, b1) = (failure.clone(), failed.clone());
        device.on_uncaptured_error(Arc::new(move |e: wgpu::Error| {
            b1.store(true, Ordering::SeqCst);
            f1.lock().unwrap_or_else(|p| p.into_inner()).get_or_insert_with(|| e.to_string());
        }));
        let (f2, b2) = (failure.clone(), failed.clone());
        device.set_device_lost_callback(move |reason, message| {
            b2.store(true, Ordering::SeqCst);
            f2.lock().unwrap_or_else(|p| p.into_inner()).get_or_insert_with(|| format!("device lost ({reason:?}): {message}"));
        });
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor { label: Some("avatar"), source: wgpu::ShaderSource::Wgsl(SHADER.into()) });
        let layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor { label: Some("avatar"), bind_group_layouts: &[], immediate_size: 0 });
        let gpu = Gpu { instance, adapter, device, queue, shader, layout, pipelines: Mutex::new(Vec::new()), failure, failed };
        // the layers' format made ready now (its shaders compiled): else the first frame waits for it (about 0.2 s)
        gpu.pipeline(wgpu::TextureFormat::Bgra8Unorm);
        gpu.check()?;
        Ok(gpu)
    }

    /// The device's name and backend (for an app's log).
    pub fn info(&self) -> String {
        let i = self.adapter.get_info();
        format!("{} ({:?})", i.name, i.backend)
    }

    /// Why the GPU stopped, once it has.
    pub fn failure(&self) -> Option<String> {
        if !self.failed.load(Ordering::SeqCst) {
            return None;
        }
        Some(self.failure.lock().unwrap_or_else(|p| p.into_inner()).clone().unwrap_or_default())
    }

    /// Marks the GPU failed (a panic on the way through it, caught by the caller): it draws nothing more.
    pub fn fail(&self, why: &str) {
        self.failed.store(true, Ordering::SeqCst);
        self.failure.lock().unwrap_or_else(|p| p.into_inner()).get_or_insert_with(|| why.to_string());
    }

    fn check(&self) -> Result<(), GpuError> {
        match self.failure() {
            Some(why) => Err(GpuError::Failed(why)),
            None => Ok(()),
        }
    }

    fn check_size(&self, width: u32, height: u32) -> Result<(), GpuError> {
        let max = self.device.limits().max_texture_dimension_2d;
        if width == 0 || height == 0 || width > max || height > max {
            return Err(GpuError::Size(width, height));
        }
        Ok(())
    }

    fn pipeline(&self, format: wgpu::TextureFormat) -> wgpu::RenderPipeline {
        let mut all = self.pipelines.lock().unwrap_or_else(|p| p.into_inner());
        if let Some((_, p)) = all.iter().find(|(f, _)| *f == format) {
            return p.clone();
        }
        // each shape lays its own stencil value: a sample takes a shape's color once, however many of its triangles
        // cover it
        let face = wgpu::StencilFaceState {
            compare: wgpu::CompareFunction::NotEqual,
            fail_op: wgpu::StencilOperation::Keep,
            depth_fail_op: wgpu::StencilOperation::Keep,
            pass_op: wgpu::StencilOperation::Replace,
        };
        let stencil = wgpu::StencilState { front: face, back: face, read_mask: 0xff, write_mask: 0xff };
        let attributes = wgpu::vertex_attr_array![0 => Float32x2, 1 => Float32x4];
        let p = self.device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("avatar"),
            layout: Some(&self.layout),
            vertex: wgpu::VertexState {
                module: &self.shader,
                entry_point: Some("vs"),
                compilation_options: Default::default(),
                buffers: &[Some(wgpu::VertexBufferLayout {
                    array_stride: std::mem::size_of::<Vertex>() as u64,
                    step_mode: wgpu::VertexStepMode::Vertex,
                    attributes: &attributes,
                })],
            },
            primitive: wgpu::PrimitiveState { cull_mode: None, ..Default::default() },
            depth_stencil: Some(wgpu::DepthStencilState::stencil(STENCIL, stencil)),
            multisample: wgpu::MultisampleState { count: SAMPLES, mask: !0, alpha_to_coverage_enabled: false },
            fragment: Some(wgpu::FragmentState {
                module: &self.shader,
                entry_point: Some("fs"),
                compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format,
                    blend: Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            multiview_mask: None,
            cache: None,
        });
        all.push((format, p.clone()));
        p
    }

    /// The frame drawn into a width x height RGBA buffer, as `AvatarEngine::render` gives it (premultiplied when
    /// transparent). Slow (it waits for the GPU and copies the picture back): for tests and a check, not for every frame.
    pub fn read(&self, frame: &Frame, width: u32, height: u32) -> Result<Vec<u8>, GpuError> {
        self.check()?;
        self.check_size(width, height)?;
        let target = self.device.create_texture(&wgpu::TextureDescriptor {
            label: Some("avatar read"),
            size: wgpu::Extent3d { width, height, depth_or_array_layers: 1 },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: READ_FORMAT,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        });
        let mut drawer = Drawer::default();
        let view = target.create_view(&Default::default());
        let mut encoder = self.device.create_command_encoder(&Default::default());
        drawer.encode(self, &mut encoder, frame, &view, READ_FORMAT, width, height);
        let row = (width * 4).div_ceil(wgpu::COPY_BYTES_PER_ROW_ALIGNMENT) * wgpu::COPY_BYTES_PER_ROW_ALIGNMENT;
        let out = self.device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("avatar read"),
            size: row as u64 * height as u64,
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
            mapped_at_creation: false,
        });
        encoder.copy_texture_to_buffer(
            wgpu::TexelCopyTextureInfo { texture: &target, mip_level: 0, origin: wgpu::Origin3d::ZERO, aspect: wgpu::TextureAspect::All },
            wgpu::TexelCopyBufferInfo { buffer: &out, layout: wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(row), rows_per_image: Some(height) } },
            wgpu::Extent3d { width, height, depth_or_array_layers: 1 },
        );
        self.queue.submit([encoder.finish()]);
        let (tx, rx) = std::sync::mpsc::channel();
        out.map_async(wgpu::MapMode::Read, .., move |r| {
            let _ = tx.send(r);
        });
        self.device.poll(wgpu::PollType::wait_indefinitely()).map_err(|e| GpuError::Failed(e.to_string()))?;
        rx.recv().map_err(|e| GpuError::Failed(e.to_string()))?.map_err(|e| GpuError::Failed(e.to_string()))?;
        let mut rgba = Vec::with_capacity((width * height * 4) as usize);
        {
            let data = out.get_mapped_range(..).map_err(|e| GpuError::Failed(e.to_string()))?;
            for y in 0..height as usize {
                let start = y * row as usize;
                rgba.extend_from_slice(&data[start..start + width as usize * 4]);
            }
        }
        out.unmap();
        self.check()?;
        Ok(rgba)
    }
}

/// An app's layer the GPU draws on: a CAMetalLayer (iOS, macOS). Drawn frame by frame with `draw`.
pub struct GpuSurface {
    gpu: Arc<Gpu>,
    surface: wgpu::Surface<'static>,
    state: Mutex<SurfaceState>,
}

struct SurfaceState {
    config: wgpu::SurfaceConfiguration,
    /// the layer's alpha modes (asked once)
    alpha_modes: Vec<wgpu::CompositeAlphaMode>,
    drawer: Drawer,
}

/// What a frame came to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Drawn {
    /// on the screen
    Shown,
    /// not this time (the layer is hidden, or was busy): the next frame tries again
    Skipped,
}

impl GpuSurface {
    /// A surface on the CAMetalLayer at `layer`, its drawable `width` x `height` pixels. The layer is kept (retained)
    /// while the surface lives. It is opaque until a frame without a background (an engine set transparent) comes.
    ///
    /// # Safety
    /// `layer` must be a CAMetalLayer, alive for the call.
    #[cfg(any(target_os = "ios", target_os = "macos"))]
    pub unsafe fn from_layer(gpu: Arc<Gpu>, layer: *mut std::ffi::c_void, width: u32, height: u32) -> Result<GpuSurface, GpuError> {
        gpu.check()?;
        gpu.check_size(width, height)?;
        if layer.is_null() {
            return Err(GpuError::Surface("no layer".into()));
        }
        let surface = unsafe { gpu.instance.create_surface_unsafe(wgpu::SurfaceTargetUnsafe::CoreAnimationLayer(layer)) }
            .map_err(|e| GpuError::Surface(e.to_string()))?;
        GpuSurface::with(gpu, surface, width, height)
    }

    fn with(gpu: Arc<Gpu>, surface: wgpu::Surface<'static>, width: u32, height: u32) -> Result<GpuSurface, GpuError> {
        if !gpu.adapter.is_surface_supported(&surface) {
            return Err(GpuError::Surface("the GPU cannot show on this layer".into()));
        }
        let caps = surface.get_capabilities(&gpu.adapter);
        // the colors as they are written (no sRGB encoding on the way): what the CPU's picture holds
        let format = [wgpu::TextureFormat::Bgra8Unorm, wgpu::TextureFormat::Rgba8Unorm]
            .into_iter()
            .find(|f| caps.formats.contains(f))
            .ok_or_else(|| GpuError::Surface(format!("no 8-bit format among {:?}", caps.formats)))?;
        let alpha_mode = alpha_mode(&caps.alpha_modes, false)?;
        let present_mode = if caps.present_modes.contains(&wgpu::PresentMode::Fifo) { wgpu::PresentMode::Fifo } else {
            *caps.present_modes.first().ok_or_else(|| GpuError::Surface("no present mode".into()))?
        };
        let config = wgpu::SurfaceConfiguration {
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            format,
            color_space: wgpu::SurfaceColorSpace::Srgb,
            width,
            height,
            present_mode,
            desired_maximum_frame_latency: 2,
            alpha_mode,
            view_formats: vec![],
        };
        surface.configure(&gpu.device, &config);
        gpu.check()?;
        Ok(GpuSurface { gpu, surface, state: Mutex::new(SurfaceState { config, alpha_modes: caps.alpha_modes, drawer: Drawer::default() }) })
    }

    /// The layer's drawable is now `width` x `height` pixels.
    pub fn resize(&self, width: u32, height: u32) -> Result<(), GpuError> {
        self.gpu.check()?;
        self.gpu.check_size(width, height)?;
        let mut s = self.state.lock().unwrap_or_else(|p| p.into_inner());
        if (s.config.width, s.config.height) != (width, height) {
            s.config.width = width;
            s.config.height = height;
            self.surface.configure(&self.gpu.device, &s.config);
        }
        self.gpu.check()
    }

    /// The drawable's size in pixels: what a frame for this surface is posed for.
    pub fn size(&self) -> (u32, u32) {
        let s = self.state.lock().unwrap_or_else(|p| p.into_inner());
        (s.config.width, s.config.height)
    }

    /// The layer opaque, or see-through for a frame without a background (an engine set transparent).
    fn follow(&self, s: &mut SurfaceState, transparent: bool) -> Result<(), GpuError> {
        let mode = alpha_mode(&s.alpha_modes, transparent)?;
        if s.config.alpha_mode != mode {
            s.config.alpha_mode = mode;
            self.surface.configure(&self.gpu.device, &s.config);
        }
        Ok(())
    }

    /// The frame drawn on the layer and shown. A frame the layer cannot take now (hidden, busy) is skipped; an
    /// error means the GPU or the layer failed for good, and the app draws on the CPU from then on.
    pub fn draw(&self, frame: &Frame) -> Result<Drawn, GpuError> {
        self.gpu.check()?;
        let mut s = self.state.lock().unwrap_or_else(|p| p.into_inner());
        self.follow(&mut s, frame.background.is_none())?;
        let (texture, suboptimal) = match self.surface.get_current_texture() {
            wgpu::CurrentSurfaceTexture::Success(t) => (t, false),
            // drawn this time; the layer is set up again after it
            wgpu::CurrentSurfaceTexture::Suboptimal(t) => (t, true),
            wgpu::CurrentSurfaceTexture::Timeout | wgpu::CurrentSurfaceTexture::Occluded => return Ok(Drawn::Skipped),
            wgpu::CurrentSurfaceTexture::Outdated => {
                self.surface.configure(&self.gpu.device, &s.config);
                return Ok(Drawn::Skipped);
            }
            wgpu::CurrentSurfaceTexture::Lost => return Err(GpuError::Surface("the layer was lost".into())),
            wgpu::CurrentSurfaceTexture::Validation => {
                return Err(GpuError::Failed(self.gpu.failure().unwrap_or_else(|| "the layer's texture was refused".into())));
            }
        };
        let view = texture.texture.create_view(&Default::default());
        let mut encoder = self.gpu.device.create_command_encoder(&Default::default());
        let (format, width, height) = (s.config.format, s.config.width, s.config.height);
        s.drawer.encode(&self.gpu, &mut encoder, frame, &view, format, width, height);
        self.gpu.queue.submit([encoder.finish()]);
        self.gpu.queue.present(texture);
        if suboptimal {
            self.surface.configure(&self.gpu.device, &s.config);
        }
        self.gpu.check()?;
        Ok(Drawn::Shown)
    }
}

fn alpha_mode(modes: &[wgpu::CompositeAlphaMode], transparent: bool) -> Result<wgpu::CompositeAlphaMode, GpuError> {
    let wanted: &[wgpu::CompositeAlphaMode] = if transparent {
        // Core Animation composites a layer's pixels as premultiplied, whatever wgpu calls the mode
        &[wgpu::CompositeAlphaMode::PreMultiplied, wgpu::CompositeAlphaMode::PostMultiplied, wgpu::CompositeAlphaMode::Inherit]
    } else {
        &[wgpu::CompositeAlphaMode::Opaque, wgpu::CompositeAlphaMode::Inherit]
    };
    wanted.iter().copied().find(|m| modes.contains(m))
        .ok_or_else(|| GpuError::Surface(format!("no {} alpha mode among {modes:?}", if transparent { "see-through" } else { "opaque" })))
}

/// One draw: a shape's fill or its line, the triangles `indices` of the frame's buffers.
struct Draw {
    indices: std::ops::Range<u32>,
}

/// What a surface keeps from frame to frame: the triangles' buffers (grown, not made anew) and the multisampled
/// color and stencil it draws into before the picture is resolved onto the target.
struct Drawer {
    geometry: VertexBuffers<Vertex, u32>,
    vertices: Option<wgpu::Buffer>,
    indices: Option<wgpu::Buffer>,
    targets: Option<(wgpu::TextureFormat, u32, u32, wgpu::TextureView, wgpu::TextureView)>,
}

impl Default for Drawer {
    fn default() -> Drawer { Drawer { geometry: VertexBuffers::new(), vertices: None, indices: None, targets: None } }
}

impl Drawer {
    fn encode(&mut self, gpu: &Gpu, encoder: &mut wgpu::CommandEncoder, frame: &Frame, target: &wgpu::TextureView,
              format: wgpu::TextureFormat, width: u32, height: u32) {
        let draws = self.tessellate(frame, width as f32, height as f32);
        let vertices = upload(gpu, &mut self.vertices, as_bytes(&self.geometry.vertices), wgpu::BufferUsages::VERTEX);
        let indices = upload(gpu, &mut self.indices, as_bytes(&self.geometry.indices), wgpu::BufferUsages::INDEX);
        if self.targets.as_ref().map_or(true, |t| (t.0, t.1, t.2) != (format, width, height)) {
            let make = |f: wgpu::TextureFormat, label: &str| {
                gpu.device.create_texture(&wgpu::TextureDescriptor {
                    label: Some(label),
                    size: wgpu::Extent3d { width, height, depth_or_array_layers: 1 },
                    mip_level_count: 1,
                    sample_count: SAMPLES,
                    dimension: wgpu::TextureDimension::D2,
                    format: f,
                    usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
                    view_formats: &[],
                }).create_view(&Default::default())
            };
            self.targets = Some((format, width, height, make(format, "avatar color"), make(STENCIL, "avatar stencil")));
        }
        let (_, _, _, color, stencil) = self.targets.as_ref().unwrap();
        let pipeline = gpu.pipeline(format);
        let clear = match frame.background {
            Some(bg) => wgpu::Color { r: unit(bg[0]) as f64, g: unit(bg[1]) as f64, b: unit(bg[2]) as f64, a: 1.0 },
            None => wgpu::Color::TRANSPARENT,
        };
        let chunks: Vec<&[Draw]> = if draws.is_empty() { vec![&[]] } else { draws.chunks(DRAWS_PER_PASS).collect() };
        let last = chunks.len() - 1;
        for (i, chunk) in chunks.into_iter().enumerate() {
            let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("avatar"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: color,
                    depth_slice: None,
                    resolve_target: (i == last).then_some(target),
                    ops: wgpu::Operations {
                        load: if i == 0 { wgpu::LoadOp::Clear(clear) } else { wgpu::LoadOp::Load },
                        store: if i == last { wgpu::StoreOp::Discard } else { wgpu::StoreOp::Store },
                    },
                })],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: stencil,
                    depth_ops: None,
                    stencil_ops: Some(wgpu::Operations { load: wgpu::LoadOp::Clear(0), store: wgpu::StoreOp::Discard }),
                }),
                timestamp_writes: None,
                occlusion_query_set: None,
                multiview_mask: None,
            });
            if chunk.is_empty() {
                continue;
            }
            pass.set_pipeline(&pipeline);
            pass.set_vertex_buffer(0, vertices.slice(..));
            pass.set_index_buffer(indices.slice(..), wgpu::IndexFormat::Uint32);
            for (k, d) in chunk.iter().enumerate() {
                pass.set_stencil_reference(k as u32 + 1);
                pass.draw_indexed(d.indices.clone(), 0, 0..1);
            }
        }
    }

    /// The frame's shapes cut into triangles in clip space, a draw for each fill and each line, back to front.
    fn tessellate(&mut self, frame: &Frame, width: f32, height: f32) -> Vec<Draw> {
        self.geometry.vertices.clear();
        self.geometry.indices.clear();
        let mut draws = Vec::new();
        let mut fills = FillTessellator::new();
        let mut strokes = StrokeTessellator::new();
        for shape in &frame.shapes {
            let Some(path) = lyon_path(shape) else { continue };
            let t = shape.transform;
            // how much the shape's transform scales: its triangles are cut in the shape's own space, as finely as a
            // TOLERANCE in pixels asks
            let stretch = (t[0] * t[0] + t[1] * t[1]).sqrt().max((t[2] * t[2] + t[3] * t[3]).sqrt());
            let area = (t[0] * t[3] - t[1] * t[2]).abs().sqrt();
            if !(stretch > 0.0) || !stretch.is_finite() {
                continue;
            }
            let tolerance = TOLERANCE / stretch;
            let to_clip = move |x: f32, y: f32| {
                let px = t[0] * x + t[2] * y + t[4];
                let py = t[1] * x + t[3] * y + t[5];
                [px / width * 2.0 - 1.0, 1.0 - py / height * 2.0]
            };
            if let Some((rgb, alpha, evenodd)) = shape.fill {
                let color = premultiplied(rgb, alpha);
                if color[3] > 0.0 {
                    let start = self.geometry.indices.len() as u32;
                    let rule = if evenodd { FillRule::EvenOdd } else { FillRule::NonZero };
                    let options = FillOptions::tolerance(tolerance).with_fill_rule(rule);
                    let mut out = BuffersBuilder::new(&mut self.geometry, |v: FillVertex| Vertex { pos: to_clip(v.position().x, v.position().y), color });
                    if fills.tessellate_path(&path, &options, &mut out).is_ok() {
                        draws.push(Draw { indices: start..self.geometry.indices.len() as u32 });
                    } else {
                        self.geometry.indices.truncate(start as usize);
                    }
                }
            }
            if let Some((rgb, alpha, line)) = &shape.stroke {
                // a line under a pixel wide (on the screen) is a pixel wide and fainter by as much, as tiny-skia
                // draws it (a hairline, its coverage scaled)
                let on_screen = line.width * area;
                let (width_here, alpha) = if on_screen > 0.0 && on_screen < 1.0 { (1.0 / area, alpha * on_screen) } else { (line.width, *alpha) };
                let color = premultiplied(*rgb, alpha);
                if color[3] > 0.0 && width_here > 0.0 && width_here.is_finite() {
                    let start = self.geometry.indices.len() as u32;
                    let options = stroke_options(line, width_here, tolerance);
                    let mut out = BuffersBuilder::new(&mut self.geometry, |v: StrokeVertex| Vertex { pos: to_clip(v.position().x, v.position().y), color });
                    if strokes.tessellate_path(&path, &options, &mut out).is_ok() {
                        draws.push(Draw { indices: start..self.geometry.indices.len() as u32 });
                    } else {
                        self.geometry.indices.truncate(start as usize);
                    }
                }
            }
        }
        draws
    }
}

fn stroke_options(line: &Line, width: f32, tolerance: f32) -> StrokeOptions {
    let cap = match line.cap.as_str() { "round" => LineCap::Round, "square" => LineCap::Square, _ => LineCap::Butt };
    let join = match line.join.as_str() { "round" => LineJoin::Round, "bevel" => LineJoin::Bevel, _ => LineJoin::Miter };
    StrokeOptions::tolerance(tolerance).with_line_width(width).with_line_cap(cap).with_line_join(join).with_miter_limit(10.0)
}

/// A shape's subpaths as a lyon path (the points in the shape's own space). None when nothing is left to draw.
fn lyon_path(shape: &Shape) -> Option<Path> {
    let mut b = Path::builder();
    let mut any = false;
    for (sp, closed) in &shape.subs {
        // (a lone point draws nothing on the CPU either)
        if sp.len() < 2 && !(*closed && !sp.is_empty()) {
            continue;
        }
        if !sp.iter().flatten().all(|v| v.is_finite()) {
            continue;
        }
        b.begin(point(sp[0][0], sp[0][1]));
        for q in 1..sp.len() {
            b.cubic_bezier_to(point(sp[q - 1][4], sp[q - 1][5]), point(sp[q][2], sp[q][3]), point(sp[q][0], sp[q][1]));
        }
        if *closed {
            let last = sp[sp.len() - 1];
            b.cubic_bezier_to(point(last[4], last[5]), point(sp[0][2], sp[0][3]), point(sp[0][0], sp[0][1]));
        }
        b.end(*closed);
        any = true;
    }
    any.then(|| b.build())
}

fn unit(v: f32) -> f32 { if v.is_finite() { v.clamp(0.0, 1.0) } else { 0.0 } }

fn premultiplied(rgb: [f32; 3], alpha: f32) -> [f32; 4] {
    let a = unit(alpha);
    [unit(rgb[0]) * a, unit(rgb[1]) * a, unit(rgb[2]) * a, a]
}

/// The bytes written into the GPU buffer `slot` (grown to fit, never shrunk), returned to draw from.
fn upload(gpu: &Gpu, slot: &mut Option<wgpu::Buffer>, bytes: &[u8], usage: wgpu::BufferUsages) -> wgpu::Buffer {
    let size = (bytes.len() as u64).max(16).next_multiple_of(wgpu::COPY_BUFFER_ALIGNMENT);
    if slot.as_ref().map_or(true, |b| b.size() < size) {
        *slot = Some(gpu.device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("avatar triangles"),
            size: size.next_power_of_two(),
            usage: usage | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        }));
    }
    let buffer = slot.as_ref().unwrap().clone();
    if !bytes.is_empty() {
        let padded = bytes.len().next_multiple_of(wgpu::COPY_BUFFER_ALIGNMENT as usize);
        if padded == bytes.len() {
            gpu.queue.write_buffer(&buffer, 0, bytes);
        } else {
            let mut v = bytes.to_vec();
            v.resize(padded, 0);
            gpu.queue.write_buffer(&buffer, 0, &v);
        }
    }
    buffer
}

fn as_bytes<T: Copy>(v: &[T]) -> &[u8] {
    // (Vertex is repr(C) of f32s, the indices u32s: no padding, any bit pattern a byte)
    unsafe { std::slice::from_raw_parts(v.as_ptr() as *const u8, std::mem::size_of_val(v)) }
}
