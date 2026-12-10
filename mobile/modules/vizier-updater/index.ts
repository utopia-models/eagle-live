// The native half of the self-update (Android only). On the web build, or an APK without the module, every call is a no-op.
import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo";

type Native = {
  installedVersionCode(): number;
  canInstall(): boolean;
  openInstallSettings(): void;
  lastStatus(): string;
  install(url: string, sha256: string, versionCode: number): Promise<string>;
};
export const Updater: Native | null = Platform.OS === "android" ? requireOptionalNativeModule<Native>("VizierUpdater") : null;
