use crate::assemble::Scene;
use crate::catalog::hex_rgb;
use crate::controls::Controls;
use crate::geom::{apply, inv, mul, rotate, scale, translate, Mat, IDENTITY};
use std::collections::HashMap;
use tiny_skia::{Color, FillRule, LineCap, LineJoin, Paint, PathBuilder, PixmapMut, Stroke, Transform};

fn worlds(scene: &Scene, c: &Controls) -> Vec<HashMap<String, Mat>> {
    scene.items.iter().map(|it| {
        let mut w: HashMap<String, Mat> = HashMap::new();
        for n in &it.order {
            let b = &it.bones[n];
            let [px, py] = b.pivot;
            let m = c.bones.get(n).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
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

/// The scene in the pose of the controls, onto the pixmap: its background (or nothing, when `transparent`), then the
/// layers back to front. A transparent frame is premultiplied RGBA.
pub fn render(scene: &Scene, c: &Controls, pixmap: &mut PixmapMut, transparent: bool) {
    if transparent {
        pixmap.fill(Color::TRANSPARENT);
    } else {
        let bg = scene.background.unwrap_or([1.0, 1.0, 1.0]);
        pixmap.fill(color(bg, 1.0));
    }
    let (width, height) = (pixmap.width() as f32, pixmap.height() as f32);
    let [cw, ch] = scene.canvas;
    let k = (width / cw).min(height / ch);
    let view = mul(&translate((width - cw * k) / 2.0, (height - ch * k) / 2.0), &scale(k, k));
    let w = worlds(scene, c);
    for l in scene.layers.iter().rev() {
        let s = &l.spec;
        let op = if s.fixed { s.opacity } else {
            s.alias.as_ref().and_then(|a| c.opacity.get(a)).or_else(|| c.opacity.get(&s.name)).copied().unwrap_or(s.opacity)
        };
        if !(op > 0.5) {
            continue;
        }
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
        let t = mul(&view, &m);
        let transform = Transform::from_row(t[0], t[1], t[2], t[3], t[4], t[5]);
        for (pi, p) in s.paths.iter().enumerate() {
            let mut pb = PathBuilder::new();
            for (si, sub) in p.subs.iter().enumerate() {
                let sp: &Vec<[f32; 6]> = match &pts { Some(all) => &all[pi][si], None => &sub.pts };
                if sp.is_empty() {
                    continue;
                }
                pb.move_to(sp[0][0], sp[0][1]);
                for q in 1..sp.len() {
                    pb.cubic_to(sp[q - 1][4], sp[q - 1][5], sp[q][2], sp[q][3], sp[q][0], sp[q][1]);
                }
                if sub.closed {
                    let last = sp[sp.len() - 1];
                    pb.cubic_to(last[4], last[5], sp[0][2], sp[0][3], sp[0][0], sp[0][1]);
                    pb.close();
                }
            }
            let Some(path) = pb.finish() else { continue };
            let alpha = op / 100.0 * p.opacity;
            if let Some(mut rgb) = p.fill {
                if let Some((hex, amt)) = p.role.as_ref().and_then(|r| c.tints.get(r)) {
                    if *amt != 0.0 {
                        if let Some(src) = scene.roles.get(p.role.as_ref().unwrap()) {
                            let to = hex_rgb(hex);
                            rgb = std::array::from_fn(|i| (rgb[i] + amt * (to[i] - src[i])).clamp(0.0, 1.0));
                        }
                    }
                }
                let mut paint = Paint::default();
                paint.set_color(color(rgb, alpha * p.fill_opacity));
                paint.anti_alias = true;
                pixmap.fill_path(&path, &paint, if p.evenodd { FillRule::EvenOdd } else { FillRule::Winding }, transform, None);
            }
            if let Some(rgb) = p.stroke {
                let mut paint = Paint::default();
                paint.set_color(color(rgb, alpha * p.stroke_opacity));
                paint.anti_alias = true;
                let stroke = Stroke { width: p.stroke_width, line_cap: cap(&p.line_cap), line_join: join(&p.line_join), miter_limit: 10.0, ..Stroke::default() };
                pixmap.stroke_path(&path, &paint, &stroke, transform, None);
            }
        }
    }
}
