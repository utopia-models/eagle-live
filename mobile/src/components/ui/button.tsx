// React Native Reusables `Button` (MIT): cva variants on a Pressable, shadcn token names. Sizes are 44 pt minimum (Apple HIG).
import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { Pressable } from "react-native";
import { cn } from "../../lib/utils";

export const buttonVariants = cva("items-center justify-center flex-row gap-2 active:opacity-70", {
  variants: {
    variant: {
      default: "bg-primary",
      secondary: "bg-card",
      ghost: "bg-transparent",
      outline: "border border-border bg-transparent",
    },
    size: {
      default: "h-11 px-5 rounded-full",
      sm: "h-8 px-3 rounded-lg",
      icon: "h-11 w-11 rounded-full",
    },
  },
  defaultVariants: { variant: "default", size: "default" },
});

type Props = React.ComponentProps<typeof Pressable> & VariantProps<typeof buttonVariants> & { className?: string };
export function Button({ className, variant, size, ...props }: Props) {
  return <Pressable role="button" className={cn(buttonVariants({ variant, size }), props.disabled && "opacity-30", className)} {...props} />;
}
