"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import { FileText, AlertTriangle, Search, Settings, MessageSquare } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { DocumentUpload } from "@/components/document-upload"
import { AnalysisDashboard } from "@/components/analysis-dashboard"
import { ConflictManagement } from "@/components/conflict-management"
import { DocumentViewer } from "@/components/document-viewer"
import { FeedbackSystem } from "@/components/feedback-system"
import { MemoryManagement } from "@/components/memory-management"
import { ArtifactViewer } from "@/components/artifact-viewer"
import { a2aClient } from "@/lib/a2aClient"
import { loadSession, clearSession, validateSession } from "@/lib/sessionManager"

export default function LegalAnalysisSystem() {
  const router = useRouter()
  const [hasDocuments, setHasDocuments] = useState(false)
  const [currentTaskId, setCurrentTaskId] = useState<string | null>(null)
  const [selectedAgents, setSelectedAgents] = useState<string[]>([])
  const [activeView, setActiveView] = useState<
    "dashboard" | "conflicts" | "quality" | "viewer" | "feedback" | "memory"
  >("dashboard")

  // Restore complete session from localStorage on mount
  useEffect(() => {
    console.log(`[Init] Loading session...`)
    const session = loadSession()
    
    if (!session.currentTaskId) {
      console.log(`[Init] No saved session, starting fresh`)
      return
    }

    console.log(`[Init] Found session:`, {
      taskId: session.currentTaskId,
      agents: session.selectedAgents,
      status: session.status
    })
    
    // Validate session with backend
    validateSession(session.currentTaskId)
      .then(valid => {
        if (valid) {
          console.log(`✅ Session restored successfully`)
          setCurrentTaskId(session.currentTaskId)
          setSelectedAgents(session.selectedAgents)
          setHasDocuments(true)
          
          // Also update localStorage for backward compatibility
          localStorage.setItem("currentTaskId", session.currentTaskId)
        } else {
          console.log(`⚠️ Session invalid, clearing`)
          clearSession()
          localStorage.removeItem("currentTaskId")
          setCurrentTaskId(null)
        }
      })
      .catch(err => {
        console.log(`⚠️ Session validation failed:`, err)
        clearSession()
        localStorage.removeItem("currentTaskId")
        setCurrentTaskId(null)
      })
  }, [])

  // Periodic validation of current task (every 10 seconds)
  useEffect(() => {
    if (!currentTaskId) return

    const validateTask = async () => {
      try {
        const res = await a2aClient.getTaskSnapshot(currentTaskId)
        if (!res || !res.task_id) {
          // Task no longer exists (e.g., backend restarted)
          console.log(`⚠️ Task ${currentTaskId} no longer exists, clearing...`)
          localStorage.removeItem("currentTaskId")
          setCurrentTaskId(null)
          setHasDocuments(false)
        }
      } catch (err) {
        // Check if it's an "unknown task" error (backend restarted)
        const isUnknownTask = err instanceof Error && err.message.includes("unknown task")
        if (isUnknownTask) {
          console.log(`⚠️ Task ${currentTaskId} no longer exists (backend restarted), clearing...`)
          localStorage.removeItem("currentTaskId")
          setCurrentTaskId(null)
          setHasDocuments(false)
        } else {
          // Network error or backend down - don't clear task yet
          console.warn("Task validation failed (backend might be restarting):", err)
        }
      }
    }

    // Validate immediately
    validateTask()

    // Then validate every 10 seconds
    const interval = setInterval(validateTask, 10000)

    return () => clearInterval(interval)
  }, [currentTaskId])

  const renderActiveView = () => {
    switch (activeView) {
      case "conflicts":
        return <ConflictManagement currentTaskId={currentTaskId} />
      case "viewer":
        return <DocumentViewer currentTaskId={currentTaskId} />
      case "feedback":
        return <FeedbackSystem currentTaskId={currentTaskId} />
      case "memory":
        return <MemoryManagement />
      case "dashboard":
      default:
        return (
          <>
            {/* Upload Section */}
            <div className="mb-8">
              <DocumentUpload
                onFileUploaded={(file) => {
                  console.log("File uploaded:", file)
                  setHasDocuments(true)
                }}
                onAnalysisStart={(taskId, prompt, agents) => {
                  console.log("Analysis started:", taskId, prompt, "agents:", agents)
                  setCurrentTaskId(taskId)
                  setSelectedAgents(agents)
                  // Save to localStorage for persistence across navigation
                  localStorage.setItem("currentTaskId", taskId)
                }}
              />
            </div>

            {/* Analysis Dashboard */}
            <div className="mb-8">
              <AnalysisDashboard 
                hasDocuments={hasDocuments} 
                currentTaskId={currentTaskId}
                selectedAgents={selectedAgents}
              />
            </div>

            {/* Artifacts */}
            {currentTaskId && (
              <div className="mb-8">
                <ArtifactViewer taskId={currentTaskId} />
              </div>
            )}
          </>
        )
    }
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="border-b border-border bg-card">
        <div className="container mx-auto px-4 py-4">
          <div className="flex items-center justify-between">
            <button
              onClick={() => setActiveView("dashboard")}
              className="flex items-center gap-3 hover:opacity-80 transition-opacity"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <FileText className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-foreground">MAS Legislative System</h1>
                <p className="text-sm text-muted-foreground">Multi-Agent Legal Analysis Platform</p>
              </div>
            </button>
            <div className="flex items-center gap-2">
              {activeView !== "dashboard" && (
                <Button variant="outline" size="sm" onClick={() => setActiveView("dashboard")}>
                  <FileText className="h-4 w-4 mr-2" />
                  Dashboard
                </Button>
              )}
              <Button variant="outline" size="sm" onClick={() => router.push('/settings')}>
                <Settings className="h-4 w-4 mr-2" />
                Settings
              </Button>
            </div>
          </div>
        </div>
      </header>

      <main className="container mx-auto px-4 py-8">
        {renderActiveView()}

        {/* Action Buttons */}
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-5 mt-8">
          <Button
            variant={activeView === "conflicts" ? "default" : "outline"}
            className="h-16 flex-col gap-2 bg-transparent"
            onClick={() => setActiveView("conflicts")}
          >
            <AlertTriangle className="h-5 w-5" />
            <span className="text-sm">Show Conflicts</span>
          </Button>

          <Button variant="outline" className="h-16 flex-col gap-2 bg-transparent" disabled>
            <Search className="h-5 w-5" />
            <span className="text-sm">Quality Issues</span>
          </Button>

          <Button
            variant={activeView === "viewer" ? "default" : "outline"}
            className="h-16 flex-col gap-2 bg-transparent"
            onClick={() => setActiveView("viewer")}
          >
            <FileText className="h-5 w-5" />
            <span className="text-sm">Document Viewer</span>
          </Button>

          <Button
            variant={activeView === "feedback" ? "default" : "outline"}
            className="h-16 flex-col gap-2 bg-transparent"
            onClick={() => setActiveView("feedback")}
          >
            <MessageSquare className="h-5 w-5" />
            <span className="text-sm">Feedback System</span>
          </Button>

          <Button
            variant={activeView === "memory" ? "default" : "outline"}
            className="h-16 flex-col gap-2 bg-transparent"
            onClick={() => setActiveView("memory")}
          >
            <Settings className="h-5 w-5" />
            <span className="text-sm">Memory Management</span>
          </Button>
        </div>

        {activeView !== "dashboard" && (
          <div className="mt-8 text-center">
            <Button onClick={() => setActiveView("dashboard")} className="bg-primary hover:bg-primary/90">
              <FileText className="h-4 w-4 mr-2" />
              Zurück zum Dashboard
            </Button>
          </div>
        )}

        {/* System Status */}
        {activeView === "dashboard" && (
          <div className="mt-8">
            <Card>
              <CardHeader>
                <CardTitle>System Status</CardTitle>
                <CardDescription>Multi-agent system ready for legal document analysis</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="flex items-center gap-2 text-sm">
                    <div className="h-2 w-2 rounded-full bg-green-500"></div>
                    <span>Conflict Detection Agent: Online</span>
                  </div>
                  <div className="flex items-center gap-2 text-sm">
                    <div className="h-2 w-2 rounded-full bg-green-500"></div>
                    <span>Quality Analysis Agent: Online</span>
                  </div>
                  <div className="flex items-center gap-2 text-sm">
                    <div className="h-2 w-2 rounded-full bg-green-500"></div>
                    <span>Semantic Processor: Online</span>
                  </div>
                  <div className="flex items-center gap-2 text-sm">
                    <div className="h-2 w-2 rounded-full bg-green-500"></div>
                    <span>Compliance Checker: Online</span>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </main>
    </div>
  )
}
