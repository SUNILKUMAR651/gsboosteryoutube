"use client";

import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";

export default function LegalPage() {
  return (
    <div className="min-h-screen bg-[#FAF9F5] px-4 py-10 text-[#111A15] dark:bg-[#0B120F] dark:text-emerald-50">
      <div className="mx-auto max-w-3xl space-y-8 rounded-3xl border border-[#E4E0D8] bg-white p-8 dark:border-[#22382E] dark:bg-[#111C17]">
        <div className="flex items-center justify-between">
          <BrandLogo />
          <Link href="/" className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0F5132] dark:text-emerald-400">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Home
          </Link>
        </div>

        <section id="privacy" className="space-y-3">
          <h1 className="text-2xl font-bold">Privacy Policy & Data Protection</h1>
          <p className="text-sm leading-relaxed text-[#526058] dark:text-emerald-100/75">
            BoardVerse AI stores uploaded lecture media, extracted video frames, reconstructed board notes, and generated PDFs
            in private per-account storage. Files are accessible only to the authenticated owner (and explicitly generated
            short-lived signed export URLs or share tokens). You can permanently delete any lecture or your entire account
            at any time from Workspace Settings, which purges stored media and generated exports from disk.
          </p>
        </section>

        <section id="terms" className="space-y-3 border-t border-[#E4E0D8] pt-6 dark:border-[#22382E]">
          <h2 className="text-xl font-bold">Terms of Service & Copyright Compliance</h2>
          <p className="text-sm leading-relaxed text-[#526058] dark:text-emerald-100/75">
            By uploading or linking a lecture video, you confirm that you own the content or hold explicit authorization
            from the instructor or institution to process it for personal or educational note generation. BoardVerse AI
            does not bypass DRM, paywalls, private video access controls, or platform streaming restrictions, and does not
            automatically publish or redistribute extracted lecture materials.
          </p>
        </section>
      </div>
    </div>
  );
}
