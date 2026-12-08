// React Native Reusables `Text` (MIT, founded-labs/react-native-reusables): a Text with the foreground colour by default.
import * as React from "react";
import { Text as RNText } from "react-native";
import { cn } from "../../lib/utils";

export function Text({ className, ...props }: React.ComponentProps<typeof RNText> & { className?: string }) {
  return <RNText className={cn("text-base text-foreground", className)} {...props} />;
}
