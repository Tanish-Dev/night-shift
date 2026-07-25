import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-sans",
  display: "swap",
});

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
    <html lang="en" className={inter.variable}>
      <body className="min-h-screen bg-base">{children}</body>
    </html>
  );
}
