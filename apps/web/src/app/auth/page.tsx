"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, KeyRound, Mail, ShieldAlert, UserPlus } from "lucide-react";
import { BrandLogo } from "@/components/BrandLogo";
import { apiRequest, setAuthToken } from "@/lib/api";

export default function AuthPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register" | "reset">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    setLoading(true);
    try {
      if (mode === "login") {
        const res = await apiRequest("/api/v1/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        setAuthToken(res.access_token);
        router.push("/workspace");
      } else if (mode === "register") {
        const res = await apiRequest("/api/v1/auth/register", {
          method: "POST",
          body: JSON.stringify({ email, password, full_name: fullName || email.split("@")[0] }),
        });
        setAuthToken(res.access_token);
        router.push("/workspace");
      } else if (mode === "reset") {
        if (!resetToken) {
          const res = await apiRequest("/api/v1/auth/password-reset/request", {
            method: "POST",
            body: JSON.stringify({ email }),
          });
          setStatusMsg(
            res.dev_reset_token
              ? `Dev reset token generated: ${res.dev_reset_token}`
              : res.message
          );
          if (res.dev_reset_token) setResetToken(res.dev_reset_token);
        } else {
          await apiRequest("/api/v1/auth/password-reset/confirm", {
            method: "POST",
            body: JSON.stringify({ token: resetToken, new_password: password }),
          });
          setStatusMsg("Password updated. You can now sign in.");
          setMode("login");
        }
      }
    } catch (err: any) {
      setErrorMsg(err.message || "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  const quickDevLogin = async (devEmail: string, devPass: string) => {
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await apiRequest("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: devEmail, password: devPass }),
      });
      setAuthToken(res.access_token);
      router.push(devEmail.startsWith("admin") ? "/admin" : "/workspace");
    } catch (err: any) {
      setErrorMsg(err.message || "Dev fixture sign-in unavailable.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col justify-center bg-[#FAF9F5] px-4 py-12 dark:bg-[#0B120F]">
      <div className="mx-auto w-full max-w-md">
        <Link
          href="/"
          className="mb-6 inline-flex items-center gap-1.5 text-xs font-medium text-[#526058] hover:text-[#0F5132] dark:text-emerald-200/70"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to BoardVerse AI
        </Link>

        <div className="rounded-3xl border border-[#E4E0D8] bg-white p-7 shadow-sm dark:border-[#22382E] dark:bg-[#111C17]">
          <BrandLogo />
          <h1 className="mt-5 text-xl font-bold">
            {mode === "login"
              ? "Sign in to your workspace"
              : mode === "register"
              ? "Create your BoardVerse account"
              : "Reset your password"}
          </h1>
          <p className="mt-1 text-xs text-[#526058] dark:text-emerald-100/70">
            Access visual lecture extraction, split-screen verification, and PDF exports.
          </p>

          <div className="mt-5 flex rounded-xl bg-[#F2EFE9] p-1 text-xs font-semibold dark:bg-[#17261F]">
            <button
              type="button"
              onClick={() => setMode("login")}
              className={`flex-1 rounded-lg py-2 transition ${
                mode === "login" ? "bg-white text-[#0F5132] shadow-sm dark:bg-[#111C17] dark:text-emerald-400" : "text-[#526058]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setMode("register")}
              className={`flex-1 rounded-lg py-2 transition ${
                mode === "register" ? "bg-white text-[#0F5132] shadow-sm dark:bg-[#111C17] dark:text-emerald-400" : "text-[#526058]"
              }`}
            >
              Create Account
            </button>
          </div>

          {errorMsg && (
            <div className="mt-4 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}
          {statusMsg && (
            <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-200">
              {statusMsg}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            {mode === "register" && (
              <div>
                <label className="mb-1 block text-xs font-medium">Full name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Aarav Sharma"
                  className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3.5 py-2.5 text-sm outline-none focus:border-[#0F5132] dark:border-[#22382E] dark:bg-[#0B120F]"
                />
              </div>
            )}
            <div>
              <label className="mb-1 block text-xs font-medium">Email address</label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-[#526058]" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@university.edu"
                  className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] py-2.5 pl-9 pr-3.5 text-sm outline-none focus:border-[#0F5132] dark:border-[#22382E] dark:bg-[#0B120F]"
                />
              </div>
            </div>

            {mode === "reset" && resetToken && (
              <div>
                <label className="mb-1 block text-xs font-medium">Reset token</label>
                <input
                  type="text"
                  required
                  value={resetToken}
                  onChange={(e) => setResetToken(e.target.value)}
                  className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3.5 py-2.5 text-sm outline-none dark:border-[#22382E] dark:bg-[#0B120F]"
                />
              </div>
            )}

            {(mode !== "reset" || Boolean(resetToken)) && (
              <div>
                <label className="mb-1 block text-xs font-medium">
                  {mode === "reset" ? "New password" : "Password"}
                </label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-[#526058]" />
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Minimum 8 characters"
                    className="w-full rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] py-2.5 pl-9 pr-3.5 text-sm outline-none focus:border-[#0F5132] dark:border-[#22382E] dark:bg-[#0B120F]"
                  />
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#0F5132] py-2.5 text-sm font-semibold text-white transition hover:bg-[#0B3D26] disabled:opacity-60 dark:bg-emerald-500 dark:text-emerald-950"
            >
              {mode === "register" && <UserPlus className="h-4 w-4" />}
              {loading
                ? "Please wait..."
                : mode === "login"
                ? "Sign In"
                : mode === "register"
                ? "Create Free Account (60 Credits)"
                : resetToken
                ? "Confirm New Password"
                : "Request Password Reset"}
            </button>
          </form>

          {mode === "login" && (
            <button
              type="button"
              onClick={() => setMode("reset")}
              className="mt-3 text-xs font-medium text-[#0F5132] hover:underline dark:text-emerald-400"
            >
              Forgot password?
            </button>
          )}

          {/* Development-only fixture sign-in buttons */}
          <div className="mt-6 border-t border-[#E4E0D8] pt-4 dark:border-[#22382E]">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#526058] dark:text-emerald-200/60">
              Development Fixtures (Non-Production Only)
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => quickDevLogin("student@boardverse.ai", "BoardVerseDev#2026")}
                className="rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-xs font-medium hover:bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#0B120F]"
              >
                Dev Student
              </button>
              <button
                type="button"
                onClick={() => quickDevLogin("admin@boardverse.ai", "BoardVerseAdmin#2026")}
                className="rounded-xl border border-[#E4E0D8] bg-[#FAF9F5] px-3 py-2 text-xs font-medium hover:bg-[#F2EFE9] dark:border-[#22382E] dark:bg-[#0B120F]"
              >
                Dev Admin
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
