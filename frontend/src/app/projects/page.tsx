"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Plus, FolderOpen, Search } from "lucide-react";
import { Page } from "@/components/shell";
import { Button, Card, EmptyState, ErrorNote, PageHeader, Segmented, Spinner } from "@/components/ui";
import { ProjectCard } from "@/components/project-card";
import { useApi } from "@/lib/hooks";
import type { Project } from "@/lib/api";

export default function Projects() {
  const { data, error } = useApi<Project[]>("/projects", (d) => (d?.some((p) => p.status === "processing") ? 2000 : 10000));
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "processing" | "ready" | "gaming">("all");
  const list = useMemo(() => {
    let l = data ?? [];
    if (q) l = l.filter((p) => p.name.toLowerCase().includes(q.toLowerCase()));
    if (filter === "processing") l = l.filter((p) => p.status === "processing");
    if (filter === "ready") l = l.filter((p) => p.status === "ready");
    if (filter === "gaming") l = l.filter((p) => p.settings?.gaming_mode);
    return l;
  }, [data, q, filter]);
  return (
    <Page>
      <PageHeader
        title="My projects"
        subtitle={data ? `${data.length} project${data.length === 1 ? "" : "s"} saved on this computer` : undefined}
        actions={<Link href="/new"><Button variant="primary" icon={<Plus className="h-4 w-4" />}>New project</Button></Link>}
      />
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Spinner />}
      {data && data.length === 0 && (
        <Card><EmptyState icon={<FolderOpen className="h-6 w-6" />} title="No projects yet"
          action={<Link href="/new"><Button variant="primary">Create a project</Button></Link>}>
          Projects keep the original video, transcript, analysis, clips and export history.
        </EmptyState></Card>
      )}
      {data && data.length > 0 && (
        <>
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="relative w-72">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" />
              <input className="field pl-9 py-1.5" placeholder="Search projects" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Segmented value={filter} onChange={setFilter} size="sm" options={[
              { value: "all", label: "All" }, { value: "ready", label: "Ready" },
              { value: "processing", label: "Processing" }, { value: "gaming", label: "Gaming" },
            ]} />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {list.map((p) => <ProjectCard key={p.id} p={p} />)}
          </div>
        </>
      )}
    </Page>
  );
}
