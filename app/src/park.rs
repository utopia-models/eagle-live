// park.rs: Alt+V hides Eagle Live, and Alt+V shows it again. Eagle Live never minimizes (Cluely window, plan 2026-12-10 section 2):
// the window has no taskbar button and no minimize; a window minimized anyway (Win+D, Win+M) is un-minimized by the 2 s
// keeper in main.rs. Only a window HIDDEN by Alt+V (or the tray) is left alone; the park state decides what the next
// Alt+V does and when a window shown some other way is the keeper's again. Content protection is not part of this: it
// is enforced on a parked window exactly as on a shown one.
//
// Pure logic only (no Tauri), so it is tested on any host: `rustc --edition 2021 --test app/src/park.rs && ./park`.
use std::sync::Mutex;
use std::time::{Duration, Instant};

/// A parked window that is back on screen this long (restored from the taskbar) is no longer parked, and the keeper
/// owns it again. The grace covers the moment between "parked" and the minimize taking effect.
pub const GRACE: Duration = Duration::from_secs(3);

/// A window hidden (Alt+V, the tray, the menu) comes back on its own after this long: Hide is for a moment (a screen
/// share), and a window left parked for good looked "closed" to the reader (2026-12-11: "Eagle Live not on screen").
pub const MAX_PARK: Duration = Duration::from_secs(600);

/// What the 2 s keeper does with the window this tick.
#[derive(Debug, PartialEq, Eq)]
pub enum Keep {
    /// Not parked: un-minimize, show, topmost, back in its slot.
    Restore,
    /// Parked and hidden (or still inside the grace): leave it alone.
    Leave,
    /// Parked, but the window is visible some other way: unpark, then keep it as usual.
    Unpark,
}

/// `parked_for`: how long ago Alt+V hid the window, `None` when it is not parked. `hidden`: the window is not visible.
/// A minimized window is not "hidden": it is un-minimized by the keeper like any unparked one.
pub fn keep(parked_for: Option<Duration>, hidden: bool) -> Keep {
    match parked_for {
        None => Keep::Restore,
        Some(d) if hidden && d >= MAX_PARK => Keep::Restore,
        Some(_) if hidden => Keep::Leave,
        Some(d) if d >= GRACE => Keep::Unpark,
        Some(_) => Keep::Leave,
    }
}

/// What Alt+V does: hide a shown window, or show a hidden one.
#[derive(Debug, PartialEq, Eq)]
pub enum Toggle {
    Hide,
    Show,
}

pub fn toggle(parked: bool, hidden: bool) -> Toggle {
    if parked || hidden {
        Toggle::Show
    } else {
        Toggle::Hide
    }
}

/// The app's state: when Alt+V hid the window (`None` = not parked).
pub static PARKED: Mutex<Option<Instant>> = Mutex::new(None);

pub fn parked_for(now: Instant) -> Option<Duration> {
    PARKED.lock().ok().and_then(|p| p.map(|t| now.saturating_duration_since(t)))
}

pub fn set_parked(at: Option<Instant>) {
    if let Ok(mut p) = PARKED.lock() {
        *p = at;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ms(n: u64) -> Duration {
        Duration::from_millis(n)
    }

    #[test]
    fn keeper_leaves_a_hidden_parked_window() {
        assert_eq!(keep(Some(ms(10)), true), Keep::Leave);
        assert_eq!(keep(Some(Duration::from_secs(599)), true), Keep::Leave);
        assert_eq!(keep(Some(MAX_PARK), true), Keep::Restore); // never parked for good
    }

    #[test]
    fn keeper_restores_an_unparked_window_even_if_minimized() {
        // Win+D / the taskbar: a minimized, unparked window is un-minimized (it never minimizes)
        assert_eq!(keep(None, false), Keep::Restore);
        assert_eq!(keep(None, true), Keep::Restore); // hidden but not parked: shown again
    }

    #[test]
    fn shown_some_other_way_unparks_after_the_grace() {
        assert_eq!(keep(Some(ms(500)), false), Keep::Leave); // hide not landed yet
        assert_eq!(keep(Some(GRACE), false), Keep::Unpark);
    }

    #[test]
    fn alt_v_toggles() {
        assert_eq!(toggle(false, false), Toggle::Hide);
        assert_eq!(toggle(true, true), Toggle::Show);
        assert_eq!(toggle(false, true), Toggle::Show); // hidden some other way: bring it back
    }

    #[test]
    fn shared_state_round_trip() {
        let t = Instant::now();
        set_parked(Some(t));
        assert_eq!(parked_for(t + ms(5)), Some(ms(5)));
        set_parked(None);
        assert_eq!(parked_for(t), None);
    }
}
