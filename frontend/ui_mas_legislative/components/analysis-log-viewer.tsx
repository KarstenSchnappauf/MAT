"use client"

import { useMemo, useState } from "react"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Terminal, ChevronDown, ChevronUp, Copy, Check } from "lucide-react"
import type { TaskLogEntry } from "@/lib/useTaskStream"

type AnalysisLogViewerProps = {
  logs: TaskLogEntry[]
  isLive: boolean
  open: boolean
  onOpenChange: (open: boolean) => void
}

function formatTimestamp(ts?: string) {
  if (!ts) return null
  const date = new Date(ts)
  if (Number.isNaN(date.getTime())) {
    return null
  }
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
}

export function AnalysisLogViewer({ logs, isLive, open, onOpenChange }: AnalysisLogViewerProps) {
  const formattedCount = useMemo(() => logs.length.toLocaleString("de-DE"), [logs.length])
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      if (!navigator?.clipboard?.writeText) {
        throw new Error("Clipboard API not available")
      }

      const text = logs
        .map((entry) => {
          const ts = entry.ts ? formatTimestamp(entry.ts) : null
          return ts ? `[${ts}] ${entry.text}` : entry.text
        })
        .join("\n")

      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch (err) {
      console.warn("Failed to copy logs:", err)
    }
  }

  return (
    <Collapsible
      open={open}
      onOpenChange={onOpenChange}
      className="rounded-lg border border-border/60 bg-muted/10"
    >
      <div className="flex items-center gap-2">
        <CollapsibleTrigger className="flex-1">
          <div className="flex w-full items-center justify-between rounded-md px-3 py-2 text-left hover:bg-muted">
            <div className="flex items-center gap-2">
              <Terminal className="h-4 w-4" />
              <span className="text-sm font-medium">CLI Analysis Logs</span>
              {isLive && <span className="text-xs text-primary">Live</span>}
            </div>
            {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </div>
        </CollapsibleTrigger>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-8 gap-1 rounded-md px-2 text-xs text-muted-foreground hover:text-foreground"
          disabled={logs.length === 0}
          onClick={() => void handleCopy()}
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>

      <CollapsibleContent className="px-3 pb-3">
        {logs.length === 0 ? (
          <div className="flex h-32 items-center justify-center rounded-md border border-dashed border-border/50 bg-background/60">
            <p className="text-xs text-muted-foreground text-center px-6">
              Live CLI logs from ./monitor-analysis.sh appear here once an analysis emits output. Start an analysis to watch
              events in real time.
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>{formattedCount} log entries</span>
              <Button
                variant="link"
                size="sm"
                className="h-auto p-0 text-xs"
                onClick={() => onOpenChange(false)}
              >
                Hide
              </Button>
            </div>
            <div className="rounded-md border border-border bg-background shadow-inner">
              <ScrollArea className="h-64 rounded-md">
                <div className="space-y-1 p-3 font-mono text-xs">
                  {logs.map((entry) => (
                    <LogLine key={entry.id} timestamp={entry.ts} text={entry.text} />
                  ))}
                </div>
              </ScrollArea>
            </div>
          </div>
        )}
      </CollapsibleContent>
    </Collapsible>
  )
}

function LogLine({ timestamp, text }: { timestamp?: string; text: string }) {
  const formatted = formatTimestamp(timestamp)
  return (
    <div className="flex gap-3 whitespace-pre-wrap leading-relaxed text-foreground/90">
      {formatted && <span className="text-[10px] uppercase tracking-wide text-muted-foreground/70">{formatted}</span>}
      <span>{text}</span>
    </div>
  )
}


