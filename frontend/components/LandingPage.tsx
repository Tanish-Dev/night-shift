"use client";

import type { CSSProperties } from "react";
import { useEffect, useState } from "react";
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

const platformCards = [
  {
    number: "01",
    title: "See the signal",
    text: "Bring incidents, service health, telemetry, and deployment context into one calm command surface.",
  },
  {
    number: "02",
    title: "Find the why",
    text: "Correlate evidence across logs, metrics, traces, and changes to rank the most likely root causes.",
  },
  {
    number: "03",
    title: "Move with confidence",
    text: "Turn investigation into clear next steps, approval-gated remediation, and a durable incident record.",
  },
];

const workflow = [
  ["01", "Triage in context", "Start from the incident, service, or question. SRE Copilot scopes the investigation without losing the wider system picture."],
  ["02", "Follow the evidence", "Watch the reasoning take shape as signals are collected, correlated, and weighed against each other."],
  ["03", "Act with a record", "Review proposed fixes, preserve approvals, and leave every incident with an auditable narrative."],
];

const teamCards = [
  ["On-call engineers", "Cut through alert noise with one place to ask, inspect, and decide."],
  ["Platform teams", "Spot failing dependencies and repeat patterns across the services you support."],
  ["Engineering leaders", "Give incident commanders a shared, evidence-led view when stakes are highest."],
];

const plans: [string, string, string[]][] = [
  ["Starter", "For a single team building a calmer on-call practice.", ["Shared incident workspace", "Evidence-first investigations", "Postmortem exports"]],
  ["Scale", "For product organizations coordinating across critical services.", ["Everything in Starter", "Approval-gated remediation", "Expanded audit history"]],
  ["Enterprise", "For organizations with bespoke environments and controls.", ["Everything in Scale", "Private deployment options", "Tailored onboarding"]],
];

const faqs = [
  ["Does SRE Copilot make changes by itself?", "No. Recommended remediation is visible, reviewable, and approval-gated. Your team stays in control of every action."],
  ["What signals can it use?", "It is designed to work from the telemetry and incident context your team already relies on, including logs, metrics, traces, deployments, and service dependencies."],
  ["Who is it for?", "SREs, platform engineers, incident commanders, and product engineering teams that need a clearer way to coordinate under pressure."],
  ["Can we start with one team?", "Yes. Start with the services that create the most on-call load, then expand when the workflow proves useful."],
];

const menuItems = [
  { label: "Dashboard", href: "/dashboard" },
  { label: "Platform", href: "#platform" },
  { label: "Plans", href: "#plans" },
  { label: "Teams", href: "#teams" },
  { label: "FAQs", href: "#faqs" },
  { label: "Get in touch", href: "#contact" },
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
      <span className={styles.srOnly}>{items.join(", ")}</span>
      <div className={styles.marqueeTrack} aria-hidden="true">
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

  useEffect(() => {
    if (!menuOpen) return;

    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", closeOnEscape);

    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [menuOpen]);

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
            AI incident response, <span className={styles.serif}>always</span><sup></sup> on demand.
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

      <section className={styles.intro} id="platform">
        <div className={styles.sectionLead}>
          <p className={styles.eyebrow}>The incident operating system</p>
          <h2>Clarity for the moments that cannot wait.</h2>
        </div>
        <div className={styles.introBody}>
          <p>
            SRE Copilot turns an overwhelmed incident channel into a focused workspace: what changed, what is affected, what the evidence says, and what to do next.
          </p>
          <Link href="/dashboard" className={styles.textLink}>Explore the live workspace <span>↗</span></Link>
        </div>
      </section>

      <section className={styles.platformGrid} aria-label="Platform capabilities">
        {platformCards.map((card) => (
          <article className={styles.platformCard} key={card.number}>
            <span>{card.number}</span>
            <h3>{card.title}</h3>
            <p>{card.text}</p>
          </article>
        ))}
      </section>

      <section className={styles.workflow}>
        <div className={styles.sectionLead}>
          <p className={styles.eyebrow}>How it works</p>
          <h2>Built for the full incident loop.</h2>
        </div>
        <div className={styles.workflowList}>
          {workflow.map(([number, title, text]) => (
            <article className={styles.workflowItem} key={number}>
              <span>{number}</span>
              <h3>{title}</h3>
              <p>{text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className={styles.teams} id="teams">
        <div className={styles.teamStatement}>
          <p className={styles.eyebrow}>For teams on the hook</p>
          <h2>Every role sees the same story.</h2>
          <p>Less time reconciling dashboards. More time making the next good decision together.</p>
        </div>
        <div className={styles.teamCards}>
          {teamCards.map(([title, text], index) => (
            <article className={styles.teamCard} key={title}>
              <span>0{index + 1}</span>
              <h3>{title}</h3>
              <p>{text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className={styles.plans} id="plans">
        <div className={styles.sectionLead}>
          <p className={styles.eyebrow}>Plans that grow with your practice</p>
          <h2>Start where your on-call needs are sharpest.</h2>
        </div>
        <div className={styles.planGrid}>
          {plans.map(([name, description, benefits]) => (
            <article className={styles.planCard} key={name}>
              <h3>{name}</h3>
              <p>{description}</p>
              <ul>
                {benefits.map((benefit) => <li key={benefit}>{benefit}</li>)}
              </ul>
              <a href="mailto:hello@srecopilot.dev?subject=SRE%20Copilot%20plans" className={styles.planLink}>Request details <span>↗</span></a>
            </article>
          ))}
        </div>
      </section>

      <section className={styles.faqs} id="faqs">
        <div className={styles.sectionLead}>
          <p className={styles.eyebrow}>FAQs</p>
          <h2>Good questions, answered clearly.</h2>
        </div>
        <div className={styles.faqList}>
          {faqs.map(([question, answer]) => (
            <details key={question} className={styles.faqItem}>
              <summary>{question}<span>+</span></summary>
              <p>{answer}</p>
            </details>
          ))}
        </div>
      </section>

      <section className={styles.contact} id="contact">
        <p className={styles.eyebrow}>Make on-call calmer</p>
        <h2>Give every incident a clear next step.</h2>
        <div className={styles.contactActions}>
          <Link href="/dashboard" className={styles.contactPrimary}>Open dashboard</Link>
          <a href="mailto:hello@srecopilot.dev?subject=SRE%20Copilot" className={styles.contactSecondary}>Email our team</a>
        </div>
      </section>

      <footer className={styles.footer}>
        <Link href="/" className={styles.footerLogo}>SRE Copilot<span>®</span></Link>
        <p>© {new Date().getFullYear()} SRE Copilot. Evidence first, always.</p>
        <Link href="/dashboard">Dashboard</Link>
      </footer>
    </main>
  );
}
