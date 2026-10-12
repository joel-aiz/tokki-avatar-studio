//! 2D affine [a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f (as the canvas and tiny-skia take it).
pub type Mat = [f32; 6];
pub const IDENTITY: Mat = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0];

pub fn mul(m: &Mat, n: &Mat) -> Mat {
    [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3],
     m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]]
}

pub fn inv(m: &Mat) -> Mat {
    let det = m[0] * m[3] - m[1] * m[2];
    [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det]
}

pub fn translate(x: f32, y: f32) -> Mat { [1.0, 0.0, 0.0, 1.0, x, y] }
pub fn rotate(deg: f32) -> Mat {
    let (s, c) = deg.to_radians().sin_cos();
    [c, s, -s, c, 0.0, 0.0]
}
pub fn scale(sx: f32, sy: f32) -> Mat { [sx, 0.0, 0.0, sy, 0.0, 0.0] }
pub fn apply(m: &Mat, x: f32, y: f32) -> [f32; 2] { [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]] }

/// A point turned about a center by degrees (clockwise on the page, as the bones turn).
#[allow(dead_code)] // no caller in the crate yet; kept for the planned port of the prototype's turned()
pub fn turned(p: [f32; 2], c: [f32; 2], deg: f32) -> [f32; 2] {
    let [x, y] = apply(&rotate(deg), p[0] - c[0], p[1] - c[1]);
    [x + c[0], y + c[1]]
}
