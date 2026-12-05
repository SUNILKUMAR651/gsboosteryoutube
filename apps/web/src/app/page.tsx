"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FileText,
  Layers,
  Lock,
  Moon,
  PenTool,
  ShieldCheck,
  Sparkles,
  Sun,
  Video,
} from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import { MathText } from "@/components/MathText";
import { useTheme } from "@/components/ThemeProvider";
import { API_BASE } from "@/lib/api";

interface PlanItem {
  id: string;
  code: string;
  name: string;
  description: string;
  price_inr: number;
  billing_cycle: string;
  monthly_credits: number;
  max_video_minutes: number;
  features: string[];
}

const DEMO_MODES = {
  board_exact: {
    label: "Mode A · Board Exact (Default)",
    badge: "Flagship · Maximum Source Fidelity",
    desc: "Extracts strictly what the teacher wrote on the board in chronological order—no summaries, no skipped algebra steps, no invented solutions.",
    blocks: [
      { type: "Question [00:12]", text: "Solve for x:  2x + 5 = 15", latex: "2x + 5 = 15" },
      { type: "Step 1 [00:21]", text: "2x = 15 − 5", latex: "2x = 15 - 5" },
      { type: "Step 2 [00:29]", text: "2x = 10", latex: "2x = 10" },
      { type: "Step 3 [00:36]", text: "x = 10/2", latex: "x = \\frac{10}{2}" },
      { type: "Step 4 [00:44]", text: "x = 5   (नोट: दोनों पक्षों से 5 घटाया)", latex: "x = 5" },
    ],
  },
  smart_board_notes: {
    label: "Mode B · Smart Board Notes",
    badge: "Structured Headings & LaTeX",
    desc: "Organizes every visible board equation, Hindi/English note, and theorem under clean academic headings while keeping 100% of original steps.",
    blocks: [
      { type: "Section Heading", text: "Linear Equations in One Variable — Worked Example", latex: null },
      { type: "Problem Statement", text: "Find the value of x satisfying 2x + 5 = 15", latex: "2x + 5 = 15" },
      { type: "Derivation", text: "2x = 15 - 5  ->  2x = 10  ->  x = 10/2 = 5", latex: "2x = 15 - 5 \\implies 2x = 10 \\implies x = \\frac{10}{2} = 5" },
    ],
  },
  complete_lecture: {
    label: "Mode C · Complete Lecture",
    badge: "Board + Spoken Audio Separation",
    desc: "Combines visible board steps with Whisper spoken explanations, explicitly labeling board content vs spoken remarks.",
    blocks: [
      { type: "Board [00:12]", text: "2x + 5 = 15", latex: "2x + 5 = 15" },
      { type: "Spoken [00:18]", text: "[Spoken Explanation] Move constant +5 to the right-hand side so its sign flips.", latex: null },
      { type: "Board [00:29]", text: "2x = 10  ⇒  x = 10/2  ⇒  x = 5", latex: "2x = 10 \\Rightarrow x = \\frac{10}{2} \\Rightarrow x = 5" },
    ],
  },
  original_board_snapshots: {
    label: "Mode D · Original Board Snapshots",
    badge: "Deduplicated Visual Frames",
    desc: "Compiles high-contrast, glare-reduced, perspective-rectified board snapshots in chronological order with source timestamps.",
    blocks: [
      { type: "Snapshot #1 [00:14]", text: "Captured right before teacher cleared top-left corner", latex: null },
      { type: "Snapshot #2 [00:46]", text: "Full 5-step algebraic derivation preserved in teacher handwriting", latex: null },
      { type: "Hybrid Option", text: "Include both original board crops and searchable LaTeX underneath", latex: null },
    ],
  },
};

export default function LandingPage() {
  const { theme, toggleTheme } = useTheme();
  const [activeDemo, setActiveDemo] = useState<keyof typeof DEMO_MODES>("board_exact");
  const [plans, setPlans] = useState<PlanItem[]>([]);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  useEffect(() => {
    fetch(`${API_BASE}/api/v1/plans`)
      .then((r) => (r.ok ? r.json() : []))
      .then((data) => {
        if (Array.isArray(data) && data.length > 0) setPlans(data);
      })
      .catch(() => {});
  }, []);

  const demo = DEMO_MODES[activeDemo];

  const faqs = [
    {
      q: "Does BoardVerse AI rewrite or simplify the teacher's math solution?",
      a: "No. In Board Exact mode (our default), every intermediate step visible on the board is preserved in chronological order. If a teacher writes 5 steps including x = 10/2 before x = 5, all 5 steps stay in your PDF.",
    },
    {
      q: "What happens when the teacher erases the board or blocks it temporarily?",
      a: "Our Temporal Board Reconstruction Engine retains frames right before erasure and detects teacher occlusion across adjacent frames, recovering obstructed regions from verified neighboring frames without fabricating hidden text.",
    },
    {
      q: "Does it support Hindi, Devanagari, and mixed Hinglish lectures?",
      a: "Yes. BoardVerse AI automatically detects Devanagari, English, and mixed Hinglish writing, preserves the original script, and embeds Hindi-capable fonts inside generated PDFs.",
    },
    {
      q: "How are YouTube lectures handled?",
      a: "YouTube URLs, Shorts, and Playlists are validated using official YouTube metadata APIs. To respect platform rules and DRM restrictions, direct third-party stream ripping is never bypassed—when direct media isn't available, you can upload your authorized lecture file directly.",
    },
  ];

  return (
    <div className="min-h-screen bg-[#FAF9F5] text-[#111A15] dark:bg-[#0B120F] dark:text-emerald-50">
      {/* Top Navbar */}
      <header className="sticky top-0 z-40 border-b border-[#E4E0D8]/80 bg-[#FAF9F5]/90 backdrop-blur-md dark:border-[#22382E] dark:bg-[#0B120F]/90">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          <Link href="/" className="focus:outline-none">
            <BrandLogo />
          </Link>
          <nav className="hidden items-center gap-7 text-sm font-medium text-[#526058] md:flex dark:text-emerald-100/75">
            <a href="#features" className="transition hover:text-[#0F5132] dark:hover:text-emerald-300">
              Features
            </a>
            <a href="#how-it-works" className="transition hover:text-[#0F5132] dark:hover:text-emerald-300">
              How it works
            </a>
            <a href="#pricing" className="transition hover:text-[#0F5132] dark:hover:text-emerald-300">
              Pricing
            </a>
            <a href="#faq" className="transition hover:text-[#0F5132] dark:hover:text-emerald-300">
              FAQ
            </a>
          </nav>
          <div className="flex items-center gap-2.5">
            <button
              onClick={toggleTheme}
              aria-label="Toggle theme"
              className="rounded-xl border border-[#E4E0D8] bg-white p-2 text-[#526058] transition hover:bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#111C17] dark:text-emerald-200 dark:hover:bg-[#17261F]"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <Link
              href="/auth"
              className="rounded-xl px-3.5 py-2 text-sm font-medium text-[#111A15] transition hover:bg-[#F2EFE9] dark:text-emerald-100 dark:hover:bg-[#17261F]"
            >
              Sign in
            </Link>
            <Link
              href="/workspace"
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#0F5132] px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-[#0B3D26] dark:bg-emerald-500 dark:text-emerald-950 dark:hover:bg-emerald-400"
            >
              Get started
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="mx-auto max-w-7xl px-4 pb-16 pt-14 sm:px-6 lg:px-8 lg:pt-20">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
          className="mx-auto max-w-4xl text-center"
        >
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-[#D1FAE5]/70 px-3.5 py-1 text-xs font-semibold text-[#0F5132] dark:border-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300">
            <Sparkles className="h-3.5 w-3.5" />
            Visual Board Extraction Engine · Not a Transcript Summarizer
          </div>
          <h1 className="text-4xl font-bold tracking-tight text-[#111A15] sm:text-5xl lg:text-6xl dark:text-emerald-50">
            Every Lecture. Every Step.{" "}
            <span className="text-[#0F5132] dark:text-emerald-400">Perfectly Preserved.</span>
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-[#526058] sm:text-lg dark:text-emerald-100/75">
            Convert digital board, blackboard, and handwritten video lectures into accurate, beautifully organized PDF
            notes with advanced visual AI.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3.5">
            <Link
              href="/workspace"
              className="inline-flex items-center gap-2 rounded-2xl bg-[#0F5132] px-6 py-3.5 text-base font-semibold text-white shadow-md transition hover:bg-[#0B3D26] dark:bg-emerald-500 dark:text-emerald-950 dark:hover:bg-emerald-400"
            >
              Generate Your First Notes
              <ArrowRight className="h-4 w-4" />
            </Link>
            <a
              href="#demo"
              className="inline-flex items-center gap-2 rounded-2xl border border-[#E4E0D8] bg-white px-5 py-3.5 text-sm font-semibold text-[#111A15] transition hover:bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#111C17] dark:text-emerald-50 dark:hover:bg-[#17261F]"
            >
              Explore Interactive Board Demo
            </a>
          </div>
        </motion.div>

        {/* Interactive Board-to-PDF Demonstration */}
        <div
          id="demo"
          className="mt-14 rounded-3xl border border-[#E4E0D8] bg-white p-5 shadow-sm sm:p-8 dark:border-[#22382E] dark:bg-[#111C17]"
        >
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E4E0D8] pb-4 dark:border-[#22382E]">
            <div>
              <h2 className="text-lg font-semibold">Interactive Board-to-Notes Extraction Preview</h2>
              <p className="text-xs text-[#526058] dark:text-emerald-100/70">
                Sample demonstration illustrating how all 4 extraction modes preserve board chronology and mathematical steps.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {(Object.keys(DEMO_MODES) as Array<keyof typeof DEMO_MODES>).map((modeKey) => (
                <button
                  key={modeKey}
                  onClick={() => setActiveDemo(modeKey)}
                  className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                    activeDemo === modeKey
                      ? "bg-[#0F5132] text-white dark:bg-emerald-500 dark:text-emerald-950"
                      : "border border-[#E4E0D8] bg-[#FAF9F5] text-[#526058] hover:bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#17261F] dark:text-emerald-100/80"
                  }`}
                >
                  {DEMO_MODES[modeKey].label.split("·")[0].trim()}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            {/* Simulated Source Chalkboard / Smartboard Frame */}
            <div className="rounded-2xl border border-[#22382E] bg-[#132A1E] p-6 text-emerald-50 shadow-inner">
              <div className="mb-4 flex items-center justify-between text-xs text-emerald-300/80">
                <span className="inline-flex items-center gap-1.5 font-mono">
                  <Video className="h-3.5 w-3.5" /> Source Board Frame · 00:44 · Rectified ROI
                </span>
                <span className="rounded-full bg-emerald-900/90 px-2.5 py-0.5 text-[11px] font-medium text-emerald-200">
                  Original Handwriting
                </span>
              </div>
              <div className="space-y-3 font-mono text-sm leading-relaxed">
                <p className="text-emerald-200">Q. Solve for x: 2x + 5 = 15</p>
                <p className="pl-3 text-white/95">2x = 15 − 5</p>
                <p className="pl-3 text-white/95">2x = 10</p>
                <p className="pl-3 text-white/95">x = 10 / 2</p>
                <p className="pl-3 font-semibold text-emerald-300">
                  x = 5 <span className="font-devanagari text-xs font-normal text-amber-200">(नोट: दोनों पक्षों से 5 घटाया)</span>
                </p>
                <div className="mt-4 rounded-xl border border-emerald-700/60 bg-emerald-950/60 p-3 text-xs text-emerald-200/80">
                  [00:31] Temporal Event: Teacher temporarily stood near left margin → Occluded region recovered from frame 00:29.
                </div>
              </div>
            </div>

            {/* Generated Structured PDF Preview */}
            <div className="rounded-2xl border border-[#E4E0D8] bg-[#FAF9F5] p-6 dark:border-[#22382E] dark:bg-[#0B120F]">
              <div className="mb-3 flex items-center justify-between">
                <span className="text-xs font-semibold text-[#0F5132] dark:text-emerald-400">{demo.label}</span>
                <span className="rounded-full bg-[#D1FAE5] px-2.5 py-0.5 text-[11px] font-medium text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300">
                  {demo.badge}
                </span>
              </div>
              <p className="mb-4 text-xs text-[#526058] dark:text-emerald-100/70">{demo.desc}</p>
              <div className="space-y-2.5">
                {demo.blocks.map((blk, i) => (
                  <div
                    key={i}
                    className="rounded-xl border border-[#E4E0D8] bg-white px-4 py-2.5 dark:border-[#22382E] dark:bg-[#111C17]"
                  >
                    <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#0F5132] dark:text-emerald-400">
                      {blk.type}
                    </div>
                    {blk.latex ? (
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <MathText latex={blk.latex} fallbackText={blk.text} className="text-sm font-medium" />
                        <span className="font-devanagari text-xs text-[#526058] dark:text-emerald-200/70">{blk.text}</span>
                      </div>
                    ) : (
                      <div className="font-devanagari text-sm">{blk.text}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Features & Supported Teaching Environments */}
      <section id="features" className="border-t border-[#E4E0D8] bg-white py-16 dark:border-[#22382E] dark:bg-[#111C17]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">Engineered for Real Classroom Boards</h2>
            <p className="mt-2 text-sm text-[#526058] dark:text-emerald-100/75">
              Built for digital smart boards, traditional blackboards, whiteboards, tablet handwriting, engineering derivations, and competitive exam classes.
            </p>
          </div>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {[
              {
                icon: Layers,
                title: "Temporal Board Reconstruction",
                body: "Tracks TEXT_ADDED, TEXT_ERASED, BOARD_CLEARED, SLIDE_CHANGED, and CORRECTION_DETECTED events so erased math steps remain preserved.",
              },
              {
                icon: PenTool,
                title: "Exact Step-by-Step Math LaTeX",
                body: "Converts fractions, roots, matrices, integrals, and physics/chemistry equations into KaTeX while never replacing the teacher's method.",
              },
              {
                icon: ShieldCheck,
                title: "Occlusion Recovery & Quality Gate",
                body: "Recovers regions blocked by the teacher from adjacent clear frames and flags genuinely unreadable writing as [UNCLEAR] with source timestamps.",
              },
              {
                icon: BookOpen,
                title: "Hindi, English & Mixed Script",
                body: "Preserves Devanagari, Hinglish, and English together without forced translation, embedding proper Hindi typography in final PDFs.",
              },
              {
                icon: FileText,
                title: "Split-Screen TipTap Verification",
                body: "Click any extracted block to jump straight to its source video timestamp and board crop, edit inline, or re-extract a single region.",
              },
              {
                icon: Lock,
                title: "Privacy & Rights Compliance",
                body: "No silent scraping or DRM bypass. Encrypted storage, short-lived signed export URLs, and full user content deletion controls.",
              },
            ].map((item) => (
              <div
                key={item.title}
                className="rounded-2xl border border-[#E4E0D8] bg-[#FAF9F5] p-6 dark:border-[#22382E] dark:bg-[#0B120F]"
              >
                <div className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#D1FAE5] text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-400">
                  <item.icon className="h-5 w-5" />
                </div>
                <h3 className="text-base font-semibold">{item.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-[#526058] dark:text-emerald-100/70">{item.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section id="how-it-works" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8">
        <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">How BoardVerse AI Works</h2>
        <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ["01", "Authorized Input", "Upload MP4/MKV/WebM/MOV lectures, link authorized cloud media, or validate YouTube metadata."],
            ["02", "Adaptive Vision Pipeline", "Detects board bounds, rectifies perspective, suppresses glare, and captures frames right before erasure."],
            ["03", "Temporal Reconstruction", "Matches spatial regions across time, extracts Hindi/English/LaTeX/diagrams, and records every event."],
            ["04", "Verify & Export PDF", "Inspect side-by-side against source frames in TipTap, then render searchable KaTeX + Hindi PDFs."],
          ].map(([num, title, desc]) => (
            <div
              key={num}
              className="rounded-2xl border border-[#E4E0D8] bg-white p-6 dark:border-[#22382E] dark:bg-[#111C17]"
            >
              <span className="font-mono text-xs font-bold text-[#10B981]">{num}</span>
              <h3 className="mt-2 text-base font-semibold">{title}</h3>
              <p className="mt-1.5 text-sm text-[#526058] dark:text-emerald-100/70">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Database-Driven Pricing */}
      <section id="pricing" className="border-t border-[#E4E0D8] bg-white py-16 dark:border-[#22382E] dark:bg-[#111C17]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">Transparent Credit-Based Plans</h2>
            <p className="mt-2 text-sm text-[#526058] dark:text-emerald-100/75">
              Pricing plans are managed dynamically with duration-based credit estimates shown before every lecture run.
            </p>
          </div>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
            {(plans.length > 0
              ? plans
              : [
                  {
                    id: "free",
                    code: "free",
                    name: "Free",
                    description: "Short lectures & preview exports.",
                    price_inr: 0,
                    billing_cycle: "monthly",
                    monthly_credits: 60,
                    max_video_minutes: 15,
                    features: ["60 credits / month", "Board Exact mode", "Split-screen verifier"],
                  },
                  {
                    id: "single_pdf",
                    code: "single_pdf",
                    name: "Single PDF Pass",
                    description: "Pay per document unlock.",
                    price_inr: 49,
                    billing_cycle: "one_time",
                    monthly_credits: 30,
                    max_video_minutes: 90,
                    features: ["Full PDF + DOCX export", "30 bonus credits", "Up to 90 min video"],
                  },
                  {
                    id: "student",
                    code: "student",
                    name: "Student",
                    description: "For JEE, NEET, GATE & university.",
                    price_inr: 299,
                    billing_cycle: "monthly",
                    monthly_credits: 500,
                    max_video_minutes: 180,
                    features: ["500 credits / month", "All 4 extraction modes", "Unlimited exports"],
                  },
                  {
                    id: "pro",
                    code: "pro",
                    name: "Pro",
                    description: "High-capacity multi-hour extraction.",
                    price_inr: 799,
                    billing_cycle: "monthly",
                    monthly_credits: 1800,
                    max_video_minutes: 360,
                    features: ["1,800 credits / month", "Priority Vision AI", "Region re-extract"],
                  },
                  {
                    id: "institute",
                    code: "institute",
                    name: "Institute",
                    description: "Teams & coaching batches.",
                    price_inr: 2999,
                    billing_cycle: "monthly",
                    monthly_credits: 10000,
                    max_video_minutes: 600,
                    features: ["10,000 credits / month", "Team folders", "Audit logs & SLA"],
                  },
                ]
            ).map((plan) => (
              <div
                key={plan.code}
                className={`flex flex-col justify-between rounded-2xl border p-5 ${
                  plan.code === "student"
                    ? "border-[#0F5132] bg-[#FAF9F5] shadow-md dark:border-emerald-500 dark:bg-[#0B120F]"
                    : "border-[#E4E0D8] bg-[#FAF9F5] dark:border-[#22382E] dark:bg-[#0B120F]"
                }`}
              >
                <div>
                  <div className="text-sm font-semibold text-[#0F5132] dark:text-emerald-400">{plan.name}</div>
                  <div className="mt-2 flex items-baseline gap-1">
                    <span className="text-2xl font-bold">₹{plan.price_inr}</span>
                    <span className="text-xs text-[#526058] dark:text-emerald-100/60">
                      /{plan.billing_cycle === "one_time" ? "doc" : "mo"}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-[#526058] dark:text-emerald-100/70">{plan.description}</p>
                  <ul className="mt-4 space-y-2 text-xs">
                    {plan.features.map((feat) => (
                      <li key={feat} className="flex items-start gap-2">
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#10B981]" />
                        <span>{feat}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <Link
                  href="/workspace?tab=subscription"
                  className="mt-6 block rounded-xl bg-[#0F5132] py-2 text-center text-xs font-semibold text-white transition hover:bg-[#0B3D26] dark:bg-emerald-500 dark:text-emerald-950"
                >
                  Choose {plan.name}
                </Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section id="faq" className="mx-auto max-w-4xl px-4 py-16 sm:px-6 lg:px-8">
        <h2 className="text-center text-2xl font-bold tracking-tight sm:text-3xl">Frequently Asked Questions</h2>
        <div className="mt-8 space-y-3">
          {faqs.map((item, idx) => (
            <div
              key={idx}
              className="rounded-2xl border border-[#E4E0D8] bg-white p-5 dark:border-[#22382E] dark:bg-[#111C17]"
            >
              <button
                onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                className="flex w-full items-center justify-between text-left text-sm font-semibold"
              >
                <span>{item.q}</span>
                <span className="text-[#0F5132] dark:text-emerald-400">{openFaq === idx ? "−" : "+"}</span>
              </button>
              {openFaq === idx && (
                <p className="mt-2.5 text-sm leading-relaxed text-[#526058] dark:text-emerald-100/75">{item.a}</p>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-[#E4E0D8] bg-[#F2EFE9]/60 py-10 text-xs text-[#526058] dark:border-[#22382E] dark:bg-[#0B120F] dark:text-emerald-100/65">
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-6 px-4 sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <div>
            <BrandLogo />
            <p className="mt-2">Every Lecture. Every Step. Perfectly Preserved.</p>
          </div>
          <div className="flex flex-wrap gap-6 font-medium">
            <Link href="/legal#privacy" className="hover:text-[#0F5132] dark:hover:text-emerald-300">
              Privacy Policy
            </Link>
            <Link href="/legal#terms" className="hover:text-[#0F5132] dark:hover:text-emerald-300">
              Terms of Service
            </Link>
            <Link href="/workspace?tab=support" className="hover:text-[#0F5132] dark:hover:text-emerald-300">
              Contact Support
            </Link>
            <Link href="/admin" className="hover:text-[#0F5132] dark:hover:text-emerald-300">
              Admin Console
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
