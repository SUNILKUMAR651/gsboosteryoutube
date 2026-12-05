"use client";

import React from "react";

export function BrandLogo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="inline-flex items-center gap-2.5">
      <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#0F5132] text-white shadow-sm dark:bg-emerald-500 dark:text-emerald-950">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="3" y="4" width="18" height="13" rx="2.5" />
          <path d="M7 9h6M7 13h4" strokeLinecap="round" />
          <path d="M15.5 11.5l2 2 3-4" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M8 20h8M12 17v3" strokeLinecap="round" />
        </svg>
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="text-base font-semibold tracking-tight text-[#111A15] dark:text-emerald-50">
            BoardVerse <span className="text-[#0F5132] dark:text-emerald-400">AI</span>
          </div>
          <div className="text-[11px] font-medium text-[#526058] dark:text-emerald-200/70">
            Visual Lecture Notes
          </div>
        </div>
      )}
    </div>
  );
}
