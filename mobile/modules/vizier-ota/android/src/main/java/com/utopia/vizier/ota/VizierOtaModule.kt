package com.utopia.vizier.ota

import android.content.Intent
import android.net.Uri
import android.provider.Settings
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class VizierOtaModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("VizierOta")
    OnCreate { appContext.reactContext?.let { Ota.schedule(it) } }
    // Check the feed now (the JS timer calls this on launch and every 10 min). Runs off the main thread; returns the status line.
    AsyncFunction("check") { why: String -> appContext.reactContext?.let { Ota.check(it, why) } ?: "no context" }
    Function("status") {
      val c = appContext.reactContext ?: return@Function ""
      val p = Ota.prefs(c)
      "${p.getString("status", "no check yet")} | installer=${Ota.installerOfRecord(c)} | feed=${p.getLong("feed_version", -1)} have=${Ota.installedVersion(c)}"
    }
    // The one-time 'install unknown apps' switch for Vizier (Android keeps it off until the user flips it).
    Function("openInstallSettings") {
      appContext.reactContext?.let { c ->
        c.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${c.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
      }
    }
  }
}
