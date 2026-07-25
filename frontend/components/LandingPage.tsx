"use client";

import type { CSSProperties } from "react";
import { useState } from "react";
import Link from "next/link";
import { ChevronUp } from "lucide-react";
import styles from "./LandingPage.module.css";

const capabilities = [
  "AI triage",
  "Root-cause analysis",
  "Evidence correlation",
  "Remediation plans",
  "Postmortems",
];

const ecosystem = [
  "Kubernetes",
  "GitHub",
  "Datadog",
  "Grafana",
  "AWS",
  "Vercel",
  "Linear",
  "Slack",
  "Stripe",
  "OpenAI",
];

const menuItems = [
  { label: "Dashboard", href: "/dashboard" },
  { label: "What we solve", href: "#overview" },
  { label: "For on-call teams", href: "#trusted" },
  { label: "FAQs", href: "mailto:hello@srecopilot.dev?subject=SRE%20Copilot%20FAQ" },
  { label: "Get in touch", href: "mailto:hello@srecopilot.dev?subject=Talk%20to%20SRE%20Copilot" },
];

const lineStyle = (index: number, mobile = false): CSSProperties => {
  const size = mobile ? 104 + index * 15 : 60 + index * 10;
  const offset = mobile ? 20 + index * 5 : -(size - 46);

  return {
    "--line-size": `${size}px`,
    "--line-offset": `${offset}px`,
    animationDelay: `${index * 0.25}s`,
  } as CSSProperties;
};

function Ticker({ items, className }: { items: string[]; className?: string }) {
  const stream = [...items, ...items, ...items, ...items];

  return (
    <div className={`${styles.marquee} ${className ?? ""}`} aria-label={items.join(", ")}>
      <div className={styles.marqueeTrack}>
        {stream.map((item, index) => (
          <span className={styles.marqueeItem} key={`${item}-${index}`}>{item}</span>
        ))}
      </div>
    </div>
  );
}

export function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);

  const closeMenu = () => setMenuOpen(false);

  return (
    <main className={styles.landing}>
      <header className={styles.navbar}>
        <div className={styles.navbarInner}>
          <Link href="/" className={styles.logo} aria-label="SRE Copilot home">
            SRE Copilot<span className={styles.logoMark}>®</span>
          </Link>
          <button
            className={styles.menuButton}
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
            aria-expanded={menuOpen}
            aria-controls="site-menu"
          >
            {menuOpen ? "Close" : "Menu"}
            <ChevronUp aria-hidden="true" size={16} strokeWidth={2} className={menuOpen ? styles.menuIconOpen : undefined} />
          </button>
        </div>
      </header>

      <div id="site-menu" className={`${styles.drawer} ${menuOpen ? styles.drawerOpen : ""}`} aria-hidden={!menuOpen}>
        <nav className={styles.drawerNav} aria-label="Main navigation">
          {menuItems.map((item) => (
            <Link key={item.label} href={item.href} className={styles.drawerLink} onClick={closeMenu}>
              {item.label}
            </Link>
          ))}
        </nav>
        <p className={styles.drawerFooter}>© {new Date().getFullYear()} SRE Copilot. Built for calm on-call teams.</p>
      </div>

      <section className={styles.hero} id="overview">
        <div className={styles.sideLines} aria-hidden="true">
          {Array.from({ length: 20 }, (_, index) => (
            <span className={`${styles.curveLine} ${styles.leftCurve}`} style={lineStyle(index)} key={`left-${index}`} />
          ))}
          {Array.from({ length: 20 }, (_, index) => (
            <span className={`${styles.curveLine} ${styles.rightCurve}`} style={lineStyle(index)} key={`right-${index}`} />
          ))}
        </div>
        <div className={styles.topLines} aria-hidden="true">
          {Array.from({ length: 20 }, (_, index) => (
            <span className={styles.topCurve} style={lineStyle(index, true)} key={`top-${index}`} />
          ))}
        </div>

        <div className={styles.heroContent}>
          <Ticker items={capabilities} className={styles.capabilityTicker} />
          <h1 className={styles.heroTitle}>
            AI incident response, <span className={styles.serif}>always</span><sup>®</sup> on demand.
          </h1>
          <p className={styles.heroSubtitle}>
            An evidence-first command center for teams who need to understand, coordinate, and resolve production incidents with confidence.
          </p>
          <div className={styles.heroActions}>
            <Link href="/dashboard" className={styles.primaryAction}>Open dashboard</Link>
          </div>
        </div>
        <div className={styles.heroBlur} aria-hidden="true" />
      </section>

      <section className={styles.trusted} id="trusted" aria-label="Tool ecosystem">
        <p className={styles.trustedLabel}>Designed around the tools modern operations teams use.</p>
        <Ticker items={ecosystem} className={styles.ecosystemTicker} />
      </section>
    </main>
  );
}
