"use client";

import React, { useMemo } from "react";
import katex from "katex";

interface MathTextProps {
  latex?: string | null;
  fallbackText: string;
  displayMode?: boolean;
  className?: string;
}

export function MathText({ latex, fallbackText, displayMode = false, className = "" }: MathTextProps) {
  const renderedHtml = useMemo(() => {
    if (!latex || !latex.trim()) return null;
    try {
      return katex.renderToString(latex, {
        displayMode,
        throwOnError: false,
        strict: false,
      });
    } catch {
      return null;
    }
  }, [latex, displayMode]);

  if (!renderedHtml) {
    return <span className={`font-devanagari ${className}`}>{fallbackText}</span>;
  }

  return (
    <span
      className={className}
      dangerouslySetInnerHTML={{ __html: renderedHtml }}
    />
  );
}
