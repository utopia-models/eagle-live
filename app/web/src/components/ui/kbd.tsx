// shadcn/ui Kbd (https://ui.shadcn.com/docs/components/kbd, MIT). A key-cap chip; app.html's legend renders it as <b>.
import * as React from "react";
import { cn } from "@/lib/utils";
export function Kbd({ className, ...props }: React.HTMLAttributes<HTMLElement>) {
  return <b className={cn("kbd", className)} {...props} />;
}
