// I'll remove the now-unneeded local timeAgo helper definition.
"use client"

import { useCallback, useEffect, useMemo, useState } from "react"

import { HistoryFilters, HistoryRun, a2aClient } from "@/lib/a2aClient"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Card, CardContent } from "@/components/ui/card"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import { STATUS_VARIANTS, reportScore, runtimeLabel, timeAgo } from "./history-helpers"

const PAGE_SIZE = 15

const STATUS_OPTIONS = [
  { label: "All", value: "all" },
  { label: "Succeeded", value: "succeeded" },
  { label: "Failed", value: "failed" },
  { label: "Running", value: "running" },
  { label: "Queued", value: "queued" },
]

export function HistoryPanel({ onReRun }: { onReRun: (taskId: string) => void }) {
  const [rows, setRows] = useState<HistoryRun[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [query, setQuery] = useState("")
  const [page, setPage] = useState(0)

  const loadHistory = useCallback(async (filters: Partial<HistoryFilters> = {}) => {
    setLoading(true)
    setError(null)
    try {
      const response = await a2aClient.getHistory({ limit: 250, ...filters })
      setRows(response.analyses ?? [])
      setPage(0)
    } catch (err) {
      console.error("Failed to load history", err)
      setError(err instanceof Error ? err.message : "Failed to load history")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadHistory()
  }, [loadHistory])

  useEffect(() => {
    setPage(0)
  }, [statusFilter, query])

  const filteredRows = useMemo(() => {
    const queryLower = query.trim().toLowerCase()
    return rows.filter((run) => {
      const statusMatches = statusFilter === "all" ? true : run.status === statusFilter
      const queryMatches = queryLower
        ? [run.task_id, run.prompt ?? "", run.pdf_path ?? ""].some((field) =>
            field.toLowerCase().includes(queryLower),
          )
        : true
      return statusMatches && queryMatches
    })
  }, [rows, statusFilter, query])

  const pageSlice = useMemo(() => {
    const start = page * PAGE_SIZE
    return filteredRows.slice(start, start + PAGE_SIZE)
  }, [filteredRows, page])

  const summary = useMemo(() => {
    if (rows.length === 0) {
      return { total: 0, avgScore: "--", succeeded: 0, failed: 0 }
    }
    const numericScores = rows
      .map((run) => (typeof run.kpis?.score === "number" && Number.isFinite(run.kpis.score) ? run.kpis.score : null))
      .filter((score): score is number => score !== null)
    const avgScore = numericScores.length > 0 ? `${(numericScores.reduce((a, b) => a + b, 0) / numericScores.length).toFixed(1)}%` : "--"
    return {
      total: rows.length,
      avgScore,
      succeeded: rows.filter((run) => run.status === "succeeded").length,
      failed: rows.filter((run) => run.status === "failed").length,
    }
  }, [rows])

  const handleRefresh = () => {
    loadHistory(statusFilter !== "all" ? { status: statusFilter } : {})
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Input
          placeholder="Search by task id, prompt, or file"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="max-w-sm"
        />
        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger className="w-40">
            <SelectValue placeholder="Status" />
          </SelectTrigger>
          <SelectContent>
            {STATUS_OPTIONS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button variant="outline" size="sm" onClick={handleRefresh} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </Button>
      </div>

      <Card>
        <CardContent className="p-4">
          <div className="flex flex-wrap gap-6 text-sm">
            <div>
              <p className="text-muted-foreground">Total Runs</p>
              <p className="text-lg font-semibold">{summary.total}</p>
            </div>
            <div>
              <p className="text-muted-foreground">Average Score</p>
              <p className="text-lg font-semibold">{summary.avgScore}</p>
            </div>
            <div>
              <p className="text-muted-foreground">Succeeded</p>
              <p className="text-lg font-semibold">{summary.succeeded}</p>
            </div>
            <div>
              <p className="text-muted-foreground">Failed</p>
              <p className="text-lg font-semibold">{summary.failed}</p>
            </div>
          </div>
        </CardContent>
      </Card>

      {error && <div className="text-sm text-destructive">{error}</div>}

      <Card>
        <CardContent className="p-0">
          <ScrollArea className="max-h-[28rem]">
            <div className="divide-y">
              {pageSlice.map((run) => (
                <HistoryRow key={run.task_id} run={run} onReRun={onReRun} />
              ))}
              {pageSlice.length === 0 && !loading && (
                <div className="p-6 text-sm text-muted-foreground">No analyses match your filters.</div>
              )}
              {loading && (
                <div className="p-6 text-sm text-muted-foreground">Loading history…</div>
              )}
            </div>
          </ScrollArea>
        </CardContent>
      </Card>

      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>
          Showing {filteredRows.length === 0 ? 0 : page * PAGE_SIZE + 1}-
          {Math.min(filteredRows.length, (page + 1) * PAGE_SIZE)} of {filteredRows.length}
        </span>
        <div className="space-x-2">
          <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.max(0, p - 1))} disabled={page === 0}>
            Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setPage((p) => ((p + 1) * PAGE_SIZE >= filteredRows.length ? p : p + 1))}
            disabled={(page + 1) * PAGE_SIZE >= filteredRows.length}
          >
            Next
          </Button>
        </div>
      </div>
    </div>
  )
}

function HistoryRow({ run, onReRun }: { run: HistoryRun; onReRun: (taskId: string) => void }) {
  const finishedLabel = timeAgo(run.finished_at)

  return (
    <div className="p-4 space-y-3">
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="font-medium text-sm">{run.pdf_path ? run.pdf_path.split("/").pop() : run.task_id}</span>
            <Badge variant={STATUS_VARIANTS[run.status] ?? "outline"}>{run.status}</Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            {run.prompt ? run.prompt.slice(0, 140) : "No custom prompt"}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right">
            <p className="text-sm font-semibold">{reportScore(run)}</p>
            <p className="text-xs text-muted-foreground">Analysis score</p>
          </div>
          <Button size="sm" onClick={() => onReRun(run.task_id)}>
            Re-run
          </Button>
        </div>
      </div>

      <div className="grid gap-3 text-xs text-muted-foreground md:grid-cols-4">
        <div>
          <span className="block text-foreground font-semibold text-sm">Finished</span>
          {finishedLabel}
        </div>
        <div>
          <span className="block text-foreground font-semibold text-sm">Duration</span>
          {runtimeLabel(run)}
        </div>
        <div>
          <span className="block text-foreground font-semibold text-sm">Findings</span>
          {run.findings_count}
        </div>
        <div>
          <span className="block text-foreground font-semibold text-sm">Artifacts</span>
          {run.artifacts_count}
        </div>
      </div>

      <Separator />

      <div className="grid gap-4 text-xs md:grid-cols-2">
        <div>
          <p className="text-muted-foreground mb-1">RFI components</p>
          <div className="flex flex-wrap gap-1">
            {run.rfi && Object.keys(run.rfi).length > 0 ? (
              Object.entries(run.rfi).map(([key, value]) => (
                <Badge key={key} variant="outline" className="font-mono text-[11px]">
                  {key.toUpperCase()}: {(value as number).toFixed(2)}
                </Badge>
              ))
            ) : (
              <span className="text-muted-foreground">n/a</span>
            )}
          </div>
        </div>
        <div>
          <p className="text-muted-foreground mb-1">Artifacts</p>
          <div className="flex flex-col gap-1">
            {run.artifacts.length > 0 ? (
              run.artifacts.map((artifact) => (
                <a
                  key={artifact.artifact_id}
                  href={`/a2a/download/${run.task_id}/${artifact.artifact_id}`}
                  className="text-primary hover:underline"
                  target="_blank"
                  rel="noreferrer"
                >
                  {artifact.artifact_id}
                </a>
              ))
            ) : (
              <span className="text-muted-foreground">None</span>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
