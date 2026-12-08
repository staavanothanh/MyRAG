"use client";

import { splitHighlightSegments } from "@/lib/localSearch";

interface HighlightedTextProps {
  text: string;
  matchedTerms: string[];
  className?: string;
}

export function HighlightedText({ text, matchedTerms, className }: HighlightedTextProps) {
  const segments = splitHighlightSegments(text, matchedTerms);
  return (
    <span className={className}>
      {segments.map((seg, idx) =>
        seg.matched ? (
          <mark
            key={idx}
            className="rounded-[3px] bg-[var(--best-match)] px-0.5 text-foreground font-medium"
          >
            {seg.text}
          </mark>
        ) : (
          <span key={idx}>{seg.text}</span>
        )
      )}
    </span>
  );
}
