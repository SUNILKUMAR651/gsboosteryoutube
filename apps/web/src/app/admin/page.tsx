"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, RefreshCw, ShieldCheck } from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import { apiRequest, getAuthToken } from "@/lib/api";

export default function AdminDashboardPage() {
  const router = useRouter();
  const [overview, setOverview] = useState<any>(null);
  const [jobs, setJobs] = useState<any[]>([]);
  const [users, setUsers] = useState<any[]>([]);
  const [plans, setPlans] = useState<any[]>([]);
  const [flags, setFlags] = useState<any[]>([]);
  const [payments, setPayments] = useState<any[]>([]);
  const [tickets, setTickets] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [tab, setTab] = useState<"jobs" | "users" | "plans" | "flags" | "payments" | "tickets" | "audit">("jobs");
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [ov, jb, us, pl, fl, py, tk, al] = await Promise.all([
        apiRequest("/api/v1/admin/overview"),
        apiRequest("/api/v1/admin/jobs"),
        apiRequest("/api/v1/admin/users"),
        apiRequest("/api/v1/plans"),
        apiRequest("/api/v1/admin/flags"),
        apiRequest("/api/v1/admin/payments"),
        apiRequest("/api/v1/admin/tickets"),
        apiRequest("/api/v1/admin/audit-logs"),
      ]);
      setOverview(ov);
      setJobs(jb);
      setUsers(us);
      setPlans(pl);
      setFlags(fl);
      setPayments(py);
      setTickets(tk);
      setAuditLogs(al);
    } catch (err: any) {
      setError(err.message || "Admin access required.");
    }
  }, []);

  useEffect(() => {
    if (!getAuthToken()) {
      router.push("/auth");
      return;
    }
    loadAll();
  }, [loadAll, router]);

  if (error) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#FAF9F5] p-6 dark:bg-[#0B120F]">
        <div className="rounded-2xl border border-red-200 bg-white p-6 text-sm text-red-700 dark:border-red-900 dark:bg-[#111C17]">
          {error}
        </div>
        <Link href="/workspace" className="text-xs font-semibold text-[#0F5132] underline">
          Return to Workspace
        </Link>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#FAF9F5] text-[#111A15] dark:bg-[#0B120F] dark:text-emerald-50">
      <header className="border-b border-[#E4E0D8] bg-white px-6 py-4 dark:border-[#22382E] dark:bg-[#111C17]">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
          <div className="flex items-center gap-4">
            <BrandLogo />
            <span className="inline-flex items-center gap-1 rounded-full bg-[#D1FAE5] px-3 py-1 text-xs font-bold text-[#0F5132] dark:bg-emerald-950 dark:text-emerald-300">
              <ShieldCheck className="h-3.5 w-3.5" /> Admin Operations
            </span>
          </div>
          <Link href="/workspace" className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0F5132] dark:text-emerald-400">
            <ArrowLeft className="h-3.5 w-3.5" /> Workspace
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 p-6">
        {overview && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ["Users (Active / Paid)", `${overview.total_users} (${overview.active_users} / ${overview.paid_users})`],
              ["Jobs (OK / Failed)", `${overview.total_jobs} (${overview.successful_jobs} / ${overview.failed_jobs})`],
              ["Revenue (INR)", `₹${overview.revenue_inr}`],
              ["AI Expenses / Lecture", `$${overview.api_expenses_usd} ($${overview.cost_per_lecture_usd}/lec)`],
              ["PDF Exports", `${overview.pdf_exports}`],
              ["Credits Consumed", `${overview.credits_consumed}`],
              ["Storage Used", `${overview.storage_mb} MB`],
              ["Video Processed", `${overview.video_minutes_processed} min`],
            ].map(([label, val]) => (
              <div
                key={label}
                className="rounded-2xl border border-[#E4E0D8] bg-white p-4 dark:border-[#22382E] dark:bg-[#111C17]"
              >
                <div className="text-xs text-[#526058] dark:text-emerald-100/70">{label}</div>
                <div className="mt-1 text-lg font-bold text-[#0F5132] dark:text-emerald-400">{val}</div>
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {(["jobs", "users", "plans", "flags", "payments", "tickets", "audit"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`rounded-xl px-3.5 py-2 text-xs font-semibold capitalize ${
                tab === t
                  ? "bg-[#0F5132] text-white dark:bg-emerald-500 dark:text-emerald-950"
                  : "border border-[#E4E0D8] bg-white dark:border-[#22382E] dark:bg-[#111C17]"
              }`}
            >
              {t}
            </button>
          ))}
        </div>

        <div className="overflow-x-auto rounded-2xl border border-[#E4E0D8] bg-white p-4 dark:border-[#22382E] dark:bg-[#111C17]">
          {tab === "jobs" && (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#E4E0D8] text-[#526058] dark:border-[#22382E]">
                  <th className="py-2">Job ID</th>
                  <th>Status</th>
                  <th>Stage</th>
                  <th>Progress</th>
                  <th>Frames / Blocks</th>
                  <th>Cost USD</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.id} className="border-b border-[#E4E0D8]/50 dark:border-[#22382E]/50">
                    <td className="py-2.5 font-mono">{j.id.slice(0, 8)}</td>
                    <td className="font-semibold">{j.status}</td>
                    <td>{j.current_stage}</td>
                    <td>{Math.round(j.progress_percent)}%</td>
                    <td>{j.extracted_frame_count} / {j.detected_block_count}</td>
                    <td>${j.actual_cost_usd}</td>
                    <td>
                      <button
                        onClick={async () => {
                          await apiRequest(`/api/v1/jobs/${j.id}/retry`, { method: "POST" });
                          loadAll();
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#E4E0D8] px-2 py-1 hover:bg-[#F2EFE9]"
                      >
                        <RefreshCw className="h-3 w-3" /> Retry
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "users" && (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#E4E0D8] text-[#526058] dark:border-[#22382E]">
                  <th className="py-2">Email</th>
                  <th>Name</th>
                  <th>Role</th>
                  <th>Credits</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className="border-b border-[#E4E0D8]/50 dark:border-[#22382E]/50">
                    <td className="py-2.5">{u.email}</td>
                    <td>{u.full_name}</td>
                    <td className="font-mono">{u.role}</td>
                    <td className="font-mono">{u.credit_balance}</td>
                    <td>
                      <button
                        onClick={async () => {
                          await apiRequest(`/api/v1/admin/users/${u.id}`, {
                            method: "PATCH",
                            body: JSON.stringify({ role: u.role, credit_adjustment: 50 }),
                          });
                          loadAll();
                        }}
                        className="rounded-lg border border-[#E4E0D8] px-2 py-1 hover:bg-[#F2EFE9]"
                      >
                        +50 Credits
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "plans" && (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {plans.map((p) => (
                <div key={p.code} className="rounded-xl border border-[#E4E0D8] p-4 text-xs dark:border-[#22382E]">
                  <div className="font-bold">{p.name} ({p.code})</div>
                  <div className="mt-1">₹{p.price_inr} · {p.monthly_credits} credits</div>
                </div>
              ))}
            </div>
          )}

          {tab === "flags" && (
            <div className="space-y-2.5">
              {flags.map((f) => (
                <div key={f.key} className="flex items-center justify-between rounded-xl border border-[#E4E0D8] p-3 text-xs dark:border-[#22382E]">
                  <div>
                    <div className="font-mono font-semibold">{f.key}</div>
                    <div className="text-[#526058]">{f.description}</div>
                  </div>
                  <button
                    onClick={async () => {
                      await apiRequest(`/api/v1/admin/flags/${f.key}`, {
                        method: "PATCH",
                        body: JSON.stringify({ enabled: !f.enabled }),
                      });
                      loadAll();
                    }}
                    className={`rounded-lg px-3 py-1 font-semibold ${
                      f.enabled ? "bg-[#0F5132] text-white" : "bg-[#F2EFE9] text-[#526058]"
                    }`}
                  >
                    {f.enabled ? "Enabled" : "Disabled"}
                  </button>
                </div>
              ))}
            </div>
          )}

          {tab === "payments" && (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#E4E0D8] text-[#526058] dark:border-[#22382E]">
                  <th className="py-2">Order ID</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th>Invoice</th>
                </tr>
              </thead>
              <tbody>
                {payments.map((p) => (
                  <tr key={p.id} className="border-b border-[#E4E0D8]/50">
                    <td className="py-2 font-mono">{p.razorpay_order_id}</td>
                    <td>₹{p.amount_paise / 100}</td>
                    <td>{p.status}</td>
                    <td>{p.invoice_number || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "tickets" && (
            <div className="space-y-2">
              {tickets.map((t) => (
                <div key={t.id} className="rounded-xl border border-[#E4E0D8] p-3 text-xs">
                  <div className="font-semibold">{t.subject}</div>
                  <div className="text-[#526058]">Status: {t.status} · Priority: {t.priority}</div>
                </div>
              ))}
            </div>
          )}

          {tab === "audit" && (
            <div className="space-y-1.5 font-mono text-[11px]">
              {auditLogs.map((l) => (
                <div key={l.id} className="rounded-lg bg-[#FAF9F5] p-2 dark:bg-[#0B120F]">
                  [{l.created_at}] {l.action} · {l.resource_type}:{l.resource_id}
                </div>
              ))}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
