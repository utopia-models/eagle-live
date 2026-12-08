// shadcn/ui Badge (https://ui.shadcn.com/docs/components/badge, MIT).
import * as React from "react";
import { cn } from "@/lib/utils";
export function Badge({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return <span className={cn("inline-flex items-center rounded-full bg-primary px-2 text-xs font-bold text-primary-foreground", className)} {...props} />;
}
