"use client"

import type React from "react"

import { useState, useEffect } from "react"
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
import { useTaskStream } from "@/lib/useTaskStream"
import { a2aClient } from "@/lib/a2aClient"
import { useToast } from "@/components/ui/toast"

interface AnalysisAgent {
  id: string
  name: string
  status: "idle" | "running" | "completed" | "error"
  progress: number
  description: string
  icon: React.ReactNode
}

interface AnalysisResults {
  conflicts: number
  qualityIssues: number
  score: number
  processingTime: number
}

export function AnalysisDashboard({
  hasDocuments,
  currentTaskId,
}: {
  hasDocuments: boolean
  currentTaskId: string | null
}) {
  const [overallProgress, setOverallProgress] = useState(0)
  const [results, setResults] = useState<AnalysisResults>({
    conflicts: 0,
    qualityIssues: 0,
    score: 0,
    processingTime: 0,
  })
  const { addToast } = useToast()

  // Use SSE hook for real-time updates
  const streamState = useTaskStream(currentTaskId)

  const [agents, setAgents] = useState<AnalysisAgent[]>([
    {
      id: "harmonization-agent",
      name: "Harmonization Agent",
      status: "idle",
      progress: 0,
      description: "EU harmonization mode & opening clauses",
      icon: <BarChart3 className="h-4 w-4" />,
    },
    {
      id: "collision-detector",
      name: "Collision Detector",
      status: "idle",
      progress: 0,
      description: "Vertical/horizontal/cross-system conflicts",
      icon: <AlertTriangle className="h-4 w-4" />,
    },
    {
      id: "constitution-eu-verifier",
      name: "Constitution/EU Verifier",
      status: "idle",
      progress: 0,
      description: "GG Art. 1-146 & EU law compliance",
      icon: <CheckCircle className="h-4 w-4" />,
    },
    {
      id: "fundamental-rights-agent",
      name: "Fundamental Rights",
      status: "idle",
      progress: 0,
      description: "Grundrechte Art. 1-19 GG, Verhältnismäßigkeit",
      icon: <Zap className="h-4 w-4" />,
    },
    {
      id: "competence-agent",
      name: "Competence Agent",
      status: "idle",
      progress: 0,
      description: "Bund/Länder/EU competence (Art. 30, 70-74 GG)",
      icon: <Brain className="h-4 w-4" />,
    },
    {
      id: "delegation-checker",
      name: "Delegation (Art. 80 GG)",
      status: "idle",
      progress: 0,
      description: "Inhalt/Zweck/Ausmaß & Zitiergebot",
      icon: <SearchIcon className="h-4 w-4" />,
    },
    {
      id: "temporal-logic-agent",
      name: "Temporal Logic",
      status: "idle",
      progress: 0,
      description: "Lex posterior, transitions, deadlines",
      icon: <Clock className="h-4 w-4" />,
    },
    {
      id: "structure-agent",
      name: "Structure Agent",
      status: "idle",
      progress: 0,
      description: "Definitionen, Verweise, Gliederung",
      icon: <BarChart3 className="h-4 w-4" />,
    },
    {
      id: "language-reviewer",
      name: "Language Reviewer",
      status: "idle",
      progress: 0,
      description: "Terminologie, Klarheit, Manipulation",
      icon: <SearchIcon className="h-4 w-4" />,
    },
  ])

  // Update agents from stream state
  useEffect(() => {
    if (streamState.agents.length > 0) {
      setAgents(prevAgents => 
        prevAgents.map(agent => {
          const streamAgent = streamState.agents.find(sa => sa.id === agent.id)
          if (streamAgent) {
            return { ...agent, status: streamAgent.status, progress: streamAgent.progress }
          }
          return agent
        })
      )
    }
  }, [streamState.agents])

  // Update KPIs from stream state
  useEffect(() => {
    setResults({
      conflicts: streamState.kpis.conflicts,
      qualityIssues: streamState.kpis.qualityIssues,
      score: streamState.kpis.score,
      processingTime: 0,
    })
  }, [streamState.kpis])

  // React to task lifecycle events
  useEffect(() => {
    if (!streamState.lastEvent) return

    if (streamState.lastEvent.type === "task_started") {
      setOverallProgress(0)
      setResults({ conflicts: 0, qualityIssues: 0, score: 0, processingTime: 0 })
      setAgents((prev) =>
        prev.map((agent) => ({
          ...agent,
          status: "idle",
          progress: 0,
        })),
      )
      return
    }

    if (streamState.lastEvent.type === "completed") {
      const success =
        typeof (streamState.lastEvent.data as { success?: boolean } | undefined)?.success === "boolean"
          ? (streamState.lastEvent.data as { success?: boolean }).success !== false
          : true

      setOverallProgress(100)
      setAgents((prev) =>
        prev.map((agent) => ({
          ...agent,
          status: success ? "completed" : "error",
          progress: 100,
        })),
      )
    }
  }, [streamState.lastEvent])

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
      } else {
        addToast({
          variant: "default",
          title: "Analyse abgebrochen",
          description: "Die Analyse wurde gestoppt"
        })
      }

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
    const totalProgress = agents.reduce((sum, agent) => sum + agent.progress, 0)
    const avgProgress = totalProgress / agents.length
    setOverallProgress(avgProgress)
  }, [agents])

  const isAnalyzing = currentTaskId !== null && streamState.connected
  const awaitingDocuments = !hasDocuments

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
                      : overallProgress === 100
                        ? "Analysis completed"
                        : "Ready to analyze"}
                  </span>
                </div>
              </div>
              <Badge variant={isAnalyzing ? "default" : overallProgress === 100 ? "secondary" : "outline"}>
                {isAnalyzing ? "Running" : overallProgress === 100 ? "Completed" : "Ready"}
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
                Reconnecting... (Attempt {streamState.reconnectAttempts}/5)
              </p>
            )}

            {streamState.error && !streamState.reconnecting && (
              <p className="text-sm text-destructive text-center py-2">
                Error: {streamState.error}
              </p>
            )}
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
    </div>
  )
}
