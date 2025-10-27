"use client"

import { useMemo } from "react"

import { HistoryRun } from "@/lib/a2aClient"
import { Card, CardContent } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import { STATUS_VARIANTS, reportScore, runtimeLabel, timeAgo } from "./history-helpers"

type HistoryTabProps = {
  rows: HistoryRun[]
  loading: boolean
  onRefresh: () => void
  onReRun: (taskId: string) => void
}

export function HistoryTab({ rows, loading, onRefresh, onReRun }: HistoryTabProps) {
  const sortedRows = useMemo(() => {
    return [...rows].sort((a, b) => {
      const aTime = a.finished_at ? new Date(a.finished_at).getTime() : 0
      const bTime = b.finished_at ? new Date(b.finished_at).getTime() : 0
      return bTime - aTime
    })
  }, [rows])

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm text-muted-foreground">
            Runs are stored locally in SQLite and include KPI/RFI snapshots.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={onRefresh} disabled={loading}>
          Refresh
        </Button>
      </div>

      <Card>
        <CardContent className="p-0">
          <ScrollArea className="max-h-[28rem]">
            <div className="divide-y">
              {sortedRows.map((run) => (
                <HistoryRowItem key={run.task_id} run={run} onReRun={onReRun} />
              ))}
              {sortedRows.length === 0 && (
                <div className="p-6 text-sm text-muted-foreground">No completed analyses yet.</div>
              )}
            </div>
          </ScrollArea>
        </CardContent>
      </Card>
    </div>
  )
}

function HistoryRowItem({ run, onReRun }: { run: HistoryRun; onReRun: (taskId: string) => void }) {
  const finishedAgo = run.finished_at ? timeAgo(run.finished_at) : "in progress"

  const score = reportScore(run)

  return (
    <div className="p-4 space-y-3">
      <div className="flex items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="font-medium text-sm">{run.pdf_path ? run.pdf_path.split("/").pop() : run.task_id}</span>
            <Badge variant={STATUS_VARIANTS[run.status] ?? "outline"}>{run.status}</Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            {run.prompt ? run.prompt.slice(0, 120) : "No custom prompt"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="text-right">
            <p className="text-sm font-medium">{score}</p>
            <p className="text-xs text-muted-foreground">Analysis score</p>
          </div>
          <Button size="sm" onClick={() => onReRun(run.task_id)}>
            Re-run
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs text-muted-foreground">
        <div>
          <span className="font-semibold text-foreground block text-sm">Finished</span>
          {finishedAgo}
        </div>
        <div>
          <span className="font-semibold text-foreground block text-sm">Duration</span>
          {runtimeLabel(run)}
        </div>
        <div>
          <span className="font-semibold text-foreground block text-sm">Findings</span>
          {run.findings_count}
        </div>
        <div>
          <span className="font-semibold text-foreground block text-sm">Artifacts</span>
          {run.artifacts_count}
        </div>
      </div>

      <Separator />

      <div className="grid grid-cols-2 md:grid-cols-3 gap-4 text-xs">
        <div>
          <p className="text-muted-foreground mb-1">RFI Components</p>
          <div className="flex flex-wrap gap-1">
            {Object.entries(run.rfi ?? {}).map(([key, value]) => (
              <Badge key={key} variant="outline" className="font-mono text-[11px]">
                {key.toUpperCase()}: {(value as number).toFixed(2)}
              </Badge>
            ))}
            {(!run.rfi || Object.keys(run.rfi).length === 0) && <span className="text-muted-foreground">n/a</span>}
          </div>
        </div>
        <div>
          <p className="text-muted-foreground mb-1">Agents</p>
          <div className="flex flex-wrap gap-1">
            {run.selected_agents.map((agent) => (
              <Badge key={agent} variant="secondary" className="text-[11px]">
                {agent}
              </Badge>
            ))}
          </div>
        </div>
        <div>
          <p className="text-muted-foreground mb-1">Artifacts</p>
          <div className="flex flex-col gap-1">
            {run.artifacts.map((artifact) => (
              <a
                key={artifact.artifact_id}
                href={`/a2a/download/${run.task_id}/${artifact.artifact_id}`}
                className="text-primary hover:underline"
                target="_blank"
                rel="noreferrer"
              >
                {artifact.artifact_id}
              </a>
            ))}
            {run.artifacts.length === 0 && <span className="text-muted-foreground">None</span>}
          </div>
        </div>
      </div>
    </div>
  )
}

