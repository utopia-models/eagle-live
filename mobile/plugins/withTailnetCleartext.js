// Cleartext http ONLY to Ra's tailnet IP and the http update feed's host (T-005530: app.config.ts passes { hosts }). WireGuard already encrypts it; no DNS needed, so Android Private DNS cannot break it.
// Every other host stays https-only: no global usesCleartextTraffic. UTO-10092 (copied from eagle/mobile for the Vizier app, UTO-10212).
const { withAndroidManifest, withDangerousMod } = require("expo/config-plugins");
const fs = require("fs");
const path = require("path");

const xml = (hosts) => `<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
  <base-config cleartextTrafficPermitted="false" />
  <domain-config cleartextTrafficPermitted="true">
${hosts.map(h => `    <domain includeSubdomains="false">${h}</domain>`).join("\n")}
  </domain-config>
</network-security-config>
`;

module.exports = (config, opts = {}) => {
  const hosts = opts.hosts && opts.hosts.length ? opts.hosts : ["100.127.249.81"];
  const XML = xml(hosts);
  config = withDangerousMod(config, ["android", (c) => {
    const dir = path.join(c.modRequest.platformProjectRoot, "app/src/main/res/xml");
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, "network_security_config.xml"), XML);
    return c;
  }]);
  return withAndroidManifest(config, (c) => {
    const app = c.modResults.manifest.application[0];
    app.$["android:networkSecurityConfig"] = "@xml/network_security_config";
    delete app.$["android:usesCleartextTraffic"];
    return c;
  });
};
