// Cleartext http ONLY to Ra's tailnet IP (WireGuard already encrypts it; no DNS needed, so Android Private DNS cannot break it).
// Every other host stays https-only: no global usesCleartextTraffic. UTO-10092 (copied from eagle/mobile for the Vizier app, UTO-10212).
const { withAndroidManifest, withDangerousMod } = require("expo/config-plugins");
const fs = require("fs");
const path = require("path");

const XML = `<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
  <base-config cleartextTrafficPermitted="false" />
  <domain-config cleartextTrafficPermitted="true">
    <domain includeSubdomains="false">100.127.249.81</domain>
    <domain includeSubdomains="false">100.71.25.43</domain>   <!-- nova: the self-update feed, :8791/updates/vizier (UTO-12431) -->
  </domain-config>
</network-security-config>
`;

module.exports = (config) => {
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
