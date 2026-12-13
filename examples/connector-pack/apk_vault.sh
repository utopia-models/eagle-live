# An example APK connector pack: EAGLE_LIVE_APK_PACK=/path/to/apk_vault.sh (sourced by mobile/scripts/eagle-live-apk).
#
# A pack may define two bash functions; eagle-live-apk uses its own default for any it leaves out:
#   apk_secrets DIR   write the upload key to DIR/k.p12 and its password to DIR/pw (DIR is 0700 and deleted after the build);
#                     may export EAGLE_ACCESS_ID / EAGLE_ACCESS_SECRET for a server behind Cloudflare Access.
#   apk_device NAME   print the adb serial for a device name (a team's device registry).
#
# This one reads secrets with a vault command you name, the way a team plugs in its own secret store, and resolves device names
# with a registry command. Keep a private pack and its config outside this repo (the team's own repo or /etc/eagle-live/apk.env):
#   APK_VAULT_CMD="my-vault get"           run as: $APK_VAULT_CMD NAME [ENV], prints the value
#   APK_VAULT_KEYSTORE_B64=...             name of the base64 .p12 secret      (default EAGLE_LIVE_MOBILE_UPLOAD_KEYSTORE_B64)
#   APK_VAULT_KEYSTORE_PASSWORD=...        name of its password secret         (default EAGLE_LIVE_MOBILE_UPLOAD_KEYSTORE_PASSWORD)
#   APK_VAULT_ACCESS_ID / _SECRET          names of an Access service token pair (optional), APK_VAULT_ACCESS_ENV its vault env
#   APK_DEVICE_CMD="my-devices serial"     run as: $APK_DEVICE_CMD NAME, prints the adb serial (optional)

apk_secrets() {
  local d=$1
  : "${APK_VAULT_CMD:?apk_vault.sh needs APK_VAULT_CMD}"
  ( umask 077
    $APK_VAULT_CMD "${APK_VAULT_KEYSTORE_B64:-EAGLE_LIVE_MOBILE_UPLOAD_KEYSTORE_B64}" | base64 -d > "$d/k.p12"
    $APK_VAULT_CMD "${APK_VAULT_KEYSTORE_PASSWORD:-EAGLE_LIVE_MOBILE_UPLOAD_KEYSTORE_PASSWORD}" > "$d/pw" )
  if [ -n "${APK_VAULT_ACCESS_ID:-}" ]; then
    EAGLE_ACCESS_ID="$($APK_VAULT_CMD "$APK_VAULT_ACCESS_ID" ${APK_VAULT_ACCESS_ENV:-})"
    EAGLE_ACCESS_SECRET="$($APK_VAULT_CMD "$APK_VAULT_ACCESS_SECRET" ${APK_VAULT_ACCESS_ENV:-})"
    export EAGLE_ACCESS_ID EAGLE_ACCESS_SECRET
  fi
}

if [ -n "${APK_DEVICE_CMD:-}" ]; then
  apk_device() { $APK_DEVICE_CMD "$1"; }
fi
