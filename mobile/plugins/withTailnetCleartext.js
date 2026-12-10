// Cleartext http ONLY to the hosts the build names (e.g. a tenant's tailnet IP, which WireGuard already encrypts); none by default (UTO-12644).
// Hosts: VIZIER_CLEARTEXT_HOSTS (comma list) plus the host of an http:// VIZIER_API_URL.
// Every other host stays https-only: no global usesCleartextTraffic. UTO-10092 (copied from eagle/mobile for the Vizier app, UTO-10212).
const { withAndroidManifest, withDangerousMod } = require("expo/config-plugins");
const fs = require("fs");
const path = require("path");

function cleartextHosts(env = process.env) {
  const hosts = String(env.VIZIER_CLEARTEXT_HOSTS || "").split(",").map((h) => h.trim()).filter(Boolean);
  const m = String(env.VIZIER_API_URL || "").match(/^http:\/\/([^/:?#]+)/i);
  if (m) hosts.push(m[1]);
  return [...new Set(hosts.filter((h) => /^[A-Za-z0-9.-]+$/.test(h)))];
}
function xml(hosts) {
  const dom = hosts.length
    ? `  <domain-config cleartextTrafficPermitted="true">\n${hosts.map((h) => `    <domain includeSubdomains="false">${h}</domain>`).join("\n")}\n  </domain-config>\n`
    : "";
  return `<?xml version="1.0" encoding="utf-8"?>\n<network-security-config>\n  <base-config cleartextTrafficPermitted="false" />\n${dom}</network-security-config>\n`;
}

const plugin = (config) => {
  config = withDangerousMod(config, ["android", (c) => {
    const dir = path.join(c.modRequest.platformProjectRoot, "app/src/main/res/xml");
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, "network_security_config.xml"), xml(cleartextHosts()));
    return c;
  }]);
  return withAndroidManifest(config, (c) => {
    const app = c.modResults.manifest.application[0];
    app.$["android:networkSecurityConfig"] = "@xml/network_security_config";
    delete app.$["android:usesCleartextTraffic"];
    return c;
  });
};
module.exports = plugin;
module.exports.cleartextHosts = cleartextHosts;
module.exports.xml = xml;
