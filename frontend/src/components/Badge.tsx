import type { ReactNode } from "react";

export type BadgeTone = "emerald" | "amber" | "red" | "blue" | "slate";

const TONE_CLASSES: Record<BadgeTone, string> = {
  emerald: "bg-[#e6f7f2] text-[#007a5f] border-[#c2ebe0]",
  amber: "bg-[#fef5e4] text-[#9b6100] border-[#f4dfb4]",
  red: "bg-[#fdecec] text-[#b42318] border-[#f5c7c4]",
  blue: "bg-[#eaf2fe] text-[#175cd3] border-[#c4dcfa]",
  slate: "bg-[#f0f3f4] text-[#4b5d66] border-[#d9e1e3]",
};

interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}

export function Badge({ tone = "slate", children, className = "" }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}
