import { HistoryRun } from "@/lib/a2aClient"

export const STATUS_VARIANTS: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  succeeded: "default",
  failed: "destructive",
  running: "secondary",
  queued: "outline",
}

export function runtimeLabel(run: HistoryRun) {
  if (!run.duration_seconds) return "n/a"
  return `${(run.duration_seconds / 60).toFixed(1)} min`
}

export function reportScore(run: HistoryRun) {
  const score = run.kpis?.score
  if (typeof score === "number" && Number.isFinite(score)) {
    return `${score}%`
  }
  return "--"
}

export function timeAgo(value?: string) {
  if (!value) return "just now"

  const timestamp = new Date(value).getTime()
  if (!Number.isFinite(timestamp)) return "just now"

  const diffMs = Date.now() - timestamp
  if (diffMs < 0) return "just now"

  const seconds = Math.floor(diffMs / 1000)
  if (seconds < 60) return `${seconds}s ago`

  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`

  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`

  const days = Math.floor(hours / 24)
  if (days < 7) return `${days}d ago`

  const weeks = Math.floor(days / 7)
  if (weeks < 4) return `${weeks}w ago`

  const months = Math.floor(days / 30)
  if (months < 12) return `${months}mo ago`

  const years = Math.floor(days / 365)
  return `${years}y ago`
}

