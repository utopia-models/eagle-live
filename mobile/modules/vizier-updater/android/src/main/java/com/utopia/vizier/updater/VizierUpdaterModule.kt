// Vizier self-update (T-005530). Copied in shape from Android's PackageInstaller session API
// (https://developer.android.com/reference/android/content/pm/PackageInstaller) and the fleet DPC's Installer/Ota (inbound/dpc).
// JS (src/selfUpdate.ts) reads version.json and decides; this downloads the APK, verifies sha256, package and versionCode, and commits a session.
// The session result lands in InstallResultReceiver: STATUS_PENDING_USER_ACTION opens the system install prompt.
package com.utopia.vizier.updater

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.File
import java.io.FileInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

class UpdateException(msg: String) : CodedException(message = msg)

class VizierUpdaterModule : Module() {
  private val ctx: Context get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  override fun definition() = ModuleDefinition {
    Name("VizierUpdater")

    Function("installedVersionCode") { Installer.installedVersion(ctx).toDouble() }
    // "Install unknown apps" for Vizier: Android asks once; without it the session fails, so JS sends the user to the toggle first
    Function("canInstall") { Build.VERSION.SDK_INT < 26 || ctx.packageManager.canRequestPackageInstalls() }
    Function("openInstallSettings") {
      val i = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
      ctx.startActivity(i)
    }
    Function("lastStatus") { Installer.prefs(ctx).getString("status", "") ?: "" }

    // Blocking (download + session write): AsyncFunction runs off the main thread.
    AsyncFunction("install") { url: String, sha256: String, versionCode: Double ->
      Installer.install(ctx, url, sha256.lowercase(), versionCode.toLong())
    }
  }
}

object Installer {
  fun prefs(c: Context) = c.getSharedPreferences("vizier-updater", Context.MODE_PRIVATE)
  fun record(c: Context, s: String) { prefs(c).edit().putString("status", s).putLong("at", System.currentTimeMillis()).apply() }

  @Suppress("DEPRECATION")
  fun versionOf(p: PackageInfo): Long = if (Build.VERSION.SDK_INT >= 28) p.longVersionCode else p.versionCode.toLong()

  fun installedVersion(c: Context): Long = try { versionOf(c.packageManager.getPackageInfo(c.packageName, 0)) } catch (e: Exception) { -1L }

  private fun download(c: Context, url: String, sha256: String): File {
    val f = File(c.cacheDir, "vizier-update.apk")
    val tmp = File(c.cacheDir, "vizier-update.apk.part")
    val conn = URL(url).openConnection() as HttpURLConnection
    conn.connectTimeout = 15_000; conn.readTimeout = 60_000
    try {
      if (conn.responseCode != 200) throw UpdateException("download $url: HTTP ${conn.responseCode}")
      val md = MessageDigest.getInstance("SHA-256")
      conn.inputStream.use { inp -> tmp.outputStream().use { out ->
        val b = ByteArray(65536)
        while (true) { val n = inp.read(b); if (n <= 0) break; md.update(b, 0, n); out.write(b, 0, n) }
      } }
      val got = md.digest().joinToString("") { "%02x".format(it) }
      if (got != sha256) { tmp.delete(); throw UpdateException("sha256 mismatch: feed $sha256, downloaded $got") }
      if (!tmp.renameTo(f)) throw UpdateException("cannot move the download into place")
      return f
    } finally { conn.disconnect() }
  }

  fun install(c: Context, url: String, sha256: String, want: Long): String {
    val have = installedVersion(c)
    if (want <= have) return "up to date (have $have, feed $want)"
    record(c, "downloading $want")
    val apk = download(c, url, sha256)
    @Suppress("DEPRECATION")
    val pi = c.packageManager.getPackageArchiveInfo(apk.path, 0) ?: throw UpdateException("not a readable APK")
    if (pi.packageName != c.packageName) throw UpdateException("archive is ${pi.packageName}, not ${c.packageName}: refused")
    if (versionOf(pi) != want) throw UpdateException("archive versionCode ${versionOf(pi)} is not the feed's $want: refused")

    val pkgi = c.packageManager.packageInstaller
    val p = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
    p.setAppPackageName(c.packageName)
    p.setSize(apk.length())
    if (Build.VERSION.SDK_INT >= 31) p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
    val id = pkgi.createSession(p)
    try {
      pkgi.openSession(id).use { s ->
        FileInputStream(apk).use { inp -> s.openWrite("base.apk", 0, apk.length()).use { out -> inp.copyTo(out, 65536); s.fsync(out) } }
        val i = Intent(c, InstallResultReceiver::class.java).setPackage(c.packageName)
        val fl = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
        s.commit(PendingIntent.getBroadcast(c, id, i, fl).intentSender)
      }
    } catch (e: Exception) {
      try { pkgi.abandonSession(id) } catch (ignored: Exception) {}
      throw UpdateException("session failed: $e")
    }
    record(c, "committed session $id: versionCode $have -> $want")
    return "committed $have -> $want"
  }
}

/** The session's result. A self-update's SUCCESS is never seen here (the replace kills this process); the relaunched app reads the new versionCode. */
class InstallResultReceiver : android.content.BroadcastReceiver() {
  override fun onReceive(c: Context, i: Intent) {
    val st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, -999)
    when (st) {
      PackageInstaller.STATUS_PENDING_USER_ACTION -> {
        @Suppress("DEPRECATION")
        val confirm: Intent? = if (Build.VERSION.SDK_INT >= 33) i.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java) else i.getParcelableExtra(Intent.EXTRA_INTENT)
        Installer.record(c, "waiting for the install prompt")
        confirm?.let { c.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
      }
      PackageInstaller.STATUS_SUCCESS -> Installer.record(c, "installed versionCode " + Installer.installedVersion(c))
      else -> Installer.record(c, "failed status=$st " + (i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: ""))
    }
  }
}
