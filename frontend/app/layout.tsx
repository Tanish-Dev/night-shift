import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SRE Copilot — AI Incident War Room",
  description:
    "Evidence-first Kubernetes incident investigation with ranked root-cause " +
    "hypotheses and approval-gated remediation.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-base">{children}</body>
    </html>
  );
}
