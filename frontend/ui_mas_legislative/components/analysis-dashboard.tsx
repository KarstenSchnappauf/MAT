"use client"

import type React from "react"

import { useState, useEffect, useMemo, useRef } from "react"
import {
  BarChart3,
  AlertTriangle,
  CheckCircle,
  Clock,
  Zap,
  Brain,
  SearchIcon,
  RotateCcw,
  XCircle,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { Separator } from "@/components/ui/separator"
import { AnalysisLogViewer } from "./analysis-log-viewer"
import { useTaskStream, MAX_RECONNECT_ATTEMPTS } from "@/lib/useTaskStream"
import { useToast } from "@/components/ui/toast"
import { a2aClient } from "@/lib/a2aClient"
import { updateSession, loadSession } from "@/lib/sessionManager"
import { useRouter } from "next/navigation"

interface AnalysisResults {
  conflicts: number
  qualityIssues: number
  score: number
  processingTime: number
}

type AgentMeta = {
  id: string
  name: string
  description: string
  icon: React.ReactNode
}

const ALL_AGENT_DEFINITIONS: AgentMeta[] = [
  {
    id: "harmonization-agent",
    name: "Harmonization Agent",
    description: "EU harmonization mode & opening clauses",
    icon: <BarChart3 className="h-4 w-4" />,
  },
  {
    id: "collision-detector",
    name: "Collision Detector",
    description: "Vertical/horizontal/cross-system conflicts",
    icon: <AlertTriangle className="h-4 w-4" />,
  },
  {
    id: "constitution-eu-verifier",
    name: "Constitution/EU Verifier",
    description: "GG Art. 1-146 & EU law compliance",
    icon: <CheckCircle className="h-4 w-4" />,
  },
  {
    id: "fundamental-rights-agent",
    name: "Fundamental Rights",
    description: "Grundrechte Art. 1-19 GG, Verhältnismäßigkeit",
    icon: <Zap className="h-4 w-4" />,
  },
  {
    id: "competence-agent",
    name: "Competence Agent",
    description: "Bund/Länder/EU competence (Art. 30, 70-74 GG)",
    icon: <Brain className="h-4 w-4" />,
  },
  {
    id: "delegation-checker",
    name: "Delegation (Art. 80 GG)",
    description: "Inhalt/Zweck/Ausmaß & Zitiergebot",
    icon: <SearchIcon className="h-4 w-4" />,
  },
  {
    id: "temporal-logic-agent",
    name: "Temporal Logic",
    description: "Lex posterior, transitions, deadlines",
    icon: <Clock className="h-4 w-4" />,
  },
  {
    id: "structure-agent",
    name: "Structure Agent",
    description: "Definitionen, Verweise, Gliederung",
    icon: <BarChart3 className="h-4 w-4" />,
  },
  {
    id: "language-reviewer",
    name: "Language Reviewer",
    description: "Terminologie, Klarheit, Manipulation",
    icon: <SearchIcon className="h-4 w-4" />,
  },
]

type DashboardAgent = AgentMeta & {
  status: "idle" | "running" | "completed" | "error"
  progress: number
}

export function AnalysisDashboard({
  hasDocuments,
  currentTaskId,
  selectedAgents,
}: {
  hasDocuments: boolean
  currentTaskId: string | null
  selectedAgents?: string[] | null
}) {
  const initialAgentState = useMemo(() => {
    const seedIds = selectedAgents && selectedAgents.length > 0 ? selectedAgents : ALL_AGENT_DEFINITIONS.map(agent => agent.id)
    return ALL_AGENT_DEFINITIONS
      .filter(agent => seedIds.includes(agent.id))
      .map(agent => ({ ...agent, status: "idle", progress: 0 }))
  }, [selectedAgents])

  const [agents, setAgents] = useState<DashboardAgent[]>(initialAgentState)
  const [overallProgress, setOverallProgress] = useState(0)
  const [results, setResults] = useState<AnalysisResults>({
    conflicts: 0,
    qualityIssues: 0,
    score: 0,
    processingTime: 0,
  })
  const [logsOpen, setLogsOpen] = useState(false)
  const { addToast } = useToast()
  const completionToastShownRef = useRef(false)
  const router = useRouter()

  // Use SSE hook for real-time updates
  const streamState = useTaskStream(currentTaskId)

  useEffect(() => {
    if (!currentTaskId) {
      return
    }

    const session = loadSession()
    if (session.currentTaskId !== currentTaskId) {
      updateSession({ currentTaskId })
    }

    if (selectedAgents && selectedAgents.length > 0 && session.selectedAgents.join("|") !== selectedAgents.join("|")) {
      updateSession({ selectedAgents })
    }
  }, [currentTaskId, selectedAgents])

  // Listen for backend warnings (e.g., Qdrant not available)
  useEffect(() => {
    const handleBackendWarning = (event: CustomEvent<{ title?: string; message?: string; action?: string }>) => {
      const { title, message, action } = event.detail || {}
      addToast({
        variant: "destructive",
        title: title || "⚠️ System-Warnung",
        description: `${message || "Ein Problem ist aufgetreten"}${action ? `\n\n${action}` : ""}`
      })
    }

    const listener = (event: Event) => {
      handleBackendWarning(event as CustomEvent<{ title?: string; message?: string; action?: string }>)
    }

    window.addEventListener('backend-warning', listener as EventListener)
    return () => window.removeEventListener('backend-warning', listener as EventListener)
  }, [addToast])

  useEffect(() => {
    setAgents(initialAgentState)
  }, [initialAgentState])

  useEffect(() => {
    if (streamState.selectedAgents && streamState.selectedAgents.length > 0) {
      const streamSubset = new Set(streamState.selectedAgents)
      setAgents(prev => {
        const existing = new Map(prev.map(agent => [agent.id, agent]))
        return ALL_AGENT_DEFINITIONS
          .filter(agent => streamSubset.has(agent.id))
          .map(agent => existing.get(agent.id) ?? { ...agent, status: "idle", progress: 0 })
      })
    }
  }, [streamState.selectedAgents])

  useEffect(() => {
    if (streamState.agents.length > 0) {
      setAgents(prevAgents => {
        const agentMetaMap = new Map(ALL_AGENT_DEFINITIONS.map(agent => [agent.id, agent]))
        const base = prevAgents.length > 0 ? prevAgents : initialAgentState
        return base.map(agent => {
          const streamAgent = streamState.agents.find(sa => sa.id === agent.id)
          if (streamAgent) {
            return {
              ...agent,
              status: streamAgent.status as DashboardAgent["status"],
              progress: streamAgent.progress,
            }
          }
          return agentMetaMap.has(agent.id) ? agent : { ...agent, status: "idle", progress: 0 }
        })
      })
    }
  }, [streamState.agents, initialAgentState])

  // Update KPIs from stream state
  useEffect(() => {
    setResults(prev => ({
      conflicts: streamState.kpis.conflicts,
      qualityIssues: streamState.kpis.qualityIssues,
      score: streamState.kpis.score,
      processingTime: prev.processingTime,
    }))
  }, [streamState.kpis])

  useEffect(() => {
    if (!streamState.completion) return

    const completion = streamState.completion

    setResults({
      conflicts: completion.kpis?.conflicts ?? streamState.kpis.conflicts,
      qualityIssues: completion.kpis?.qualityIssues ?? streamState.kpis.qualityIssues,
      score: completion.kpis?.score ?? streamState.kpis.score,
      processingTime: completion.duration_seconds ?? 0,
    })
  }, [streamState.completion, streamState.kpis])

  // React to task lifecycle events
  useEffect(() => {
    if (!streamState.lastEvent) return

    if (streamState.lastEvent.type === "task_started") {
      completionToastShownRef.current = false
      setOverallProgress(0)
      setResults({ conflicts: 0, qualityIssues: 0, score: 0, processingTime: 0 })
      setAgents((prev) =>
        prev.map((agent) => ({
          ...agent,
          status: "idle",
          progress: 0,
        })),
      )
      updateSession({ status: "analyzing" })
      return
    }

    if (streamState.lastEvent.type === "completed") {
      const data = streamState.lastEvent.data || {}
      const success = data.success !== false
      const durationSeconds = data.duration_seconds ?? 0

      setOverallProgress(100)
      setAgents((prev) =>
        prev.map((agent) => ({
          ...agent,
          status: success ? "completed" : "error",
          progress: 100,
        })),
      )

      updateSession({
        status: success ? "completed" : "error",
      })

      // Update final KPIs from completion data
      if (data.kpis) {
        setResults({
          conflicts: data.kpis.conflicts ?? 0,
          qualityIssues: data.kpis.qualityIssues ?? 0,
          score: data.kpis.score ?? 0,
          processingTime: durationSeconds,
        })
      } else {
        setResults((prev) => ({
          ...prev,
          processingTime: durationSeconds,
        }))
      }

      if (!completionToastShownRef.current) {
        const minutes = durationSeconds > 0 ? `${(durationSeconds / 60).toFixed(1)} Min.` : "--"
        addToast({
          variant: success ? "default" : "destructive",
          title: success ? "✅ Analyse erfolgreich abgeschlossen" : "❌ Analyse fehlgeschlagen",
          description: success
            ? `${data.findings_count ?? 0} Findings · ${data.artifacts_count ?? 0} Artefakte · Laufzeit ${minutes}`
            : "Bitte prüfen Sie die Logs, um die Ursache zu ermitteln.",
        })
        completionToastShownRef.current = true
      }

      // Trigger artifacts reload after short delay
      if (currentTaskId && (data.artifacts_count ?? 0) > 0) {
        setTimeout(() => {
          // Trigger a custom event that ArtifactViewer can listen to
          window.dispatchEvent(new CustomEvent('task-completed', { detail: { taskId: currentTaskId } }))
        }, 500)
      }
    }

    if (streamState.lastEvent.type === "artifacts_ready") {
      // Trigger artifacts reload
      if (currentTaskId) {
        window.dispatchEvent(new CustomEvent('artifacts-ready', { detail: { taskId: currentTaskId } }))
      }
    }
  }, [streamState.lastEvent, currentTaskId, addToast])

  const resetAnalysis = () => {
    setOverallProgress(0)
    setResults({ conflicts: 0, qualityIssues: 0, score: 0, processingTime: 0 })
    setAgents((prev) =>
      prev.map((agent) => ({
        ...agent,
        status: "idle",
        progress: 0,
      })),
    )
    updateSession({ status: "idle" })
  }

  const handleCancelAnalysis = async () => {
    if (!currentTaskId) return

    try {
      const result = await a2aClient.cancelTask(currentTaskId)

      if (result.status === "not_found") {
        addToast({
          variant: "destructive",
          title: "Aktueller Task nicht gefunden",
          description: "Der Auftrag existiert nicht mehr oder wurde bereits beendet."
        })
        updateSession({ status: "idle", currentTaskId: null })
        localStorage.removeItem("currentTaskId")
        resetAnalysis()
        return
      }

      if (result.status === "not_running") {
        addToast({
          variant: "default",
          title: "Analyse bereits gestoppt",
          description: "Der Auftrag war nicht mehr aktiv."
        })
        updateSession({ status: "idle", currentTaskId: null })
        localStorage.removeItem("currentTaskId")
        resetAnalysis()
        return
      }

      if (result.status === "not_running") {

      } else {
        addToast({
          variant: "default",
          title: "Analyse abgebrochen",
          description: "Die Analyse wurde gestoppt"
        })
      }

      updateSession({ status: "idle", currentTaskId: null })
      localStorage.removeItem("currentTaskId")

      resetAnalysis()
    } catch (error) {
      console.error("Failed to cancel task:", error)
      addToast({
        variant: "destructive",
        title: "Abbruch fehlgeschlagen",
        description: error instanceof Error ? error.message : "Unbekannter Fehler"
      })
    }
  }

  // Calculate overall progress
  useEffect(() => {
    if (streamState.workflowTotal > 0) {
      const percent = Math.min(
        100,
        Math.max(
          streamState.lastWorkflowPercent,
          (streamState.workflowStep / streamState.workflowTotal) * 100,
        ),
      )
      setOverallProgress(percent)
    } else if (agents.length > 0) {
      const totalProgress = agents.reduce((sum, agent) => sum + agent.progress, 0)
      const avgProgress = totalProgress / agents.length
      setOverallProgress(avgProgress)
    }
  }, [agents, streamState.workflowStep, streamState.workflowTotal, streamState.lastWorkflowPercent])

  const isAnalyzing = currentTaskId !== null && streamState.connected
  const awaitingDocuments = !hasDocuments
  const completion = streamState.completion
  const succeeded = completion?.success === true
  const failed = completion?.success === false

  const summaryItems = completion
    ? [
        {
          label: "Findings",
          value: completion.findings_count ?? results.conflicts,
        },
        {
          label: "Artifacts",
          value: completion.artifacts_count ?? 0,
        },
        {
          label: "Score",
          value:
            completion.kpis?.score !== undefined
              ? `${completion.kpis.score}%`
              : results.score > 0
                ? `${results.score}%`
                : "--",
        },
        {
          label: "Dauer",
          value:
            completion.duration_seconds !== undefined
              ? `${(completion.duration_seconds / 60).toFixed(1)} Min.`
              : results.processingTime > 0
                ? `${(results.processingTime / 60).toFixed(1)} Min.`
                : "--",
        },
      ]
    : []

  const getStatusColor = (status: string) => {
    switch (status) {
      case "running":
        return "bg-primary text-primary-foreground"
      case "completed":
        return "bg-green-500 text-white"
      case "error":
        return "bg-destructive text-destructive-foreground"
      default:
        return "bg-muted text-muted-foreground"
    }
  }

  const getStatusText = (status: string) => {
    switch (status) {
      case "running":
        return "Running"
      case "completed":
        return "Completed"
      case "error":
        return "Error"
      default:
        return "Idle"
    }
  }

  return (
    <div className="space-y-6">
      {/* Analysis Control */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <BarChart3 className="h-5 w-5" />
            Analysis Control
          </CardTitle>
          <CardDescription>Control the multi-agent analysis process</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="space-y-1">
                <span className="text-sm font-medium">Overall Progress</span>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Clock className="h-3 w-3" />
                  <span>
                    {isAnalyzing
                      ? "Analysis in progress..."
                      : succeeded
                        ? "Analysis completed successfully"
                        : failed
                          ? "Analysis finished with errors"
                          : overallProgress === 100
                            ? "Analysis completed"
                            : "Ready to analyze"}
                  </span>
                </div>
                {streamState.workflowTotal > 0 && (
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <span>
                      Step {Math.min(streamState.workflowStep, streamState.workflowTotal)} of {streamState.workflowTotal}
                    </span>
                    <span>•</span>
                    <span>{overallProgress.toFixed(1)}%</span>
                  </div>
                )}
              </div>
              <Badge variant={isAnalyzing ? "default" : succeeded ? "secondary" : failed ? "destructive" : overallProgress === 100 ? "secondary" : "outline"}>
                {isAnalyzing ? "Running" : succeeded ? "Completed" : failed ? "Error" : overallProgress === 100 ? "Completed" : "Ready"}
              </Badge>
            </div>

            <Progress value={overallProgress} className="h-3" />

            <div className="flex gap-2">
              {isAnalyzing && (
                <Button onClick={handleCancelAnalysis} variant="destructive" size="lg">
                  <XCircle className="h-4 w-4 mr-2" />
                  Cancel Analysis
                </Button>
              )}
              
              {overallProgress > 0 && !isAnalyzing && (
                <Button onClick={resetAnalysis} variant="outline" size="lg">
                  <RotateCcw className="h-4 w-4 mr-2" />
                  Reset
                </Button>
              )}
            </div>

            {awaitingDocuments && (
              <p className="text-sm text-muted-foreground text-center py-2">
                Upload a document to enable the analysis controls.
              </p>
            )}

            {!awaitingDocuments && !currentTaskId && (
              <p className="text-sm text-muted-foreground text-center py-2">
                Upload complete. Click &quot;Start Analysis&quot; in the uploader to begin.
              </p>
            )}
            
            {streamState.reconnecting && (
              <p className="text-sm text-yellow-600 text-center py-2">
                Reconnecting... (Attempt {Math.min(streamState.reconnectAttempts + 1, MAX_RECONNECT_ATTEMPTS)} / {MAX_RECONNECT_ATTEMPTS})
              </p>
            )}

            {streamState.error && !streamState.reconnecting && (
              <p className="text-sm text-destructive text-center py-2">
                Error: {streamState.error}
              </p>
            )}

            <AnalysisLogViewer
              logs={streamState.logs}
              isLive={streamState.connected}
              open={logsOpen}
              onOpenChange={setLogsOpen}
            />
          </div>
        </CardContent>
      </Card>

      {/* Agent Status */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Zap className="h-5 w-5" />
            Agent Status
          </CardTitle>
          <CardDescription>Real-time status of analysis agents</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            {agents.map((agent, index) => (
              <div key={agent.id}>
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-3">
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-muted">{agent.icon}</div>
                    <div>
                      <p className="text-sm font-medium">{agent.name}</p>
                      <p className="text-xs text-muted-foreground">{agent.description}</p>
                    </div>
                  </div>
                  <Badge className={getStatusColor(agent.status)}>{getStatusText(agent.status)}</Badge>
                </div>
                <Progress value={agent.progress} className="h-2" />
                {index < agents.length - 1 && <Separator className="mt-4" />}
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Results Dashboard */}
      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">Total Conflicts</CardTitle>
            <AlertTriangle className="h-4 w-4 text-destructive" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-destructive">{results.conflicts}</div>
            <p className="text-xs text-muted-foreground">Legal conflicts detected</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">Quality Issues</CardTitle>
            <AlertTriangle className="h-4 w-4 text-chart-4" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-chart-4">{results.qualityIssues}</div>
            <p className="text-xs text-muted-foreground">Formal gaps identified</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium">Analysis Score</CardTitle>
            <CheckCircle className="h-4 w-4 text-primary" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-primary">{results.score > 0 ? `${results.score}%` : "--"}</div>
            <p className="text-xs text-muted-foreground">Overall quality rating</p>
          </CardContent>
        </Card>
      </div>

      {completion && (
        <div className="grid gap-2 rounded-md border bg-muted/40 p-3 text-sm">
          <div className="font-semibold text-foreground">Final Summary</div>
          <div className="grid gap-2 md:grid-cols-2 lg:grid-cols-4">
            {summaryItems.map((item) => (
              <div key={item.label} className="rounded-md bg-background px-3 py-2 shadow-sm">
                <p className="text-xs text-muted-foreground">{item.label}</p>
                <p className="text-sm font-medium text-foreground">{item.value}</p>
              </div>
            ))}
          </div>
          <div className="flex gap-2 pt-1">
            <Button size="sm" variant="outline" onClick={() => router.push("/settings?tab=history")}>History öffnen</Button>
            <Button
              size="sm"
              onClick={() => {
                if (completion?.kpis) {
                  addToast({
                    variant: "outline",
                    title: "KPI-Details",
                    description: `Konflikte ${completion.kpis.conflicts ?? 0} · Quality ${completion.kpis.qualityIssues ?? 0}`,
                  })
                }
              }}
            >
              KPI anzeigen
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
