// React Native Reusables `Switch` (MIT) on @rn-primitives/switch.
import * as SwitchPrimitives from "@rn-primitives/switch";
import * as React from "react";
import { cn } from "../../lib/utils";

export function Switch({ className, ...props }: SwitchPrimitives.RootProps & { className?: string }) {
  return (
    <SwitchPrimitives.Root className={cn("h-8 w-14 flex-row items-center rounded-full border-2 border-transparent", props.checked ? "bg-primary" : "bg-border", className)} {...props}>
      <SwitchPrimitives.Thumb className={cn("h-7 w-7 rounded-full bg-foreground", props.checked ? "ml-6" : "ml-0")} />
    </SwitchPrimitives.Root>
  );
}
