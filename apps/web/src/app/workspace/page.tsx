"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  CreditCard,
  Download,
  FileText,
  Folder,
  FolderPlus,
  HelpCircle,
  History,
  Home,
  LayoutDashboard,
  Link2,
  Loader2,
  LogOut,
  Moon,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Settings,
  Share2,
  ShieldCheck,
  Sparkles,
  Star,
  Sun,
  Trash2,
  UploadCloud,
  User as UserIcon,
  Youtube,
} from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import { MathText } from "@/components/MathText";
import { useTheme } from "@/components/ThemeProvider";
import { API_BASE, apiRequest, getAuthToken, setAuthToken } from "@/lib/api";

type NavSection =
  | "new_lecture"
  | "dashboard"
  | "my_notes"
  | "recent"
  | "projects"
  | "folders"
  | "favorites"
  | "history"
  | "shared"
  | "downloads"
  | "trash"
  | "subscription"
  | "settings"
  | "support";

const PIPELINE_STAGES = [
  "Validating lecture.",
  "Preparing video.",
  "Detecting teaching board.",
  "Extracting important frames.",
  "Recognizing handwritten content.",
  "Reconstructing mathematical steps.",
  "Extracting diagrams.",
  "Verifying source content.",
  "Organizing notes.",
  "Generating PDF.",
];

function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

export default function WorkspacePage() {
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();

  const [user, setUser] = useState<any>(null);
  const [loadingUser, setLoadingUser] = useState(true);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [contextOpen, setContextOpen] = useState(true);
  const [activeNav, setActiveNav] = useState<NavSection>("new_lecture");

  const [lectures, setLectures] = useState<any[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedLecture, setSelectedLecture] = useState<any>(null);
  const [projects, setProjects] = useState<any[]>([]);
  const [folders, setFolders] = useState<any[]>([]);
  const [exportsList, setExportsList] = useState<any[]>([]);
  const [usageStats, setUsageStats] = useState<any>(null);
  const [plans, setPlans] = useState<any[]>([]);
  const [tickets, setTickets] = useState<any[]>([]);

  // New Lecture Form State
  const [sourceTab, setSourceTab] = useState<"upload" | "youtube" | "cloud">("upload");
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [cloudUrl, setCloudUrl] = useState("");
  const [validationInfo, setValidationInfo] = useState<any>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("Mathematics");
  const [language, setLanguage] = useState("auto");
  const [extractionMode, setExtractionMode] = useState("board_exact");
  const [pdfTemplate, setPdfTemplate] = useState("academic_notes");
  const [qualityPreset, setQualityPreset] = useState("balanced");
  const [rightsConfirmed, setRightsConfirmed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Active SSE Job Telemetry
  const [activeJob, setActiveJob] = useState<any>(null);
  const [partialBlocks, setPartialBlocks] = useState<any[]>([]);

  // Forms for projects/folders/support/profile
  const [newProjectName, setNewProjectName] = useState("");
  const [newFolderName, setNewFolderName] = useState("");
  const [ticketSubject, setTicketSubject] = useState("");
  const [ticketMessage, setTicketMessage] = useState("");
  const [profileName, setProfileName] = useState("");
  const [billingMessage, setBillingMessage] = useState<string | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    try {
      const [me, lecRes, projRes, foldRes, expRes, useRes, planRes, tickRes] = await Promise.all([
        apiRequest("/api/v1/auth/me"),
        apiRequest(`/api/v1/lectures?trashed=false${searchQuery ? `&q=${encodeURIComponent(searchQuery)}` : ""}`),
        apiRequest("/api/v1/workspace/projects"),
        apiRequest("/api/v1/workspace/folders"),
        apiRequest("/api/v1/workspace/exports"),
        apiRequest("/api/v1/users/me/usage"),
        apiRequest("/api/v1/plans"),
        apiRequest("/api/v1/workspace/tickets"),
      ]);
      setUser(me);
      setProfileName(me.full_name || "");
      setLectures(lecRes.items || []);
      setProjects(projRes || []);
      setFolders(foldRes || []);
      setExportsList(expRes || []);
      setUsageStats(useRes || null);
      setPlans(planRes || []);
      setTickets(tickRes || []);
    } catch {
      setAuthToken(null);
      router.push("/auth");
    } finally {
      setLoadingUser(false);
    }
  }, [router, searchQuery]);

  useEffect(() => {
    if (!getAuthToken()) {
      router.push("/auth");
      return;
    }
    loadWorkspaceData();
  }, [loadWorkspaceData, router]);

  // Load Trash list separately when Trash tab is active
  const [trashedLectures, setTrashedLectures] = useState<any[]>([]);
  useEffect(() => {
    if (activeNav === "trash" && getAuthToken()) {
      apiRequest("/api/v1/lectures?trashed=true")
        .then((r) => setTrashedLectures(r.items || []))
        .catch(() => {});
    }
  }, [activeNav]);

  // Subscribe to Server-Sent Events + fallback polling when a job is active
  useEffect(() => {
    if (!activeJob?.id) return;
    if (["completed", "failed", "cancelled"].includes(activeJob.status)) return;

    const jobId = activeJob.id;
    const lectureId = activeJob.lecture_id;
    const token = getAuthToken();
    const es = new EventSource(`${API_BASE}/api/v1/jobs/${jobId}/events?token=${encodeURIComponent(token || "")}`);
    let stopped = false;

    const handleSnapshot = async (data: any) => {
      if (stopped) return;
      setActiveJob(data);
      try {
        const detail = await apiRequest(`/api/v1/jobs/${jobId}`);
        if (!stopped) {
          setActiveJob(detail);
          setPartialBlocks(detail.partial_blocks || []);
        }
        if (detail.status === "completed") {
          stopped = true;
          es.close();
          loadWorkspaceData();
          if (detail.lecture_id || lectureId) {
            const fullLec = await apiRequest(`/api/v1/lectures/${detail.lecture_id || lectureId}`);
            setSelectedLecture(fullLec);
          }
        } else if (detail.status === "failed" || detail.status === "cancelled") {
          stopped = true;
          es.close();
          loadWorkspaceData();
        }
      } catch {
        // ignore transient polling errors
      }
    };

    const onProgress = (evt: MessageEvent) => {
      try {
        handleSnapshot(JSON.parse(evt.data));
      } catch {
        // ignore malformed stream frame
      }
    };

    es.addEventListener("progress", onProgress);
    es.addEventListener("done", onProgress);
    es.onerror = () => {
      es.close();
    };

    const pollTimer = setInterval(() => {
      if (!stopped) {
        apiRequest(`/api/v1/jobs/${jobId}`)
          .then((detail) => handleSnapshot(detail))
          .catch(() => {});
      }
    }, 1500);

    return () => {
      stopped = true;
      clearInterval(pollTimer);
      es.close();
    };
  }, [activeJob?.id, loadWorkspaceData]);

  const handleValidateUrl = async () => {
    setFormError(null);
    try {
      const targetUrl = sourceTab === "youtube" ? youtubeUrl : cloudUrl;
      const srcType = sourceTab === "youtube" ? "youtube_video" : "cloud_url";
      const res = await apiRequest("/api/v1/lectures/validate", {
        method: "POST",
        body: JSON.stringify({ source_type: srcType, url: targetUrl, rights_confirmed: rightsConfirmed }),
      });
      setValidationInfo(res);
      if (res.title && !title) setTitle(res.title);
    } catch (err: any) {
      setFormError(err.message || "Validation failed.");
    }
  };

  const handleFileChosen = async (file: File) => {
    setSelectedFile(file);
    setFormError(null);
    if (!title) setTitle(file.name.replace(/\.[^/.]+$/, ""));
    try {
      const res = await apiRequest("/api/v1/lectures/validate", {
        method: "POST",
        body: JSON.stringify({
          source_type: "local_upload",
          file_name: file.name,
          file_size_bytes: file.size,
          rights_confirmed: rightsConfirmed,
        }),
      });
      setValidationInfo(res);
    } catch (err: any) {
      setFormError(err.message);
    }
  };

  const handleGenerateNotes = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!rightsConfirmed) {
      setFormError("Please confirm permission/ownership before processing.");
      return;
    }

    setSubmitting(true);
    try {
      let lectureId = "";
      if (selectedFile) {
        const form = new FormData();
        form.append("file", selectedFile);
        form.append("rights_confirmed", "true");
        form.append("title", title || selectedFile.name);
        form.append("subject", subject);
        form.append("language", language);
        form.append("extraction_mode", extractionMode);
        form.append("pdf_template", pdfTemplate);
        form.append("quality_preset", qualityPreset);
        const upRes = await apiRequest("/api/v1/uploads", { method: "POST", body: form });
        lectureId = upRes.lecture_id;
      } else {
        const created = await apiRequest("/api/v1/lectures", {
          method: "POST",
          body: JSON.stringify({
            source_type: validationInfo?.source_type || (sourceTab === "youtube" ? "youtube_video" : "cloud_url"),
            source_url: sourceTab === "youtube" ? youtubeUrl : cloudUrl,
            title: title || validationInfo?.title || "Untitled Lecture",
            subject,
            language,
            extraction_mode: extractionMode,
            pdf_template: pdfTemplate,
            quality_preset: qualityPreset,
            rights_confirmed: true,
          }),
        });
        lectureId = created.id;
      }

      const proc = await apiRequest(`/api/v1/lectures/${lectureId}/process`, {
        method: "POST",
        body: JSON.stringify({ extraction_mode: extractionMode, quality_preset: qualityPreset, pdf_template: pdfTemplate }),
      });
      setActiveJob({
        id: proc.job_id,
        lecture_id: lectureId,
        status: proc.status,
        current_stage: proc.current_stage,
        progress_percent: 2,
        extracted_frame_count: 0,
        detected_block_count: 0,
        detected_equation_count: 0,
        completed_chunks: 0,
        total_chunks: 1,
        elapsed_seconds: 0,
      });
      setPartialBlocks([]);
      const lecDetail = await apiRequest(`/api/v1/lectures/${lectureId}`);
      setSelectedLecture(lecDetail);
      await loadWorkspaceData();
    } catch (err: any) {
      setFormError(err.message || "Failed to start processing.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectLecture = async (lectureId: string) => {
    try {
      const detail = await apiRequest(`/api/v1/lectures/${lectureId}`);
      setSelectedLecture(detail);
      setContextOpen(true);
      if (detail.latest_job) {
        const j = await apiRequest(`/api/v1/jobs/${detail.latest_job.id}`);
        setActiveJob(j);
        setPartialBlocks(j.partial_blocks || []);
      }
    } catch (err: any) {
      setFormError(err.message);
    }
  };

  const filteredLectures = useMemo(() => {
    if (activeNav === "favorites") return lectures.filter((l) => l.is_favorite);
    return lectures;
  }, [activeNav, lectures]);

  const handlePurchasePlan = async (planCode: string) => {
    setBillingMessage(null);
    try {
      const order = await apiRequest("/api/v1/payments/orders", {
        method: "POST",
        body: JSON.stringify({ plan_code: planCode, idempotency_key: `ord_${planCode}_${Date.now()}` }),
      });
      setBillingMessage(
        `Razorpay ${order.mode.toUpperCase()} order created (${order.razorpay_order_id} · ₹${order.amount_paise / 100}). Complete payment via Razorpay webhook/signature verification.`
      );
    } catch (err: any) {
      setBillingMessage(err.message);
    }
  };

  if (loadingUser) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAF9F5] dark:bg-[#0B120F]">
        <Loader2 className="h-6 w-6 animate-spin text-[#0F5132] dark:text-emerald-400" />
      </div>
    );
  }

  const navItems: Array<{ id: NavSection; label: string; icon: any }> = [
    { id: "new_lecture", label: "New Lecture", icon: Plus },
    { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
    { id: "my_notes", label: "My Notes", icon: FileText },
    { id: "recent", label: "Recent Lectures", icon: Clock },
    { id: "projects", label: "Projects", icon: BookOpen },
    { id: "folders", label: "Subject Folders", icon: Folder },
    { id: "favorites", label: "Favorites", icon: Star },
    { id: "history", label: "Upload History", icon: History },
    { id: "shared", label: "Shared Documents", icon: Share2 },
    { id: "downloads", label: "Downloads", icon: Download },
    { id: "trash", label: "Trash", icon: Trash2 },
    { id: "subscription", label: "Subscription", icon: CreditCard },
    { id: "settings", label: "Settings", icon: Settings },
    { id: "support", label: "Help & Support", icon: HelpCircle },
  ];

  return (
    <div className="flex min-h-screen bg-[#FAF9F5] text-[#111A15] dark:bg-[#0B120F] dark:text-emerald-50">
      {/* LEFT SIDEBAR */}
      <aside
        className={`flex flex-col border-r border-[#E4E0D8] bg-white transition-all duration-200 dark:border-[#22382E] dark:bg-[#111C17] ${
          sidebarCollapsed ? "w-16" : "w-64"
        }`}
      >
        <div className="flex items-center justify-between border-b border-[#E4E0D8] px-3.5 py-3.5 dark:border-[#22382E]">
          <Link href="/">
            <BrandLogo compact={sidebarCollapsed} />
          </Link>
          <button
            onClick={() => setSidebarCollapsed((v) => !v)}
            aria-label="Toggle sidebar"
            className="rounded-lg p-1.5 text-[#526058] hover:bg-[#F2EFE9] dark:text-emerald-200 dark:hover:bg-[#17261F]"
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {!sidebarCollapsed && (
          <div className="p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[#526058]" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search lectures..."
                className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] py-1.5 pl-8 pr-2.5 text-xs outline-none focus:border-[#0F5132] dark:border-[#22382E] dark:bg-[#0B120F]"
              />
            </div>
          </div>
        )}

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-2 py-2">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveNav(item.id)}
                className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-xs font-medium transition ${
                  active
                    ? "bg-[#D1FAE5] text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300"
                    : "text-[#526058] hover:bg-[#F2EFE9] dark:text-emerald-100/75 dark:hover:bg-[#17261F]"
                }`}
                title={item.label}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
          {user && ["administrator", "super_administrator"].includes(user.role) && (
            <Link
              href="/admin"
              className="mt-2 flex items-center gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/60 px-2.5 py-2 text-xs font-semibold text-[#0F5132] dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
            >
              <ShieldCheck className="h-4 w-4 shrink-0" />
              {!sidebarCollapsed && <span>Admin Console</span>}
            </Link>
          )}
        </nav>

        {/* User Profile Footer */}
        <div className="border-t border-[#E4E0D8] p-3 dark:border-[#22382E]">
          {!sidebarCollapsed ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold truncate">{user?.full_name}</span>
                <span className="rounded-full bg-[#D1FAE5] px-2 py-0.5 text-[10px] font-bold text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300">
                  {user?.credit_balance ?? 0} cr
                </span>
              </div>
              <div className="flex items-center justify-between">
                <button
                  onClick={toggleTheme}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] text-[#526058] hover:bg-[#F2EFE9] dark:text-emerald-200 dark:hover:bg-[#17261F]"
                >
                  {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                  Theme
                </button>
                <button
                  onClick={() => {
                    setAuthToken(null);
                    router.push("/auth");
                  }}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/40"
                >
                  <LogOut className="h-3.5 w-3.5" /> Sign out
                </button>
              </div>
            </div>
          ) : (
            <button
              onClick={() => setActiveNav("settings")}
              className="mx-auto flex h-8 w-8 items-center justify-center rounded-lg bg-[#F2EFE9] dark:bg-[#17261F]"
            >
              <UserIcon className="h-4 w-4" />
            </button>
          )}
        </div>
      </aside>

      {/* MAIN WORKSPACE PANEL */}
      <main className="flex-1 overflow-y-auto p-4 sm:p-6 lg:p-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight">
              {navItems.find((n) => n.id === activeNav)?.label || "Workspace"}
            </h1>
            <p className="text-xs text-[#526058] dark:text-emerald-100/70">
              Every Lecture. Every Step. Perfectly Preserved.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setActiveNav("new_lecture")}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#0F5132] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#0B3D26] dark:bg-emerald-500 dark:text-emerald-950"
            >
              <Plus className="h-3.5 w-3.5" /> New Lecture
            </button>
            <button
              onClick={() => setContextOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4E0D8] bg-white px-3 py-2 text-xs font-medium hover:bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#111C17]"
            >
              {contextOpen ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
              Context
            </button>
          </div>
        </div>

        {/* NEW LECTURE VIEW */}
        {activeNav === "new_lecture" && (
          <div className="space-y-6">
            <form
              onSubmit={handleGenerateNotes}
              className="rounded-3xl border border-[#E4E0D8] bg-white p-6 shadow-sm dark:border-[#22382E] dark:bg-[#111C17]"
            >
              <div className="flex flex-wrap gap-2 border-b border-[#E4E0D8] pb-4 dark:border-[#22382E]">
                {[
                  { id: "upload", label: "Upload Video (MP4/MKV/WebM/MOV)", icon: UploadCloud },
                  { id: "youtube", label: "YouTube URL / Shorts / Playlist", icon: Youtube },
                  { id: "cloud", label: "Authorized Cloud URL", icon: Link2 },
                ].map((tab) => {
                  const Icon = tab.icon;
                  return (
                    <button
                      type="button"
                      key={tab.id}
                      onClick={() => {
                        setSourceTab(tab.id as any);
                        setValidationInfo(null);
                      }}
                      className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                        sourceTab === tab.id
                          ? "bg-[#0F5132] text-white dark:bg-emerald-500 dark:text-emerald-950"
                          : "bg-[#F2EFE9] text-[#526058] dark:bg-[#17261F] dark:text-emerald-100/75"
                      }`}
                    >
                      <Icon className="h-4 w-4" />
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              {sourceTab === "upload" && (
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                  }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    const f = e.dataTransfer.files?.[0];
                    if (f) handleFileChosen(f);
                  }}
                  className={`mt-5 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition ${
                    dragOver
                      ? "border-[#10B981] bg-emerald-50/50 dark:bg-emerald-950/30"
                      : "border-[#E4E0D8] bg-[#FAF9F5] dark:border-[#22382E] dark:bg-[#0B120F]"
                  }`}
                >
                  <UploadCloud className="h-9 w-9 text-[#0F5132] dark:text-emerald-400" />
                  <p className="mt-2 text-sm font-semibold">
                    {selectedFile ? selectedFile.name : "Drag and drop your lecture recording here"}
                  </p>
                  <p className="mt-1 text-xs text-[#526058] dark:text-emerald-100/65">
                    Supports MP4, MKV, WebM, MOV · Chunked processing for short to multi-hour lectures
                  </p>
                  <label className="mt-4 cursor-pointer rounded-xl bg-white px-4 py-2 text-xs font-semibold shadow-sm ring-1 ring-[#E4E0D8] hover:bg-[#F2EFE9] dark:bg-[#111C17] dark:ring-[#22382E]">
                    Browse Lecture File
                    <input
                      type="file"
                      accept=".mp4,.mkv,.webm,.mov,video/*"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleFileChosen(f);
                      }}
                    />
                  </label>
                </div>
              )}

              {sourceTab !== "upload" && (
                <div className="mt-5 flex flex-col gap-3 sm:flex-row">
                  <input
                    type="url"
                    value={sourceTab === "youtube" ? youtubeUrl : cloudUrl}
                    onChange={(e) =>
                      sourceTab === "youtube" ? setYoutubeUrl(e.target.value) : setCloudUrl(e.target.value)
                    }
                    placeholder={
                      sourceTab === "youtube"
                        ? "https://www.youtube.com/watch?v=... or /shorts/..."
                        : "https://storage.googleapis.com/.../lecture.mp4"
                    }
                    className="flex-1 rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3.5 py-2.5 text-sm outline-none focus:border-[#0F5132] dark:border-[#22382E] dark:bg-[#0B120F]"
                  />
                  <button
                    type="button"
                    onClick={handleValidateUrl}
                    className="rounded-xl border border-[#0F5132] px-4 py-2.5 text-xs font-semibold text-[#0F5132] hover:bg-emerald-50 dark:border-emerald-500 dark:text-emerald-400"
                  >
                    Inspect Source
                  </button>
                </div>
              )}

              {validationInfo && (
                <div className="mt-4 flex flex-wrap items-center gap-4 rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4 text-xs dark:border-emerald-900 dark:bg-emerald-950/40">
                  {validationInfo.thumbnail_url && (
                    <img
                      src={validationInfo.thumbnail_url}
                      alt="Source preview"
                      className="h-16 w-28 rounded-lg object-cover"
                    />
                  )}
                  <div className="flex-1 space-y-1">
                    <div className="font-semibold">{validationInfo.title || "Validated Source"}</div>
                    <div className="text-[#526058] dark:text-emerald-200/80">
                      {validationInfo.availability_message}
                    </div>
                    <div className="flex flex-wrap gap-3 font-mono text-[11px]">
                      <span>Duration: {fmtDuration(validationInfo.duration_seconds || 0)}</span>
                      <span>Estimated Credits: {validationInfo.estimated_credits}</span>
                      <span>Est. AI Cost: ${validationInfo.estimated_cost_usd}</span>
                    </div>
                    {validationInfo.requires_upload_fallback && (
                      <div className="pt-1 font-medium text-amber-700 dark:text-amber-300">
                        Note: Attach an authorized MP4/MKV/WebM/MOV recording under the Upload tab to extract frames without bypassing platform DRM.
                      </div>
                    )}
                  </div>
                </div>
              )}

              <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-medium">Lecture Title</label>
                  <input
                    type="text"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g. Quadratic Equations — Lecture 04"
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm outline-none focus:border-[#0F5132] dark:border-[#22382E] dark:bg-[#0B120F]"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Extraction Mode</label>
                  <select
                    value={extractionMode}
                    onChange={(e) => setExtractionMode(e.target.value)}
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm outline-none dark:border-[#22382E] dark:bg-[#0B120F]"
                  >
                    <option value="board_exact">Mode A — Board Exact (Default)</option>
                    <option value="smart_board_notes">Mode B — Smart Board Notes</option>
                    <option value="complete_lecture">Mode C — Complete Lecture (Board + Audio)</option>
                    <option value="original_board_snapshots">Mode D — Original Board Snapshots</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Board Language</label>
                  <select
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm outline-none dark:border-[#22382E] dark:bg-[#0B120F]"
                  >
                    <option value="auto">Auto-Detect (Hindi / English / Mixed)</option>
                    <option value="en">English</option>
                    <option value="hi">Hindi (हिन्दी Devanagari)</option>
                    <option value="hi-en">Hinglish (Mixed Hindi + English)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Subject</label>
                  <select
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm outline-none dark:border-[#22382E] dark:bg-[#0B120F]"
                  >
                    <option>Mathematics</option>
                    <option>Physics</option>
                    <option>Chemistry</option>
                    <option>Computer Science</option>
                    <option>Engineering</option>
                    <option>Competitive Exams</option>
                    <option>General</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">PDF Layout Template</label>
                  <select
                    value={pdfTemplate}
                    onChange={(e) => setPdfTemplate(e.target.value)}
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm outline-none dark:border-[#22382E] dark:bg-[#0B120F]"
                  >
                    <option value="academic_notes">Academic Notes (A4)</option>
                    <option value="mathematics_focused">Mathematics-Focused</option>
                    <option value="hybrid_verification">Hybrid Source Verification</option>
                    <option value="compact_revision">Compact Revision (Two-Column)</option>
                    <option value="original_board_snapshots">Original Board Snapshots</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Processing Quality</label>
                  <select
                    value={qualityPreset}
                    onChange={(e) => setQualityPreset(e.target.value)}
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm outline-none dark:border-[#22382E] dark:bg-[#0B120F]"
                  >
                    <option value="fast">Fast (1 credit / min)</option>
                    <option value="balanced">Balanced (2 credits / min)</option>
                    <option value="high_fidelity">High Fidelity Vision (4 credits / min)</option>
                  </select>
                </div>
              </div>

              <label className="mt-5 flex items-start gap-2.5 text-xs text-[#526058] dark:text-emerald-100/75">
                <input
                  type="checkbox"
                  checked={rightsConfirmed}
                  onChange={(e) => setRightsConfirmed(e.target.checked)}
                  className="mt-0.5 rounded border-[#E4E0D8] text-[#0F5132]"
                />
                <span>
                  I confirm that I own or have authorized permission from the creator/institution to process this lecture content for note extraction.
                </span>
              </label>

              {formError && (
                <div className="mt-4 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>{formError}</span>
                </div>
              )}

              <div className="mt-6 flex items-center justify-end gap-3">
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-2 rounded-2xl bg-[#0F5132] px-6 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#0B3D26] disabled:opacity-60 dark:bg-emerald-500 dark:text-emerald-950"
                >
                  {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                  Generate Notes
                </button>
              </div>
            </form>

            {/* REAL-TIME SSE AI PROCESSING CONSOLE */}
            {activeJob && (
              <div className="rounded-3xl border border-[#E4E0D8] bg-white p-6 shadow-sm dark:border-[#22382E] dark:bg-[#111C17]">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold uppercase tracking-wider text-[#0F5132] dark:text-emerald-400">
                      Live Extraction Telemetry · {activeJob.status.toUpperCase()}
                    </div>
                    <h2 className="mt-1 text-base font-bold">{activeJob.current_stage}</h2>
                  </div>
                  <div className="flex items-center gap-2">
                    {["queued", "running"].includes(activeJob.status) && (
                      <button
                        onClick={() => apiRequest(`/api/v1/jobs/${activeJob.id}/cancel`, { method: "POST" })}
                        className="rounded-xl border border-red-300 px-3 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50"
                      >
                        Cancel
                      </button>
                    )}
                    {["failed", "cancelled", "paused"].includes(activeJob.status) && (
                      <>
                        <button
                          onClick={async () => {
                            const r = await apiRequest(`/api/v1/jobs/${activeJob.id}/resume`, { method: "POST" });
                            setActiveJob({ ...activeJob, status: r.status });
                          }}
                          className="inline-flex items-center gap-1 rounded-xl border border-[#0F5132] px-3 py-1.5 text-xs font-semibold text-[#0F5132]"
                        >
                          <Play className="h-3.5 w-3.5" /> Resume
                        </button>
                        <button
                          onClick={async () => {
                            const r = await apiRequest(`/api/v1/jobs/${activeJob.id}/retry`, { method: "POST" });
                            setActiveJob({ ...activeJob, status: r.status, progress_percent: 0 });
                          }}
                          className="inline-flex items-center gap-1 rounded-xl bg-[#0F5132] px-3 py-1.5 text-xs font-semibold text-white"
                        >
                          <RefreshCw className="h-3.5 w-3.5" /> Retry
                        </button>
                      </>
                    )}
                    {activeJob.document_id && activeJob.status === "completed" && (
                      <Link
                        href={`/workspace/documents/${activeJob.document_id}`}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-[#0F5132] px-4 py-2 text-xs font-semibold text-white dark:bg-emerald-500 dark:text-emerald-950"
                      >
                        <FileText className="h-3.5 w-3.5" /> Open Notes & PDF Editor
                      </Link>
                    )}
                  </div>
                </div>

                <div className="mt-4">
                  <div className="mb-1.5 flex justify-between font-mono text-xs">
                    <span>{Math.round(activeJob.progress_percent || 0)}%</span>
                    <span>Elapsed: {activeJob.elapsed_seconds || 0}s</span>
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#F2EFE9] dark:bg-[#17261F]">
                    <div
                      className="h-full rounded-full bg-[#10B981] transition-all duration-300"
                      style={{ width: `${Math.min(100, activeJob.progress_percent || 0)}%` }}
                    />
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
                  <div className="rounded-xl bg-[#FAF9F5] p-3 text-xs dark:bg-[#0B120F]">
                    <div className="text-[#526058]">Duration</div>
                    <div className="mt-0.5 font-mono font-bold">{fmtDuration(activeJob.processed_duration_seconds || 0)}</div>
                  </div>
                  <div className="rounded-xl bg-[#FAF9F5] p-3 text-xs dark:bg-[#0B120F]">
                    <div className="text-[#526058]">Frames</div>
                    <div className="mt-0.5 font-mono font-bold">{activeJob.extracted_frame_count || 0}</div>
                  </div>
                  <div className="rounded-xl bg-[#FAF9F5] p-3 text-xs dark:bg-[#0B120F]">
                    <div className="text-[#526058]">Text Blocks</div>
                    <div className="mt-0.5 font-mono font-bold">{activeJob.detected_block_count || 0}</div>
                  </div>
                  <div className="rounded-xl bg-[#FAF9F5] p-3 text-xs dark:bg-[#0B120F]">
                    <div className="text-[#526058]">Equations</div>
                    <div className="mt-0.5 font-mono font-bold">{activeJob.detected_equation_count || 0}</div>
                  </div>
                  <div className="rounded-xl bg-[#FAF9F5] p-3 text-xs dark:bg-[#0B120F]">
                    <div className="text-[#526058]">Chunks</div>
                    <div className="mt-0.5 font-mono font-bold">
                      {activeJob.completed_chunks || 0}/{activeJob.total_chunks || 1}
                    </div>
                  </div>
                </div>

                <div className="mt-4 grid gap-1.5 sm:grid-cols-2 lg:grid-cols-5">
                  {PIPELINE_STAGES.map((st, idx) => {
                    const activeIdx = PIPELINE_STAGES.indexOf(activeJob.current_stage);
                    const done = activeJob.status === "completed" || (activeIdx > idx && activeIdx !== -1);
                    const current = activeJob.current_stage === st;
                    return (
                      <div
                        key={st}
                        className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[11px] ${
                          done
                            ? "bg-[#D1FAE5]/70 text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300"
                            : current
                            ? "border border-[#10B981] bg-white font-semibold dark:bg-[#0B120F]"
                            : "bg-[#FAF9F5] text-[#526058] dark:bg-[#0B120F]"
                        }`}
                      >
                        <CheckCircle2 className={`h-3 w-3 shrink-0 ${done ? "opacity-100" : "opacity-30"}`} />
                        <span className="truncate">{st}</span>
                      </div>
                    );
                  })}
                </div>

                {partialBlocks.length > 0 && (
                  <div className="mt-5 border-t border-[#E4E0D8] pt-4 dark:border-[#22382E]">
                    <div className="mb-2 text-xs font-semibold">Extracted Board Preview ({partialBlocks.length} blocks)</div>
                    <div className="max-h-56 space-y-2 overflow-y-auto">
                      {partialBlocks.map((b) => (
                        <div key={b.id} className="rounded-xl bg-[#FAF9F5] px-3 py-2 text-xs dark:bg-[#0B120F]">
                          <span className="mr-2 font-mono text-[10px] text-[#0F5132] dark:text-emerald-400">
                            [{fmtDuration(b.timestamp_start)}] {b.block_type}
                          </span>
                          {b.latex ? <MathText latex={b.latex} fallbackText={b.original_text} /> : <span>{b.original_text}</span>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* DASHBOARD / MY NOTES / RECENT / FAVORITES / HISTORY / SHARED */}
        {["dashboard", "my_notes", "recent", "favorites", "history", "shared"].includes(activeNav) && (
          <div className="space-y-5">
            {activeNav === "dashboard" && usageStats && (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  ["Available Credits", `${usageStats.credit_balance}`],
                  ["Lectures Saved", `${usageStats.lecture_count}`],
                  ["PDF Exports", `${usageStats.export_count}`],
                  ["Video Minutes", `${usageStats.video_minutes_processed} min`],
                ].map(([label, val]) => (
                  <div
                    key={label}
                    className="rounded-2xl border border-[#E4E0D8] bg-white p-5 dark:border-[#22382E] dark:bg-[#111C17]"
                  >
                    <div className="text-xs text-[#526058] dark:text-emerald-100/70">{label}</div>
                    <div className="mt-1 text-2xl font-bold text-[#0F5132] dark:text-emerald-400">{val}</div>
                  </div>
                ))}
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {filteredLectures.map((lec) => (
                <div
                  key={lec.id}
                  onClick={() => handleSelectLecture(lec.id)}
                  className="cursor-pointer rounded-2xl border border-[#E4E0D8] bg-white p-5 transition hover:border-[#10B981] dark:border-[#22382E] dark:bg-[#111C17]"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="rounded-full bg-[#D1FAE5] px-2.5 py-0.5 text-[10px] font-semibold text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300">
                        {lec.subject}
                      </span>
                      <h3 className="mt-2 font-semibold line-clamp-1">{lec.title}</h3>
                    </div>
                    <button
                      onClick={async (e) => {
                        e.stopPropagation();
                        await apiRequest(`/api/v1/lectures/${lec.id}`, {
                          method: "PATCH",
                          body: JSON.stringify({ is_favorite: !lec.is_favorite }),
                        });
                        loadWorkspaceData();
                      }}
                      className="text-amber-500"
                      title="Toggle favorite"
                    >
                      <Star className={`h-4 w-4 ${lec.is_favorite ? "fill-amber-400" : ""}`} />
                    </button>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-3 font-mono text-[11px] text-[#526058] dark:text-emerald-100/70">
                    <span>{lec.extraction_mode}</span>
                    <span>{fmtDuration(lec.duration_seconds || 0)}</span>
                    <span className="capitalize">{lec.status}</span>
                  </div>
                  <div className="mt-4 flex items-center justify-between border-t border-[#E4E0D8] pt-3 dark:border-[#22382E]">
                    {lec.document_id ? (
                      <Link
                        href={`/workspace/documents/${lec.document_id}`}
                        onClick={(e) => e.stopPropagation()}
                        className="text-xs font-semibold text-[#0F5132] hover:underline dark:text-emerald-400"
                      >
                        Open Editor & PDF →
                      </Link>
                    ) : (
                      <span className="text-xs text-[#526058]">Not extracted yet</span>
                    )}
                    <button
                      onClick={async (e) => {
                        e.stopPropagation();
                        await apiRequest(`/api/v1/lectures/${lec.id}`, {
                          method: "PATCH",
                          body: JSON.stringify({ is_trashed: true }),
                        });
                        loadWorkspaceData();
                      }}
                      className="text-xs text-[#526058] hover:text-red-600"
                      title="Move to trash"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
              {filteredLectures.length === 0 && (
                <div className="col-span-full rounded-2xl border border-dashed border-[#E4E0D8] p-10 text-center text-sm text-[#526058] dark:border-[#22382E]">
                  No lectures found here yet. Click <strong>New Lecture</strong> to extract your first board video.
                </div>
              )}
            </div>
          </div>
        )}

        {/* PROJECTS & FOLDERS */}
        {(activeNav === "projects" || activeNav === "folders") && (
          <div className="space-y-6">
            <div className="flex gap-3 rounded-2xl border border-[#E4E0D8] bg-white p-4 dark:border-[#22382E] dark:bg-[#111C17]">
              <input
                type="text"
                value={activeNav === "projects" ? newProjectName : newFolderName}
                onChange={(e) =>
                  activeNav === "projects" ? setNewProjectName(e.target.value) : setNewFolderName(e.target.value)
                }
                placeholder={activeNav === "projects" ? "New project name..." : "New subject folder name..."}
                className="flex-1 rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm dark:border-[#22382E] dark:bg-[#0B120F]"
              />
              <button
                onClick={async () => {
                  if (activeNav === "projects" && newProjectName.trim()) {
                    await apiRequest("/api/v1/workspace/projects", {
                      method: "POST",
                      body: JSON.stringify({ name: newProjectName }),
                    });
                    setNewProjectName("");
                  } else if (activeNav === "folders" && newFolderName.trim()) {
                    await apiRequest("/api/v1/workspace/folders", {
                      method: "POST",
                      body: JSON.stringify({ name: newFolderName, subject: "General" }),
                    });
                    setNewFolderName("");
                  }
                  loadWorkspaceData();
                }}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#0F5132] px-4 py-2 text-xs font-semibold text-white"
              >
                <FolderPlus className="h-4 w-4" /> Create
              </button>
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              {(activeNav === "projects" ? projects : folders).map((item) => (
                <div
                  key={item.id}
                  className="rounded-2xl border border-[#E4E0D8] bg-white p-5 dark:border-[#22382E] dark:bg-[#111C17]"
                >
                  <div className="font-semibold">{item.name}</div>
                  <div className="mt-1 text-xs text-[#526058]">{item.subject || item.description || "Workspace collection"}</div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* DOWNLOADS */}
        {activeNav === "downloads" && (
          <div className="space-y-3">
            {exportsList.map((ex) => (
              <div
                key={ex.id}
                className="flex items-center justify-between rounded-2xl border border-[#E4E0D8] bg-white p-4 text-xs dark:border-[#22382E] dark:bg-[#111C17]"
              >
                <div>
                  <div className="font-semibold uppercase">
                    {ex.export_format} · {ex.template_name} ({ex.page_size})
                  </div>
                  <div className="text-[#526058]">
                    {ex.page_count} page(s) · {(ex.file_size_bytes / 1024).toFixed(1)} KB · Downloads: {ex.download_count}
                  </div>
                </div>
                <button
                  onClick={async () => {
                    const token = getAuthToken();
                    const res = await fetch(`${API_BASE}/api/v1/exports/${ex.id}/download`, {
                      headers: { Authorization: `Bearer ${token}` },
                    });
                    const blob = await res.blob();
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = `boardverse_export_${ex.id.slice(0, 6)}.${ex.export_format === "markdown" ? "md" : ex.export_format}`;
                    a.click();
                  }}
                  className="inline-flex items-center gap-1 rounded-xl bg-[#0F5132] px-3 py-1.5 font-semibold text-white"
                >
                  <Download className="h-3.5 w-3.5" /> Download
                </button>
              </div>
            ))}
          </div>
        )}

        {/* TRASH */}
        {activeNav === "trash" && (
          <div className="space-y-3">
            {trashedLectures.map((lec) => (
              <div
                key={lec.id}
                className="flex items-center justify-between rounded-2xl border border-[#E4E0D8] bg-white p-4 text-xs dark:border-[#22382E] dark:bg-[#111C17]"
              >
                <span className="font-semibold">{lec.title}</span>
                <div className="flex gap-2">
                  <button
                    onClick={async () => {
                      await apiRequest(`/api/v1/lectures/${lec.id}`, {
                        method: "PATCH",
                        body: JSON.stringify({ is_trashed: false }),
                      });
                      setTrashedLectures((prev) => prev.filter((x) => x.id !== lec.id));
                      loadWorkspaceData();
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#E4E0D8] px-2.5 py-1"
                  >
                    <RotateCcw className="h-3.5 w-3.5" /> Restore
                  </button>
                  <button
                    onClick={async () => {
                      await apiRequest(`/api/v1/lectures/${lec.id}`, { method: "DELETE" });
                      setTrashedLectures((prev) => prev.filter((x) => x.id !== lec.id));
                    }}
                    className="rounded-lg bg-red-600 px-2.5 py-1 font-semibold text-white"
                  >
                    Delete Forever
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* SUBSCRIPTION */}
        {activeNav === "subscription" && (
          <div className="space-y-5">
            {billingMessage && (
              <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200">
                {billingMessage}
              </div>
            )}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {plans.map((p) => (
                <div
                  key={p.code}
                  className="flex flex-col justify-between rounded-2xl border border-[#E4E0D8] bg-white p-5 dark:border-[#22382E] dark:bg-[#111C17]"
                >
                  <div>
                    <div className="text-sm font-bold text-[#0F5132] dark:text-emerald-400">{p.name}</div>
                    <div className="mt-1 text-2xl font-bold">₹{p.price_inr}</div>
                    <p className="mt-1 text-xs text-[#526058]">{p.description}</p>
                    <div className="mt-3 text-xs font-mono">{p.monthly_credits} credits</div>
                  </div>
                  {p.price_inr > 0 && (
                    <button
                      onClick={() => handlePurchasePlan(p.code)}
                      className="mt-4 rounded-xl bg-[#0F5132] py-2 text-xs font-semibold text-white dark:bg-emerald-500 dark:text-emerald-950"
                    >
                      Upgrade via Razorpay (Test)
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* SETTINGS */}
        {activeNav === "settings" && (
          <div className="max-w-xl space-y-5 rounded-2xl border border-[#E4E0D8] bg-white p-6 dark:border-[#22382E] dark:bg-[#111C17]">
            <div>
              <label className="mb-1 block text-xs font-medium">Display Name</label>
              <input
                type="text"
                value={profileName}
                onChange={(e) => setProfileName(e.target.value)}
                className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm dark:border-[#22382E] dark:bg-[#0B120F]"
              />
            </div>
            <button
              onClick={async () => {
                await apiRequest("/api/v1/auth/profile", {
                  method: "PATCH",
                  body: JSON.stringify({ full_name: profileName }),
                });
                loadWorkspaceData();
              }}
              className="rounded-xl bg-[#0F5132] px-4 py-2 text-xs font-semibold text-white"
            >
              Save Profile
            </button>
            <div className="border-t border-[#E4E0D8] pt-4 dark:border-[#22382E]">
              <button
                onClick={async () => {
                  if (confirm("Delete your account permanently?")) {
                    await apiRequest("/api/v1/auth/account", { method: "DELETE" });
                    setAuthToken(null);
                    router.push("/");
                  }
                }}
                className="rounded-xl border border-red-300 px-4 py-2 text-xs font-semibold text-red-600"
              >
                Delete Account
              </button>
            </div>
          </div>
        )}

        {/* SUPPORT */}
        {activeNav === "support" && (
          <div className="max-w-xl space-y-5">
            <div className="space-y-3 rounded-2xl border border-[#E4E0D8] bg-white p-6 dark:border-[#22382E] dark:bg-[#111C17]">
              <h3 className="text-sm font-semibold">Open a Support Ticket</h3>
              <input
                type="text"
                value={ticketSubject}
                onChange={(e) => setTicketSubject(e.target.value)}
                placeholder="Subject"
                className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm dark:border-[#22382E] dark:bg-[#0B120F]"
              />
              <textarea
                rows={4}
                value={ticketMessage}
                onChange={(e) => setTicketMessage(e.target.value)}
                placeholder="Describe your issue or lecture extraction question..."
                className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-sm dark:border-[#22382E] dark:bg-[#0B120F]"
              />
              <button
                onClick={async () => {
                  await apiRequest("/api/v1/workspace/tickets", {
                    method: "POST",
                    body: JSON.stringify({ subject: ticketSubject, message: ticketMessage }),
                  });
                  setTicketSubject("");
                  setTicketMessage("");
                  loadWorkspaceData();
                }}
                className="rounded-xl bg-[#0F5132] px-4 py-2 text-xs font-semibold text-white"
              >
                Submit Ticket
              </button>
            </div>
            {tickets.map((t) => (
              <div
                key={t.id}
                className="rounded-2xl border border-[#E4E0D8] bg-white p-4 text-xs dark:border-[#22382E] dark:bg-[#111C17]"
              >
                <div className="font-semibold">{t.subject}</div>
                <div className="mt-1 text-[#526058]">Status: {t.status} · Priority: {t.priority}</div>
              </div>
            ))}
          </div>
        )}
      </main>

      {/* RIGHT CONTEXT PANEL */}
      {contextOpen && (
        <aside className="hidden w-80 flex-col border-l border-[#E4E0D8] bg-white p-4 lg:flex dark:border-[#22382E] dark:bg-[#111C17]">
          <div className="flex items-center justify-between border-b border-[#E4E0D8] pb-3 dark:border-[#22382E]">
            <h2 className="text-xs font-bold uppercase tracking-wider text-[#0F5132] dark:text-emerald-400">
              Lecture Context
            </h2>
            <button onClick={() => setContextOpen(false)} className="text-xs text-[#526058]">
              Hide
            </button>
          </div>
          {selectedLecture ? (
            <div className="mt-4 space-y-4 overflow-y-auto text-xs">
              <div>
                <div className="font-semibold">{selectedLecture.title}</div>
                <div className="mt-0.5 text-[#526058]">
                  {selectedLecture.subject} · {selectedLecture.extraction_mode}
                </div>
              </div>
              {selectedLecture.document_id && (
                <Link
                  href={`/workspace/documents/${selectedLecture.document_id}`}
                  className="block rounded-xl bg-[#0F5132] py-2 text-center font-semibold text-white dark:bg-emerald-500 dark:text-emerald-950"
                >
                  Open Verification & PDF Editor
                </Link>
              )}
              <div>
                <div className="mb-1.5 font-semibold">Temporal Board Events ({selectedLecture.events?.length || 0})</div>
                <div className="max-h-72 space-y-1.5 overflow-y-auto">
                  {(selectedLecture.events || []).slice(0, 30).map((ev: any) => (
                    <div key={ev.id} className="rounded-lg bg-[#FAF9F5] p-2 dark:bg-[#0B120F]">
                      <div className="flex justify-between font-mono text-[10px] text-[#0F5132] dark:text-emerald-400">
                        <span>{ev.event_type}</span>
                        <span>{fmtDuration(ev.timestamp_sec)}</span>
                      </div>
                      {ev.recognized_text && <div className="mt-0.5 line-clamp-2">{ev.recognized_text}</div>}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="mt-6 text-xs text-[#526058] dark:text-emerald-100/70">
              Select or process a lecture to view board chapters, detected equations, diagrams, quality warnings, and event timestamps.
            </div>
          )}
        </aside>
      )}
    </div>
  );
}
