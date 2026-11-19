"use client";
import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutDashboard, PlusCircle, FolderOpen, Film, ListChecks, Settings, Cpu, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { useApi } from "@/lib/hooks";
import type { Job } from "@/lib/api";
import { FeedbackProvider } from "./feedback";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/autopilot", label: "Autopilot", icon: Sparkles },
  { href: "/new", label: "New Project", icon: PlusCircle },
  { href: "/projects", label: "My Projects", icon: FolderOpen },
  { href: "/library", label: "Clip Library", icon: Film },
  { href: "/queue", label: "Processing Queue", icon: ListChecks },
  { href: "/settings", label: "Settings", icon: Settings },
];

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden>
        <rect x="1" y="1" width="30" height="30" rx="8" fill="#ff6a2b" />
        <path d="M11 8.5h10v3.2h-6.4v3.1h5.3v3.1h-5.3v5.6H11z" fill="#0b0c0f" />
        <rect x="19.6" y="18.2" width="3.6" height="5.3" rx="1" fill="#0b0c0f" />
      </svg>
      <div className="leading-tight">
        <div className="text-[14.5px] font-semibold tracking-tight">ClipForge</div>
        <div className="text-[10.5px] uppercase tracking-[0.14em] text-ink-500">Studio · local</div>
      </div>
    </div>
  );
}

function Sidebar() {
  const path = usePathname();
  const { data: jobs } = useApi<Job[]>("/jobs?active=true", 2500);
  const { error: healthErr } = useApi<{ ok: boolean }>("/health", 5000);
  const active = jobs?.length ?? 0;
  return (
    <aside className="sticky top-0 flex h-screen w-[228px] shrink-0 flex-col border-r border-ink-850 bg-ink-925 px-3 py-4">
      <Logo />
      <nav className="mt-7 flex flex-col gap-0.5">
        {NAV.map(({ href, label, icon: Icon }) => {
          const on = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={clsx(
                "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13.5px] transition-colors",
                on ? "bg-ink-850 text-ink-50" : "text-ink-400 hover:bg-ink-875 hover:text-ink-100",
              )}
            >
              <Icon className={clsx("h-[17px] w-[17px]", on ? "text-ember-500" : "text-ink-500 group-hover:text-ink-300")} />
              <span className="flex-1">{label}</span>
              {href === "/queue" && active > 0 && (
                <span className="num rounded-md bg-ember-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-ember-300">{active}</span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto space-y-2 px-1">
        <div className="flex items-center gap-2 rounded-lg border border-ink-850 bg-ink-900 px-2.5 py-2 text-[11.5px]">
          <span className={clsx("h-2 w-2 rounded-full", healthErr ? "bg-bad" : "bg-ok")} />
          <span className="text-ink-400">{healthErr ? "Backend offline" : "Backend running"}</span>
          <Cpu className="ml-auto h-3.5 w-3.5 text-ink-600" />
        </div>
        <p className="px-1 text-[11px] leading-snug text-ink-600">
          Runs on this computer. No uploads, no telemetry.
        </p>
      </div>
    </aside>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <FeedbackProvider>
      <div className="flex min-h-screen">
        <Sidebar />
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </FeedbackProvider>
  );
}

export function Page({ children, wide }: { children: ReactNode; wide?: boolean }) {
  return <div className={clsx("mx-auto px-8 py-7", wide ? "max-w-[1600px]" : "max-w-[1280px]")}>{children}</div>;
}
