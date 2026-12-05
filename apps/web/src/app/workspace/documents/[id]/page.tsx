"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Highlight from "@tiptap/extension-highlight";
import Table from "@tiptap/extension-table";
import TableRow from "@tiptap/extension-table-row";
import TableCell from "@tiptap/extension-table-cell";
import TableHeader from "@tiptap/extension-table-header";
import ImageExtension from "@tiptap/extension-image";
import Placeholder from "@tiptap/extension-placeholder";
import {
  AlertTriangle,
  ArrowLeft,
  Bold,
  Check,
  Code,
  Columns,
  Download,
  Eye,
  FileDown,
  FileText,
  Heading2,
  Highlighter,
  History,
  Italic,
  List,
  Loader2,
  Lock,
  Maximize2,
  Printer,
  Redo,
  RefreshCw,
  Save,
  Search,
  Share2,
  SplitSquareHorizontal,
  Table as TableIcon,
  Undo,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { MathText } from "@/components/MathText";
import { API_BASE, apiRequest, getAuthToken, mediaUrlWithToken } from "@/lib/api";

function fmtTs(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

export default function DocumentEditorPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const docId = params?.id;

  const [doc, setDoc] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<"split" | "editor" | "pdf">("split");
  const [frameVariant, setFrameVariant] = useState<"raw" | "enhanced" | "rectified">("rectified");
  const [activeBlock, setActiveBlock] = useState<any>(null);
  const [editingBlockId, setEditingBlockId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [editLatex, setEditLatex] = useState("");
  const [diagramMode, setDiagramMode] = useState<Record<string, "crop" | "svg">>({});

  const [saveState, setSaveState] = useState<"saved" | "saving" | "dirty">("saved");
  const [findQuery, setFindQuery] = useState("");
  const [replaceQuery, setReplaceQuery] = useState("");
  const [showFindReplace, setShowFindReplace] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // PDF Export Studio State
  const [templateName, setTemplateName] = useState("academic_notes");
  const [pageSize, setPageSize] = useState<"A4" | "A4_landscape" | "Letter">("A4");
  const [layoutStyle, setLayoutStyle] = useState("single_column");
  const [includeSourceImages, setIncludeSourceImages] = useState(false);
  const [includeTimestamps, setIncludeTimestamps] = useState(true);
  const [includeToc, setIncludeToc] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [pdfPreviewUrl, setPdfPreviewUrl] = useState<string | null>(null);
  const [pdfZoom, setPdfZoom] = useState(100);

  const editor = useEditor({
    immediatelyRender: false,
    extensions: [
      StarterKit,
      Highlight,
      Table.configure({ resizable: true }),
      TableRow,
      TableHeader,
      TableCell,
      ImageExtension,
      Placeholder.configure({ placeholder: "Lecture notes content..." }),
    ],
    content: { type: "doc", content: [] },
    onUpdate: () => {
      setSaveState("dirty");
    },
  });

  const loadDocument = useCallback(async () => {
    if (!docId) return;
    try {
      const data = await apiRequest(`/api/v1/documents/${docId}`);
      setDoc(data);
      if (data.blocks?.length && !activeBlock) {
        setActiveBlock(data.blocks[0]);
      }
      if (editor && data.content_json) {
        editor.commands.setContent(data.content_json);
        setSaveState("saved");
      }
    } catch {
      router.push("/workspace");
    } finally {
      setLoading(false);
    }
  }, [docId, editor, router]);

  useEffect(() => {
    if (!getAuthToken()) {
      router.push("/auth");
      return;
    }
    loadDocument();
  }, [loadDocument, router]);

  // Autosave after 2.5s of inactivity when dirty
  useEffect(() => {
    if (saveState !== "dirty" || !editor || !doc || doc.is_locked) return;
    const timer = setTimeout(async () => {
      await handleSaveDocument("Autosave");
    }, 2500);
    return () => clearTimeout(timer);
  }, [saveState, editor, doc]);

  const handleSaveDocument = async (summary = "Manual edit") => {
    if (!editor || !doc) return;
    setSaveState("saving");
    try {
      const jsonContent = editor.getJSON();
      const plain = editor.getText();
      const res = await apiRequest(`/api/v1/documents/${doc.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: doc.title,
          content_json: jsonContent,
          plain_text: plain,
          change_summary: summary,
        }),
      });
      setDoc((prev: any) => ({ ...prev, current_version: res.current_version }));
      setSaveState("saved");
    } catch (err: any) {
      setStatusMsg(err.message);
      setSaveState("dirty");
    }
  };

  const handleVerifyBlockSave = async (blk: any) => {
    if (!doc) return;
    try {
      await apiRequest(`/api/v1/documents/${doc.id}/verify`, {
        method: "POST",
        body: JSON.stringify({
          blocks: [
            {
              block_id: blk.id,
              original_text: editText,
              latex: editLatex || null,
              verification_status: "edited",
            },
          ],
        }),
      });
      setEditingBlockId(null);
      setStatusMsg(`Updated block ${blk.block_id} and recorded verification audit.`);
      await loadDocument();
    } catch (err: any) {
      setStatusMsg(err.message);
    }
  };

  const handleReextractRegion = async (blk: any) => {
    if (!doc) return;
    setStatusMsg(`Re-extracting region for ${blk.block_id}...`);
    try {
      const res = await apiRequest(`/api/v1/documents/${doc.id}/reextract-region`, {
        method: "POST",
        body: JSON.stringify({ block_id: blk.id }),
      });
      setStatusMsg(`Region re-extracted (confidence ${Math.round((res.confidence || 0) * 100)}%).`);
      await loadDocument();
    } catch (err: any) {
      setStatusMsg(err.message);
    }
  };

  const handleExport = async (format: "pdf" | "markdown" | "txt" | "docx" | "json") => {
    if (!doc) return;
    setExporting(true);
    setStatusMsg(null);
    try {
      const res = await apiRequest(`/api/v1/documents/${doc.id}/export`, {
        method: "POST",
        body: JSON.stringify({
          export_format: format,
          template_name: templateName,
          page_size: pageSize,
          layout_style: layoutStyle,
          include_source_images: includeSourceImages,
          include_timestamps: includeTimestamps,
          include_toc: includeToc,
        }),
      });
      const fullDownload = `${API_BASE}${res.download_url}`;
      if (format === "pdf") {
        setPdfPreviewUrl(fullDownload);
        setViewMode("pdf");
        setStatusMsg(
          res.is_preview_only
            ? "Preview PDF generated (locked document — limited pages)."
            : `PDF rendered (${res.page_count} page(s), ${(res.file_size_bytes / 1024).toFixed(1)} KB).`
        );
      } else {
        window.open(fullDownload, "_blank");
      }
    } catch (err: any) {
      setStatusMsg(err.message);
    } finally {
      setExporting(false);
    }
  };

  const handleFindReplace = () => {
    if (!editor || !findQuery) return;
    const htmlStr = editor.getHTML();
    const updated = htmlStr.split(findQuery).join(replaceQuery);
    editor.commands.setContent(updated);
    setSaveState("dirty");
  };

  const outlineItems = useMemo(() => {
    return (doc?.blocks || []).filter((b: any) => ["heading", "question"].includes(b.block_type));
  }, [doc]);

  if (loading || !doc) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAF9F5] dark:bg-[#0B120F]">
        <Loader2 className="h-6 w-6 animate-spin text-[#0F5132]" />
      </div>
    );
  }

  const activeFrameUrl = activeBlock?.source_image_reference
    ? mediaUrlWithToken(`${activeBlock.source_image_reference}?variant=${frameVariant}`)
    : null;

  return (
    <div className="flex min-h-screen flex-col bg-[#FAF9F5] text-[#111A15] dark:bg-[#0B120F] dark:text-emerald-50">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E4E0D8] bg-white px-4 py-3 dark:border-[#22382E] dark:bg-[#111C17]">
        <div className="flex items-center gap-3">
          <Link
            href="/workspace"
            className="inline-flex items-center gap-1 rounded-xl border border-[#E4E0D8] px-2.5 py-1.5 text-xs font-medium hover:bg-[#F2EFE9] dark:border-[#22382E]"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Workspace
          </Link>
          <div>
            <input
              type="text"
              value={doc.title}
              onChange={(e) => {
                setDoc({ ...doc, title: e.target.value });
                setSaveState("dirty");
              }}
              className="bg-transparent text-sm font-bold outline-none focus:underline"
            />
            <div className="flex items-center gap-2 text-[11px] text-[#526058]">
              <span>v{doc.current_version}</span>
              <span>· {doc.extraction_mode}</span>
              <span>· {saveState === "saving" ? "Saving..." : saveState === "dirty" ? "Unsaved changes" : "Saved"}</span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl bg-[#F2EFE9] p-1 text-xs font-semibold dark:bg-[#17261F]">
            <button
              onClick={() => setViewMode("split")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 ${
                viewMode === "split" ? "bg-white text-[#0F5132] shadow-sm dark:bg-[#111C17] dark:text-emerald-400" : ""
              }`}
            >
              <SplitSquareHorizontal className="h-3.5 w-3.5" /> Split Verify
            </button>
            <button
              onClick={() => setViewMode("editor")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 ${
                viewMode === "editor" ? "bg-white text-[#0F5132] shadow-sm dark:bg-[#111C17] dark:text-emerald-400" : ""
              }`}
            >
              <FileText className="h-3.5 w-3.5" /> TipTap Editor
            </button>
            <button
              onClick={() => {
                setViewMode("pdf");
                if (!pdfPreviewUrl) handleExport("pdf");
              }}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 ${
                viewMode === "pdf" ? "bg-white text-[#0F5132] shadow-sm dark:bg-[#111C17] dark:text-emerald-400" : ""
              }`}
            >
              <Eye className="h-3.5 w-3.5" /> PDF Studio
            </button>
          </div>

          <button
            onClick={() => setShowHistory((v) => !v)}
            className="inline-flex items-center gap-1 rounded-xl border border-[#E4E0D8] px-2.5 py-1.5 text-xs font-medium dark:border-[#22382E]"
          >
            <History className="h-3.5 w-3.5" /> History
          </button>
          <button
            onClick={async () => {
              const res = await apiRequest(`/api/v1/documents/${doc.id}/share`, { method: "POST" });
              setStatusMsg(`Share token ready: ${res.share_url}`);
            }}
            className="inline-flex items-center gap-1 rounded-xl border border-[#E4E0D8] px-2.5 py-1.5 text-xs font-medium dark:border-[#22382E]"
          >
            <Share2 className="h-3.5 w-3.5" /> Share
          </button>
          <button
            onClick={() => handleSaveDocument("Manual save")}
            className="inline-flex items-center gap-1 rounded-xl bg-[#0F5132] px-3 py-1.5 text-xs font-semibold text-white dark:bg-emerald-500 dark:text-emerald-950"
          >
            <Save className="h-3.5 w-3.5" /> Save
          </button>
          <button
            onClick={() => handleExport("pdf")}
            disabled={exporting}
            className="inline-flex items-center gap-1 rounded-xl bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
          >
            {exporting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileDown className="h-3.5 w-3.5" />}
            Generate PDF
          </button>
        </div>
      </header>

      {statusMsg && (
        <div className="border-b border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-200">
          {statusMsg}
        </div>
      )}

      {doc.is_locked && (
        <div className="flex items-center justify-between border-b border-amber-300 bg-amber-50 px-4 py-2 text-xs text-amber-900">
          <span className="inline-flex items-center gap-1.5 font-semibold">
            <Lock className="h-3.5 w-3.5" /> Preview Mode — Showing {doc.blocks?.length} of {doc.total_blocks_count} extracted blocks.
          </span>
          <Link href="/workspace?tab=subscription" className="font-bold underline">
            Unlock Full Document
          </Link>
        </div>
      )}

      {/* SPLIT-SCREEN VERIFICATION MODE */}
      {viewMode === "split" && (
        <div className="grid flex-1 gap-4 p-4 lg:grid-cols-12">
          {/* Left Panel: Original Board Image & Quality Metrics */}
          <div className="flex flex-col rounded-2xl border border-[#E4E0D8] bg-white p-4 lg:col-span-5 dark:border-[#22382E] dark:bg-[#111C17]">
            <div className="mb-3 flex items-center justify-between">
              <div className="text-xs font-semibold">
                Source Frame · {activeBlock ? fmtTs(activeBlock.timestamp_start) : "00:00"}
              </div>
              <div className="flex gap-1 text-[11px]">
                {(["raw", "rectified", "enhanced"] as const).map((v) => (
                  <button
                    key={v}
                    onClick={() => setFrameVariant(v)}
                    className={`rounded-lg px-2 py-1 capitalize ${
                      frameVariant === v
                        ? "bg-[#0F5132] text-white dark:bg-emerald-500 dark:text-emerald-950"
                        : "bg-[#F2EFE9] dark:bg-[#17261F]"
                    }`}
                  >
                    {v}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-1 items-center justify-center overflow-hidden rounded-xl border border-[#E4E0D8] bg-[#0B120F] p-2 dark:border-[#22382E]">
              {activeFrameUrl ? (
                <img
                  src={activeFrameUrl}
                  alt="Original teaching board frame"
                  className="max-h-[460px] w-full object-contain"
                />
              ) : (
                <div className="p-8 text-xs text-emerald-100/60">Select any extracted block to inspect its source frame.</div>
              )}
            </div>

            {doc.quality_metrics && (
              <div className="mt-4 grid grid-cols-3 gap-2 rounded-xl bg-[#FAF9F5] p-3 text-[11px] dark:bg-[#0B120F]">
                <div>
                  <span className="text-[#526058]">Measured Conf.</span>
                  <div className="font-mono font-bold">
                    {Math.round((doc.quality_metrics.avg_confidence || 0) * 100)}%
                  </div>
                </div>
                <div>
                  <span className="text-[#526058]">Needs Review</span>
                  <div className="font-mono font-bold">{doc.quality_metrics.low_confidence_count || 0}</div>
                </div>
                <div>
                  <span className="text-[#526058]">Erasures Saved</span>
                  <div className="font-mono font-bold">{doc.quality_metrics.erasure_events_preserved || 0}</div>
                </div>
              </div>
            )}
          </div>

          {/* Right Panel: Chronological Extracted Blocks + Inline Verification */}
          <div className="flex flex-col rounded-2xl border border-[#E4E0D8] bg-white p-4 lg:col-span-7 dark:border-[#22382E] dark:bg-[#111C17]">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-bold">Chronological Extracted Blocks ({doc.blocks?.length || 0})</h2>
              <span className="text-[11px] text-[#526058]">Click any block to jump to its source frame</span>
            </div>

            <div className="flex-1 space-y-2.5 overflow-y-auto pr-1" style={{ maxHeight: "72vh" }}>
              {(doc.blocks || []).map((blk: any) => {
                const isSelected = activeBlock?.id === blk.id;
                const isEditing = editingBlockId === blk.id;
                const dMode = diagramMode[blk.id] || "crop";

                return (
                  <div
                    key={blk.id}
                    onClick={() => setActiveBlock(blk)}
                    className={`cursor-pointer rounded-2xl border p-3.5 transition ${
                      isSelected
                        ? "border-[#0F5132] bg-[#FAF9F5] dark:border-emerald-500 dark:bg-[#0B120F]"
                        : "border-[#E4E0D8] hover:border-emerald-300 dark:border-[#22382E]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-[#D1FAE5] px-2 py-0.5 font-mono font-semibold text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300">
                          {fmtTs(blk.timestamp_start)}
                        </span>
                        <span className="font-semibold uppercase text-[#526058]">{blk.block_type}</span>
                        <span className="font-mono text-[#526058]">
                          {Math.round((blk.confidence || 0) * 100)}% · {blk.language}
                        </span>
                        {blk.is_low_confidence && (
                          <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-800">
                            <AlertTriangle className="h-3 w-3" /> Review
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleReextractRegion(blk);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-[#E4E0D8] px-2 py-1 hover:bg-[#F2EFE9] dark:border-[#22382E]"
                          title="Re-extract this region only"
                        >
                          <RefreshCw className="h-3 w-3" /> Re-extract
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setEditingBlockId(isEditing ? null : blk.id);
                            setEditText(blk.original_text);
                            setEditLatex(blk.latex || "");
                          }}
                          className="rounded-lg border border-[#E4E0D8] px-2 py-1 hover:bg-[#F2EFE9] dark:border-[#22382E]"
                        >
                          {isEditing ? "Cancel" : "Edit"}
                        </button>
                      </div>
                    </div>

                    {isEditing ? (
                      <div className="mt-3 space-y-2" onClick={(e) => e.stopPropagation()}>
                        <textarea
                          rows={2}
                          value={editText}
                          onChange={(e) => setEditText(e.target.value)}
                          className="w-full rounded-xl border border-[#E4E0D8] bg-white p-2 text-xs dark:border-[#22382E] dark:bg-[#111C17]"
                        />
                        <input
                          type="text"
                          value={editLatex}
                          onChange={(e) => setEditLatex(e.target.value)}
                          placeholder="Optional LaTeX expression (e.g. x = \frac{10}{2})"
                          className="w-full rounded-xl border border-[#E4E0D8] bg-white px-2.5 py-1.5 font-mono text-xs dark:border-[#22382E] dark:bg-[#111C17]"
                        />
                        {editLatex && (
                          <div className="rounded-lg bg-white p-2 text-sm dark:bg-[#111C17]">
                            <MathText latex={editLatex} fallbackText={editText} displayMode />
                          </div>
                        )}
                        <button
                          onClick={() => handleVerifyBlockSave(blk)}
                          className="inline-flex items-center gap-1 rounded-xl bg-[#0F5132] px-3 py-1.5 text-xs font-semibold text-white"
                        >
                          <Check className="h-3.5 w-3.5" /> Save & Verify
                        </button>
                      </div>
                    ) : (
                      <div className="mt-2 space-y-1.5">
                        {blk.latex ? (
                          <div className="rounded-xl bg-white p-2.5 dark:bg-[#111C17]">
                            <MathText latex={blk.latex} fallbackText={blk.original_text} displayMode />
                            <div className="mt-1 font-mono text-[11px] text-[#526058]">{blk.original_text}</div>
                          </div>
                        ) : (
                          <div className="font-devanagari text-sm leading-relaxed">{blk.original_text}</div>
                        )}

                        {blk.sympy_warning && (
                          <div className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800">
                            {blk.sympy_warning}
                          </div>
                        )}

                        {blk.block_type === "diagram" && (blk.diagram_crop_url || blk.diagram_svg) && (
                          <div className="mt-2 rounded-xl border border-[#E4E0D8] bg-white p-2 dark:border-[#22382E] dark:bg-[#111C17]">
                            {blk.diagram_svg && blk.diagram_crop_url && (
                              <div className="mb-2 flex gap-2 text-[10px]">
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setDiagramMode({ ...diagramMode, [blk.id]: "crop" });
                                  }}
                                  className={`rounded px-2 py-0.5 ${dMode === "crop" ? "bg-[#0F5132] text-white" : "bg-[#F2EFE9]"}`}
                                >
                                  Original Crop
                                </button>
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setDiagramMode({ ...diagramMode, [blk.id]: "svg" });
                                  }}
                                  className={`rounded px-2 py-0.5 ${dMode === "svg" ? "bg-[#0F5132] text-white" : "bg-[#F2EFE9]"}`}
                                >
                                  SVG Vector
                                </button>
                              </div>
                            )}
                            {dMode === "svg" && blk.diagram_svg ? (
                              <div
                                className="max-h-48 overflow-hidden"
                                dangerouslySetInnerHTML={{ __html: blk.diagram_svg }}
                              />
                            ) : blk.diagram_crop_url ? (
                              <img
                                src={mediaUrlWithToken(blk.diagram_crop_url)}
                                alt="Diagram crop"
                                className="max-h-48 rounded object-contain"
                              />
                            ) : null}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* TIPTAP DOCUMENT EDITOR MODE */}
      {viewMode === "editor" && (
        <div className="grid flex-1 gap-4 p-4 lg:grid-cols-12">
          <div className="hidden rounded-2xl border border-[#E4E0D8] bg-white p-4 lg:col-span-3 lg:block dark:border-[#22382E] dark:bg-[#111C17]">
            <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F5132] dark:text-emerald-400">
              Document Outline
            </h3>
            <ul className="mt-3 space-y-1.5 text-xs">
              {outlineItems.map((item: any) => (
                <li key={item.id} className="truncate rounded-lg px-2 py-1 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]">
                  <span className="mr-1.5 font-mono text-[10px] text-[#10B981]">{fmtTs(item.timestamp_start)}</span>
                  {item.original_text}
                </li>
              ))}
            </ul>
          </div>

          <div className="flex flex-col rounded-2xl border border-[#E4E0D8] bg-white p-4 lg:col-span-9 dark:border-[#22382E] dark:bg-[#111C17]">
            {editor && (
              <div className="mb-3 flex flex-wrap items-center gap-1.5 border-b border-[#E4E0D8] pb-3 dark:border-[#22382E]">
                <button
                  onClick={() => editor.chain().focus().toggleBold().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Bold"
                >
                  <Bold className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().toggleItalic().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Italic"
                >
                  <Italic className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Heading"
                >
                  <Heading2 className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().toggleBulletList().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="List"
                >
                  <List className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().toggleHighlight().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Highlight"
                >
                  <Highlighter className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().toggleCodeBlock().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Code Block"
                >
                  <Code className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Insert Table"
                >
                  <TableIcon className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().setHorizontalRule().run()}
                  className="rounded-lg px-2 py-1 text-xs hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Page Break / Divider"
                >
                  Page Break
                </button>
                <button
                  onClick={() => editor.chain().focus().undo().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Undo"
                >
                  <Undo className="h-4 w-4" />
                </button>
                <button
                  onClick={() => editor.chain().focus().redo().run()}
                  className="rounded-lg p-1.5 hover:bg-[#F2EFE9] dark:hover:bg-[#17261F]"
                  title="Redo"
                >
                  <Redo className="h-4 w-4" />
                </button>
                <button
                  onClick={() => setShowFindReplace((v) => !v)}
                  className="ml-auto inline-flex items-center gap-1 rounded-lg border border-[#E4E0D8] px-2.5 py-1 text-xs dark:border-[#22382E]"
                >
                  <Search className="h-3.5 w-3.5" /> Find & Replace
                </button>
              </div>
            )}

            {showFindReplace && (
              <div className="mb-3 flex flex-wrap gap-2 rounded-xl bg-[#FAF9F5] p-2.5 text-xs dark:bg-[#0B120F]">
                <input
                  type="text"
                  value={findQuery}
                  onChange={(e) => setFindQuery(e.target.value)}
                  placeholder="Find..."
                  className="rounded-lg border border-[#E4E0D8] bg-white px-2.5 py-1 dark:border-[#22382E] dark:bg-[#111C17]"
                />
                <input
                  type="text"
                  value={replaceQuery}
                  onChange={(e) => setReplaceQuery(e.target.value)}
                  placeholder="Replace with..."
                  className="rounded-lg border border-[#E4E0D8] bg-white px-2.5 py-1 dark:border-[#22382E] dark:bg-[#111C17]"
                />
                <button onClick={handleFindReplace} className="rounded-lg bg-[#0F5132] px-3 py-1 font-semibold text-white">
                  Replace All
                </button>
              </div>
            )}

            <div className="flex-1 rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] p-6 dark:border-[#22382E] dark:bg-[#0B120F]">
              <EditorContent editor={editor} />
            </div>
          </div>
        </div>
      )}

      {/* PDF PREVIEW & MULTI-FORMAT EXPORT STUDIO */}
      {viewMode === "pdf" && (
        <div className="grid flex-1 gap-4 p-4 lg:grid-cols-12">
          <div className="space-y-4 rounded-2xl border border-[#E4E0D8] bg-white p-4 lg:col-span-4 dark:border-[#22382E] dark:bg-[#111C17]">
            <h2 className="text-sm font-bold">PDF & Export Configuration</h2>
            <div>
              <label className="mb-1 block text-xs font-medium">PDF Template</label>
              <select
                value={templateName}
                onChange={(e) => setTemplateName(e.target.value)}
                className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-xs dark:border-[#22382E] dark:bg-[#0B120F]"
              >
                <option value="academic_notes">Academic Notes</option>
                <option value="mathematics_focused">Mathematics-Focused</option>
                <option value="original_board_snapshots">Original Board Snapshots</option>
                <option value="hybrid_verification">Hybrid Source Verification</option>
                <option value="compact_revision">Compact Revision</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium">Page Size</label>
                <select
                  value={pageSize}
                  onChange={(e) => setPageSize(e.target.value as any)}
                  className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-2.5 py-2 text-xs dark:border-[#22382E] dark:bg-[#0B120F]"
                >
                  <option value="A4">A4 Portrait</option>
                  <option value="A4_landscape">A4 Landscape</option>
                  <option value="Letter">Letter</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Columns</label>
                <select
                  value={layoutStyle}
                  onChange={(e) => setLayoutStyle(e.target.value)}
                  className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-2.5 py-2 text-xs dark:border-[#22382E] dark:bg-[#0B120F]"
                >
                  <option value="single_column">Single Column</option>
                  <option value="two_column">Two Column</option>
                </select>
              </div>
            </div>

            <div className="space-y-2 text-xs">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={includeTimestamps}
                  onChange={(e) => setIncludeTimestamps(e.target.checked)}
                />
                Include source timestamps
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={includeToc} onChange={(e) => setIncludeToc(e.target.checked)} />
                Include table of contents
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={includeSourceImages}
                  onChange={(e) => setIncludeSourceImages(e.target.checked)}
                />
                Include original board frames under blocks
              </label>
            </div>

            <button
              onClick={() => handleExport("pdf")}
              disabled={exporting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#0F5132] py-2.5 text-xs font-semibold text-white"
            >
              {exporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Render PDF Preview
            </button>

            <div className="border-t border-[#E4E0D8] pt-3 dark:border-[#22382E]">
              <div className="mb-2 text-xs font-semibold">Additional Export Formats</div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {(["docx", "markdown", "txt", "json"] as const).map((fmt) => (
                  <button
                    key={fmt}
                    onClick={() => handleExport(fmt)}
                    className="inline-flex items-center justify-center gap-1 rounded-xl border border-[#E4E0D8] py-2 font-medium uppercase hover:bg-[#F2EFE9] dark:border-[#22382E]"
                  >
                    <Download className="h-3.5 w-3.5" /> {fmt}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="flex flex-col rounded-2xl border border-[#E4E0D8] bg-white p-4 lg:col-span-8 dark:border-[#22382E] dark:bg-[#111C17]">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold">PDF Document Preview</div>
              <div className="flex items-center gap-2 text-xs">
                <button
                  onClick={() => setPdfZoom((z) => Math.max(60, z - 15))}
                  className="rounded-lg border border-[#E4E0D8] p-1.5 dark:border-[#22382E]"
                  title="Zoom out"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <span className="font-mono">{pdfZoom}%</span>
                <button
                  onClick={() => setPdfZoom((z) => Math.min(160, z + 15))}
                  className="rounded-lg border border-[#E4E0D8] p-1.5 dark:border-[#22382E]"
                  title="Zoom in"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
                {pdfPreviewUrl && (
                  <>
                    <a
                      href={pdfPreviewUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg border border-[#E4E0D8] px-2.5 py-1 dark:border-[#22382E]"
                    >
                      <Maximize2 className="h-3.5 w-3.5" /> Fullscreen
                    </a>
                    <a
                      href={pdfPreviewUrl}
                      download
                      className="inline-flex items-center gap-1 rounded-lg bg-[#0F5132] px-3 py-1 font-semibold text-white"
                    >
                      <Download className="h-3.5 w-3.5" /> Download PDF
                    </a>
                  </>
                )}
              </div>
            </div>

            <div className="flex-1 overflow-auto rounded-xl border border-[#E4E0D8] bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#0B120F]">
              {pdfPreviewUrl ? (
                <iframe
                  src={pdfPreviewUrl}
                  title="BoardVerse PDF Preview"
                  className="h-[680px] w-full"
                  style={{ transform: `scale(${pdfZoom / 100})`, transformOrigin: "top left" }}
                />
              ) : (
                <div className="flex h-96 items-center justify-center text-xs text-[#526058]">
                  Click "Render PDF Preview" to generate and inspect the searchable PDF.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Version History Drawer */}
      {showHistory && (
        <div className="fixed inset-y-0 right-0 z-50 w-80 border-l border-[#E4E0D8] bg-white p-5 shadow-xl dark:border-[#22382E] dark:bg-[#111C17]">
          <div className="flex items-center justify-between border-b border-[#E4E0D8] pb-3 dark:border-[#22382E]">
            <h3 className="text-sm font-bold">Version History</h3>
            <button onClick={() => setShowHistory(false)} className="text-xs text-[#526058]">
              Close
            </button>
          </div>
          <div className="mt-4 space-y-2.5 overflow-y-auto">
            {(doc.versions || []).map((v: any) => (
              <div key={v.version_number} className="rounded-xl bg-[#FAF9F5] p-3 text-xs dark:bg-[#0B120F]">
                <div className="font-semibold">Version {v.version_number}</div>
                <div className="text-[#526058]">{v.change_summary}</div>
                <div className="mt-1 font-mono text-[10px] text-[#526058]">
                  {new Date(v.created_at).toLocaleString()}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
