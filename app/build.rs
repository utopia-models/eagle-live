fn main() {
    // The build's own git sha + time, so the running app can say which commit it is (GET /state app_build on the
    // server): a detector compares it with main instead of guessing from a file date on the laptop.
    let sha = std::env::var("EAGLE_LIVE_GIT_SHA").ok().filter(|s| !s.is_empty()).or_else(|| {
        std::process::Command::new("git").args(["rev-parse", "--short=12", "HEAD"]).output().ok()
            .filter(|o| o.status.success()).map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
    }).unwrap_or_else(|| "unknown".into());
    let built = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    println!("cargo:rustc-env=EAGLE_LIVE_GIT_SHA={sha}");
    println!("cargo:rustc-env=EAGLE_LIVE_BUILT_AT={built}");
    println!("cargo:rerun-if-changed=../.git/HEAD");
    println!("cargo:rerun-if-changed=../.git/refs/heads");
    println!("cargo:rerun-if-env-changed=EAGLE_LIVE_GIT_SHA");
    // The updater's public key (minisign, `cargo tauri signer generate`; scripts/publish-update.sh passes it from the
    // vault, or updater.pub beside this file). Empty = this build never updates itself (a dev build), never a build that
    // trusts any feed (UTO-14403).
    println!("cargo:rerun-if-env-changed=EAGLE_LIVE_UPDATER_PUBKEY");
    println!("cargo:rerun-if-changed=updater.pub");
    let key = std::env::var("EAGLE_LIVE_UPDATER_PUBKEY").ok().filter(|s| !s.trim().is_empty())
        .or_else(|| std::fs::read_to_string("updater.pub").ok().map(|s| s.trim().to_string()).filter(|s| !s.is_empty()))
        .unwrap_or_default();
    println!("cargo:rustc-env=EAGLE_LIVE_UPDATER_PUBKEY={key}");
    // The app's own commands, declared so a capability can grant them (allow-<command>): the page the eagle-live server serves
    // (capabilities/remote.json, a remote origin) may call only what is declared here AND granted there.
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&["config", "selftest_report", "win_ctl", "smoke_key", "hit_rects", "ui_state", "open_url"]),
    ))
    .expect("tauri-build")
}
