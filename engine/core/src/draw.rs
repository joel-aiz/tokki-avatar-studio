use crate::assemble::Scene;
use crate::catalog::hex_rgb;
use crate::controls::Controls;
use crate::worn::{compose, Worn};
use crate::geom::{apply, inv, mul, rotate, scale, translate, Mat, IDENTITY};
use std::borrow::Cow;
use std::collections::HashMap;
use tiny_skia::{Color, FillRule, LineCap, LineJoin, Paint, PathBuilder, PixmapMut, Stroke, Transform};

fn worlds(scene: &Scene, c: &Controls) -> Vec<HashMap<String, Mat>> {
    scene.items.iter().enumerate().map(|(i, it)| {
        let mut w: HashMap<String, Mat> = HashMap::new();
        let own = c.item_bones.get(&i);
        for n in &it.order {
            let b = &it.bones[n];
            let [px, py] = b.pivot;
            let mut m = c.bones.get(n).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
            if let Some(v) = own.and_then(|o| o.get(n)) {  // (this item's own moves on top: translations and turns add, sizes multiply)
                m = [m[0] + v[0], m[1] + v[1], m[2] + v[2], m[3] * v[3], m[4] * v[4]];
            }
            let local = mul(&mul(&mul(&translate(px + m[0], py + m[1]), &rotate(m[2])), &scale(m[3], m[4])), &translate(-px, -py));
            let world = match b.parent.as_ref().and_then(|p| w.get(p)) { Some(pw) => mul(pw, &local), None => local };
            w.insert(n.clone(), world);
        }
        w
    }).collect()
}

fn cap(s: &str) -> LineCap { match s { "round" => LineCap::Round, "square" => LineCap::Square, _ => LineCap::Butt } }
fn join(s: &str) -> LineJoin { match s { "round" => LineJoin::Round, "bevel" => LineJoin::Bevel, _ => LineJoin::Miter } }

fn unit(v: f32) -> f32 { if v.is_finite() { v.clamp(0.0, 1.0) } else { 0.0 } }

fn color(rgb: [f32; 3], alpha: f32) -> Color {
    Color::from_rgba(unit(rgb[0]), unit(rgb[1]), unit(rgb[2]), unit(alpha)).unwrap()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_non_finite_channel_is_drawn_as_zero_without_a_panic() {
        let c = color([f32::NAN, f32::INFINITY, -f32::INFINITY], f32::NAN);
        assert_eq!((c.red(), c.green(), c.blue(), c.alpha()), (0.0, 0.0, 0.0, 0.0));
    }
}

/// How a shape's outline is drawn: the width and the cap, join and miter limit of its line.
#[derive(Clone, Debug)]
pub struct Line {
    pub width: f32,
    pub cap: String,
    pub join: String,
}

/// One path of a layer, posed and ready to rasterise: its subpaths' points ([x, y, in-handle, out-handle] as the
/// scene keeps them) in the layer's space, the transform onto the canvas of pixels, and its paint. A rasteriser (the
/// CPU one here, the GPU one in `gpu`) draws the shapes in order, back to front.
#[derive(Clone)]
pub struct Shape<'a> {
    pub subs: Vec<(Cow<'a, [[f32; 6]]>, bool)>,
    pub transform: Mat,
    /// the fill's color and alpha (not yet clamped) and whether its rule is even-odd
    pub fill: Option<([f32; 3], f32, bool)>,
    /// the line's color and alpha (not yet clamped) and how it is drawn
    pub stroke: Option<([f32; 3], f32, Line)>,
}

/// A frame to draw: the background (None: transparent) and the shapes back to front.
pub struct Frame<'a> {
    pub background: Option<[f32; 3]>,
    pub shapes: Vec<Shape<'a>>,
}

impl Frame<'_> {
    /// The frame with its own copy of every point: it no longer borrows the scene, so a rasteriser on another thread can
    /// draw it while the engine goes on (its lock released).
    pub fn into_owned(self) -> Frame<'static> {
        let shapes = self.shapes.into_iter().map(|s| Shape {
            subs: s.subs.into_iter().map(|(pts, closed)| (Cow::Owned(pts.into_owned()), closed)).collect(),
            transform: s.transform,
            fill: s.fill,
            stroke: s.stroke,
        }).collect();
        Frame { background: self.background, shapes }
    }
}

/// The scene in the pose of the controls, for a canvas of `width` x `height` pixels: the layers back to front, each
/// bent by its bones (skinned) or its shapes (morphs), tinted and faded as the controls say. With a body `worn`, that body
/// and of the scene only what it has not (the face, the hair, the hats).
pub(crate) fn frame<'a>(scene: &'a Scene, c: &Controls, width: f32, height: f32, transparent: bool, worn: Option<&Worn<'a>>) -> Frame<'a> {
    let background = if transparent { None } else { Some(scene.background.unwrap_or([1.0, 1.0, 1.0])) };
    let [cw, ch] = scene.canvas;
    let k = (width / cw).min(height / ch);
    let view = mul(&translate((width - cw * k) / 2.0, (height - ch * k) / 2.0), &scale(k, k));
    let w = worlds(scene, c);
    let root = w.first().and_then(|b| b.get("root")).unwrap_or(&IDENTITY);
    let mut shapes = Vec::new();
    let mut live = Vec::new();
    for (from_back, l) in scene.layers.iter().rev().enumerate() {
        let place = match worn { Some(w) => match w.live.places[scene.layers.len() - 1 - from_back] { None => continue, p => p }, None => None };
        let s = &l.spec;
        let op = if s.fixed { s.opacity } else {
            s.alias.as_ref().and_then(|a| c.opacity.get(a)).or_else(|| c.opacity.get(&s.name)).copied().unwrap_or(s.opacity)
        };
        // (the parts on a bone of a secondary motion that fades: its opacity in place of the layer's, as the pipeline's
        // boneOpacity: fragments.compose_layers)
        let op = c.bone_opacity.get(&s.bone).copied().unwrap_or(op);
        // (a face item fading while a fixed motion's face is on: its opacity in place of both, as the pipeline's)
        let op = c.item_opacity.get(&l.item_index).copied().unwrap_or(op);
        // (what a worn body carries: shown as its arms let it, moved with its bones and not the scene's)
        let carried = worn.and_then(|b| b.carried(scene.layers.len() - 1 - from_back, &w[l.item_index], root));
        let op = carried.and_then(|c| c.0).unwrap_or(op);
        if !(op > 0.5) {
            continue;
        }
        let view = carried.map_or(view, |c| mul(&view, &c.1));
        let bone = w[l.item_index].get(&s.bone).copied().unwrap_or(IDENTITY);
        let mut pts: Option<Vec<Vec<Vec<[f32; 6]>>>> = None;
        let m = if s.skinned {
            let base_inv = inv(&bone);
            let rel: HashMap<&String, Mat> = s.skin_bones.iter().map(|b| (b, mul(&base_inv, w[l.item_index].get(b).unwrap_or(&IDENTITY)))).collect();
            pts = Some(s.paths.iter().map(|p| p.subs.iter().enumerate().map(|(si, sub)| {
                let wt = p.weights.as_ref().and_then(|ws| ws.get(si));
                sub.pts.iter().enumerate().map(|(qi, q)| {
                    let mut out = [0.0f32; 6];
                    for (b, ws) in wt.into_iter().flatten() {
                        let mm = rel.get(b).copied().unwrap_or(IDENTITY);
                        for (slot, (x, y)) in [(0usize, (q[0], q[1])), (1, (q[2], q[3])), (2, (q[4], q[5]))] {
                            let wv = ws.get(qi * 3 + slot).copied().unwrap_or(0.0);
                            if wv != 0.0 {
                                let [a, bb] = apply(&mm, x, y);
                                out[slot * 2] += wv * a;
                                out[slot * 2 + 1] += wv * bb;
                            }
                        }
                    }
                    out
                }).collect()
            }).collect()).collect());
            bone
        } else {
            let weights = c.morphs.get(&s.name).or_else(|| s.follow.as_ref().and_then(|f| c.morphs.get(f)));
            if let (Some(delta), Some(weights)) = (&l.morph_delta, weights) {
                // (the shapes in their names' order: a hash map gives them in another order every time it is made, and a
                // point's sum would end on another last bit, a pixel at an edge on another level)
                let mut weights: Vec<(&String, &f32)> = weights.iter().collect();
                weights.sort_by(|a, b| a.0.cmp(b.0));
                pts = Some(s.paths.iter().enumerate().map(|(pi, p)| p.subs.iter().enumerate().map(|(si, sub)| {
                    sub.pts.iter().enumerate().map(|(qi, q)| {
                        let mut out = *q;
                        for &(t, wv) in &weights {
                            if let Some(Some(d)) = delta.get(t).and_then(|dt| dt.get(pi)).and_then(|ds| ds.get(si)).map(|o| o.as_ref().and_then(|v| v.get(qi))) {
                                for j in 0..6 {
                                    out[j] += wv * d[j];
                                }
                            }
                        }
                        out
                    }).collect()
                }).collect()).collect());
            }
            mul(&bone, &translate(s.x, s.y))
        };
        let transform = mul(&view, &m);
        let mut pts = pts.map(|all| all.into_iter().map(|subs| subs.into_iter()));
        for p in s.paths.iter() {
            let mut posed = pts.as_mut().and_then(|all| all.next());
            let subs = p.subs.iter().map(|sub| {
                let sp: Cow<[[f32; 6]]> = match posed.as_mut().and_then(|ps| ps.next()) { Some(v) => Cow::Owned(v), None => Cow::Borrowed(&sub.pts) };
                (sp, sub.closed)
            }).collect();
            let alpha = op / 100.0 * p.opacity;
            let fill = p.fill.map(|mut rgb| {
                if let Some((hex, amt)) = p.role.as_ref().and_then(|r| c.tints.get(r)) {
                    if *amt != 0.0 {
                        if let Some(src) = scene.roles.get(p.role.as_ref().unwrap()) {
                            let to = hex_rgb(hex);
                            rgb = std::array::from_fn(|i| (rgb[i] + amt * (to[i] - src[i])).clamp(0.0, 1.0));
                        }
                    }
                }
                (rgb, alpha * p.fill_opacity, p.evenodd)
            });
            let stroke = p.stroke.map(|rgb| (rgb, alpha * p.stroke_opacity, Line { width: p.stroke_width, cap: p.line_cap.clone(), join: p.line_join.clone() }));
            let shape = Shape { subs, transform, fill, stroke };
            match place { Some(p) => live.push((from_back, p, shape)), None => shapes.push(shape) }
        }
    }
    if let Some(worn) = worn {
        shapes = compose(worn, live, &mul(&view, root));
    }
    Frame { background, shapes }
}

/// The scene in the pose of the controls, onto the pixmap: its background (or nothing, when `transparent`), then the
/// layers back to front. A transparent frame is premultiplied RGBA.
pub(crate) fn render(scene: &Scene, c: &Controls, pixmap: &mut PixmapMut, transparent: bool, worn: Option<&Worn>) {
    let f = frame(scene, c, pixmap.width() as f32, pixmap.height() as f32, transparent, worn);
    raster(&f, pixmap);
}

/// A frame drawn on the CPU (tiny-skia), anti-aliased.
pub fn raster(f: &Frame, pixmap: &mut PixmapMut) {
    match f.background {
        Some(bg) => pixmap.fill(color(bg, 1.0)),
        None => pixmap.fill(Color::TRANSPARENT),
    }
    for shape in &f.shapes {
        let t = shape.transform;
        let transform = Transform::from_row(t[0], t[1], t[2], t[3], t[4], t[5]);
        let mut pb = PathBuilder::new();
        for (sp, closed) in &shape.subs {
            if sp.is_empty() {
                continue;
            }
            pb.move_to(sp[0][0], sp[0][1]);
            for q in 1..sp.len() {
                pb.cubic_to(sp[q - 1][4], sp[q - 1][5], sp[q][2], sp[q][3], sp[q][0], sp[q][1]);
            }
            if *closed {
                let last = sp[sp.len() - 1];
                pb.cubic_to(last[4], last[5], sp[0][2], sp[0][3], sp[0][0], sp[0][1]);
                pb.close();
            }
        }
        let Some(path) = pb.finish() else { continue };
        if let Some((rgb, alpha, evenodd)) = shape.fill {
            let mut paint = Paint::default();
            paint.set_color(color(rgb, alpha));
            paint.anti_alias = true;
            pixmap.fill_path(&path, &paint, if evenodd { FillRule::EvenOdd } else { FillRule::Winding }, transform, None);
        }
        if let Some((rgb, alpha, line)) = &shape.stroke {
            let mut paint = Paint::default();
            paint.set_color(color(*rgb, *alpha));
            paint.anti_alias = true;
            let stroke = Stroke { width: line.width, line_cap: cap(&line.cap), line_join: join(&line.join), miter_limit: 10.0, ..Stroke::default() };
            pixmap.stroke_path(&path, &paint, &stroke, transform, None);
        }
    }
}
