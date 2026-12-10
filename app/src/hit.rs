// hit.rs: the click-through hit test, pure logic (no Tauri) so it is tested on any host:
// `rustc --edition 2021 --test app/src/hit.rs -o /tmp/hit_t && /tmp/hit_t`.
// The page reports the rects it wants clickable (CSS px, relative to the window's client area); a 30 ms thread asks
// `ignore()` whether the window should let the mouse fall through to the app behind it.

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

pub fn inside(rects: &[Rect], px: f64, py: f64) -> bool {
    rects.iter().any(|r| px >= r.x && py >= r.y && px < r.x + r.w && py < r.y + r.h)
}

/// Cursor in screen pixels -> CSS px in the client area. `inner` is the client area's top-left in screen pixels.
pub fn to_css(cursor: (f64, f64), inner: (f64, f64), scale: f64) -> (f64, f64) {
    let s = if scale > 0.0 { scale } else { 1.0 };
    ((cursor.0 - inner.0) / s, (cursor.1 - inner.1) / s)
}

/// Should the window ignore the mouse? Never in interact mode, never before the page reported any rect (an old page
/// must not be dead), else only when the cursor is outside every rect.
pub fn ignore(interact: bool, reported: bool, rects: &[Rect], px: f64, py: f64) -> bool {
    if interact || !reported {
        return false;
    }
    !inside(rects, px, py)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn r(x: f64, y: f64, w: f64, h: f64) -> Rect { Rect { x, y, w, h } }

    #[test]
    fn inside_any_rect() {
        let v = [r(10.0, 10.0, 100.0, 40.0), r(200.0, 200.0, 50.0, 50.0)];
        assert!(inside(&v, 10.0, 10.0));
        assert!(inside(&v, 109.9, 49.9));
        assert!(!inside(&v, 110.0, 20.0)); // right edge exclusive
        assert!(inside(&v, 220.0, 220.0));
        assert!(!inside(&v, 150.0, 150.0));
        assert!(!inside(&[], 0.0, 0.0));
    }

    #[test]
    fn scale_and_offset() {
        assert_eq!(to_css((300.0, 450.0), (100.0, 50.0), 2.0), (100.0, 200.0));
        assert_eq!(to_css((5.0, 5.0), (0.0, 0.0), 0.0), (5.0, 5.0));
    }

    #[test]
    fn ignore_rules() {
        let v = [r(0.0, 0.0, 100.0, 100.0)];
        assert!(!ignore(false, false, &[], 500.0, 500.0)); // nothing reported: fully interactive
        assert!(!ignore(true, true, &v, 500.0, 500.0)); // interact mode: all clickable
        assert!(ignore(false, true, &v, 500.0, 500.0)); // outside: fall through
        assert!(!ignore(false, true, &v, 50.0, 50.0)); // on the pill: clickable
        assert!(ignore(false, true, &[], 5.0, 5.0)); // reported empty: everything falls through
    }
}
