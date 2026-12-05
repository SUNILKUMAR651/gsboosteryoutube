import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "@/components/ThemeProvider";

export const metadata: Metadata = {
  title: "BoardVerse AI — Every Lecture. Every Step. Perfectly Preserved.",
  description:
    "Convert digital board, blackboard, and handwritten video lectures into accurate, beautifully organized PDF notes with advanced visual AI.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen antialiased selection:bg-emerald-200 selection:text-emerald-950 dark:selection:bg-emerald-800 dark:selection:text-emerald-50">
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  );
}
