"use client";
import Link from "next/link";
import { Plus, Film, Scissors, HardDrive, Clock3, ArrowRight, Sparkles } from "lucide-react";
import { Page } from "@/components/shell";
import { Button, Card, EmptyState, PageHeader, SectionTitle, Spinner, ErrorNote } from "@/components/ui";
import { ProjectCard } from "@/components/project-card";
import { JobRow } from "@/components/jobs";
import { useApi } from "@/lib/hooks";
import type { Stats } from "@/lib/api";
import { fmtBytes } from "@/lib/format";
import { AutopilotStart } from "@/components/autopilot-start";

function Stat({ icon: Icon, label, value, sub }: { icon: typeof Film; label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 text-[12px] text-ink-400">
        <Icon className="h-3.5 w-3.5" />
        {label}
      </div>
      <div className="mt-2.5 text-[26px] font-semibold leading-none tabular-nums tracking-tight">{value}</div>
      {sub && <div className="mt-2 text-[12px] text-ink-500">{sub}</div>}
    </Card>
  );
}

export default function Dashboard() {
  const { data, error, reload } = useApi<Stats>("/stats", (d) => (d?.active_jobs.length ? 2000 : 8000));
  return (
    <Page>
      <PageHeader
        title="Dashboard"
        subtitle="Turn long videos and livestreams into short clips — entirely on this computer."
        actions={
          <Link href="/new">
            <Button variant="primary" size="lg" icon={<Plus className="h-4 w-4" />}>New project</Button>
          </Link>
        }
      />
      <div className="mb-8"><AutopilotStart /></div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Spinner />}
      {data && (
        <div className="space-y-8 animate-in">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat icon={Film} label="Videos processed" value={data.videos_processed}
              sub={`${data.hours_processed.toFixed(1)} hours of footage`} />
            <Stat icon={Scissors} label="Clips generated" value={data.clips_generated}
              sub={`${data.clips_selected} selected · ${data.exports} exported`} />
            <Stat icon={Clock3} label="Processing jobs" value={data.active_jobs.length}
              sub={data.active_jobs.length ? "running or queued" : "queue is idle"} />
            <Stat icon={HardDrive} label="Storage used" value={fmtBytes(data.storage.projects + data.storage.exports)}
              sub={`${fmtBytes(data.storage.disk_free)} free on disk`} />
          </div>

          {data.active_jobs.length > 0 && (
            <section>
              <SectionTitle action={<Link href="/queue" className="text-[12.5px] text-ink-400 hover:text-ember-400">Open queue</Link>}>
                Processing now
              </SectionTitle>
              <div className="space-y-2">
                {data.active_jobs.slice(0, 4).map((j) => <JobRow key={j.id} job={j} onChange={reload} />)}
              </div>
            </section>
          )}

          <section>
            <SectionTitle action={data.recent_projects.length > 0 && (
              <Link href="/projects" className="inline-flex items-center gap-1 text-[12.5px] text-ink-400 hover:text-ember-400">
                All projects <ArrowRight className="h-3 w-3" />
              </Link>
            )}>Recent projects</SectionTitle>
            {data.recent_projects.length === 0 ? (
              <Card>
                <EmptyState
                  icon={<Sparkles className="h-6 w-6" />}
                  title="Create your first project"
                  action={<Link href="/new"><Button variant="primary" icon={<Plus className="h-4 w-4" />}>New project</Button></Link>}
                >
                  Paste a YouTube link, drop in a video file, or point to a livestream recording. ClipForge transcribes it,
                  finds the strongest moments and cuts vertical shorts with captions.
                </EmptyState>
              </Card>
            ) : (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {data.recent_projects.map((p) => <ProjectCard key={p.id} p={p} />)}
              </div>
            )}
          </section>

          <section className="grid gap-3 md:grid-cols-3">
            {[
              ["1. Import", "YouTube link, local file, or a multi-hour stream recording."],
              ["2. Review", "AI-ranked moments with reasons, transcripts and titles. Keep the good ones."],
              ["3. Edit & export", "Reframe to 9:16, style captions, trim, and export MP4s."],
            ].map(([t, d]) => (
              <div key={t} className="rounded-lg border border-dashed border-ink-800 px-4 py-3.5">
                <div className="text-[13px] font-medium text-ink-200">{t}</div>
                <div className="mt-1 text-[12.5px] text-ink-500">{d}</div>
              </div>
            ))}
          </section>
        </div>
      )}
    </Page>
  );
}
