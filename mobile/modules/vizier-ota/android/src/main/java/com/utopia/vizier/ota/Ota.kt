package com.utopia.vizier.ota

import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.os.Build
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Vizier updates ITSELF from the nova feed with no adb and no tap (UTO-12431; copied from the DPC's Ota.java + Installer.java).
 * version.json -> higher versionCode -> download -> sha256 -> archive package + versionCode + SIGNER == our signer -> one PackageInstaller
 * session with USER_ACTION_NOT_REQUIRED. Android waives the prompt for an app updating itself that targets a recent SDK and holds
 * UPDATE_PACKAGES_WITHOUT_USER_ACTION, once it is its own installer of record (the first install by Chrome is not).
 * Result of the last check is kept in prefs ("status") and shown in Settings.
 */
object Ota {
  const val TAG = "VizierOta"
  const val FEED = "http://100.71.25.43:8791/updates/vizier/version.json"
  private const val JOB_ID = 12431
  private const val EVERY_MS = 15 * 60_000L   // JobScheduler's floor; the JS timer checks every 10 min while the app is open
  @Volatile private var busy = false

  fun prefs(c: Context) = c.getSharedPreferences("vizier_ota", Context.MODE_PRIVATE)

  fun record(c: Context, msg: String) {
    android.util.Log.i(TAG, msg)
    prefs(c).edit().putString("status", msg).putLong("status_ts", System.currentTimeMillis()).apply()
  }

  fun schedule(c: Context) {
    val js = c.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
    if (js.getPendingJob(JOB_ID) != null) return
    js.schedule(JobInfo.Builder(JOB_ID, ComponentName(c, OtaJobService::class.java))
      .setPeriodic(EVERY_MS).setPersisted(true).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build())
  }

  fun installedVersion(c: Context): Long = c.packageManager.getPackageInfo(c.packageName, 0).longVersionCode

  fun installerOfRecord(c: Context): String? = try {
    if (Build.VERSION.SDK_INT >= 30) c.packageManager.getInstallSourceInfo(c.packageName).installingPackageName
    else @Suppress("DEPRECATION") c.packageManager.getInstallerPackageName(c.packageName)
  } catch (e: Exception) { null }

  private fun signers(pi: PackageInfo): Set<String> {
    val si = pi.signingInfo ?: return emptySet()
    val arr = if (si.hasMultipleSigners()) si.apkContentsSigners else si.signingCertificateHistory
    return arr.map { sha256(it.toByteArray()) }.toSet()
  }
  private fun sha256(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

  /** One check now. Blocking: call it off the main thread. Returns the status line. */
  fun check(c: Context, why: String, feed: String = FEED): String {
    if (busy) return "busy"
    busy = true
    try {
      val body = fetch(feed) ?: return done(c, "feed unreachable: $feed")
      val m = JSONObject(body)
      if (m.optString("packageName", c.packageName) != c.packageName) return done(c, "feed is for ${m.optString("packageName")}, ignored")
      val want = m.optLong("versionCode", -1); val have = installedVersion(c)
      prefs(c).edit().putLong("feed_version", want).apply()
      if (want <= have) return done(c, "up to date (have $have, feed $want)")
      val sha = m.optString("sha256", ""); val url = m.optString("url", "")
      if (sha.isEmpty() || url.isEmpty()) return done(c, "feed lacks url/sha256, refused")
      val key = "$want:$sha"
      if (prefs(c).getString("failed", "") == key) return done(c, "versionCode $want already failed, waiting for a new publish")
      val f = download(c, url, sha) ?: run {
        if (prefs(c).getString("status", "").orEmpty().startsWith("sha256 mismatch")) prefs(c).edit().putString("failed", key).apply()
        return prefs(c).getString("status", "download failed")!!
      }
      val pi = c.packageManager.getPackageArchiveInfo(f.absolutePath, PackageManager.GET_SIGNING_CERTIFICATES)
      fun refuse(msg: String): String { f.delete(); prefs(c).edit().putString("failed", key).apply(); return done(c, msg) }
      if (pi == null) return refuse("not a readable APK, refused")
      if (pi.packageName != c.packageName) return refuse("archive is ${pi.packageName}, refused")
      if (pi.longVersionCode != want) return refuse("archive versionCode ${pi.longVersionCode} != feed $want, refused")
      val mine = signers(c.packageManager.getPackageInfo(c.packageName, PackageManager.GET_SIGNING_CERTIFICATES))
      val theirs = signers(pi)
      if (theirs.isEmpty() || theirs.intersect(mine).isEmpty()) return refuse("archive signer is not ours, refused")
      val want2 = m.optString("signerSha256", "")
      if (want2.isNotEmpty() && !theirs.contains(want2.lowercase())) return refuse("archive signer != feed signerSha256, refused")
      if (!c.packageManager.canRequestPackageInstalls()) { f.delete(); return done(c, "ready: $have -> $want but 'install unknown apps' is off for Vizier (allow it once in Settings > Apps > Vizier)") }
      return done(c, if (install(c, f, want)) "committed $have -> $want" else prefs(c).getString("status", "install failed")!!)
    } catch (e: Exception) {
      return done(c, "check failed: $e")
    } finally { busy = false }
  }

  private fun done(c: Context, msg: String): String { record(c, msg); return msg }

  private fun fetch(url: String): String? = try {
    val h = URL(url).openConnection() as HttpURLConnection
    h.connectTimeout = 8000; h.readTimeout = 15000
    if (h.responseCode == 200) h.inputStream.bufferedReader().readText() else null
  } catch (e: Exception) { null }

  private fun download(c: Context, url: String, sha: String): File? {
    val dir = File(c.cacheDir, "ota").apply { mkdirs() }
    val f = File(dir, "vizier.apk")
    try {
      val h = URL(url).openConnection() as HttpURLConnection
      h.connectTimeout = 8000; h.readTimeout = 120000
      if (h.responseCode != 200) { record(c, "download HTTP ${h.responseCode}"); return null }
      val md = MessageDigest.getInstance("SHA-256")
      h.inputStream.use { i -> f.outputStream().use { o -> val b = ByteArray(65536); while (true) { val n = i.read(b); if (n <= 0) break; md.update(b, 0, n); o.write(b, 0, n) } } }
      val got = md.digest().joinToString("") { "%02x".format(it) }
      if (!got.equals(sha, true)) { f.delete(); record(c, "sha256 mismatch: feed $sha got $got"); return null }
      return f
    } catch (e: Exception) { f.delete(); record(c, "download failed: $e"); return null }
  }

  private fun install(c: Context, apk: File, want: Long): Boolean {
    val pi = c.packageManager.packageInstaller
    val p = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
    p.setAppPackageName(c.packageName); p.setSize(apk.length())
    if (Build.VERSION.SDK_INT >= 31) p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
    var id = -1
    try {
      id = pi.createSession(p)
      pi.openSession(id).use { s ->
        apk.inputStream().use { i -> s.openWrite("base.apk", 0, apk.length()).use { o -> i.copyTo(o); s.fsync(o) } }
        val intent = Intent(c, InstallResultReceiver::class.java).setPackage(c.packageName).putExtra("want", want)
        val pend = PendingIntent.getBroadcast(c, id, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
        s.commit(pend.intentSender)
      }
      record(c, "committed session $id: versionCode $want (installed ${installedVersion(c)})")
      return true
    } catch (e: Exception) {
      if (id >= 0) try { pi.abandonSession(id) } catch (_: Exception) {}
      record(c, "session failed: $e"); return false
    }
  }
}

class OtaJobService : android.app.job.JobService() {
  override fun onStartJob(p: android.app.job.JobParameters): Boolean {
    Thread { try { Ota.check(this, "job") } finally { jobFinished(p, false) } }.start()
    return true
  }
  override fun onStopJob(p: android.app.job.JobParameters) = true
}

class BootReceiver : android.content.BroadcastReceiver() {
  override fun onReceive(c: Context, i: Intent) { Ota.schedule(c); val r = goAsync(); Thread { try { Ota.check(c, "boot") } finally { r.finish() } }.start() }
}

class InstallResultReceiver : android.content.BroadcastReceiver() {
  override fun onReceive(c: Context, i: Intent) {
    when (val st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, -1)) {
      PackageInstaller.STATUS_PENDING_USER_ACTION -> {
        // a prompt is needed (installer of record is not us yet, or Play Protect asks): surface it once; the user taps, later builds do not
        Ota.record(c, "install needs one tap (installer of record: ${Ota.installerOfRecord(c)})")
        @Suppress("DEPRECATION") val confirm = i.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
        confirm?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)?.let { try { c.startActivity(it) } catch (_: Exception) {} }
      }
      PackageInstaller.STATUS_SUCCESS -> Ota.record(c, "installed")
      else -> {
        Ota.record(c, "install failed status $st: ${i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}")
        if (st != PackageInstaller.STATUS_FAILURE_ABORTED) Ota.prefs(c).edit().putString("failed", "${i.getLongExtra("want", -1)}:").apply()
      }
    }
  }
}
