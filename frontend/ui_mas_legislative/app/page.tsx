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

export default function LegalAnalysisSystem() {
  const router = useRouter()
  const [hasDocuments, setHasDocuments] = useState(false)
  const [currentTaskId, setCurrentTaskId] = useState<string | null>(null)
  const [activeView, setActiveView] = useState<
    "dashboard" | "conflicts" | "quality" | "viewer" | "feedback" | "memory"
  >("dashboard")

  // Restore task ID from localStorage on mount and validate
  useEffect(() => {
    const savedTaskId = localStorage.getItem("currentTaskId")
    if (savedTaskId) {
      // Validate that task still exists in backend
      fetch(`http://localhost:8080/a2a/task/${savedTaskId}`)
        .then(res => {
          if (res.ok) {
            setCurrentTaskId(savedTaskId)
            setHasDocuments(true)
            console.log(`✅ Restored task: ${savedTaskId}`)
          } else {
            // Task doesn't exist anymore, clear localStorage
            localStorage.removeItem("currentTaskId")
            console.log(`⚠️ Task ${savedTaskId} not found in backend, cleared`)
          }
        })
        .catch(err => {
          console.error("Failed to validate task:", err)
          // Clear invalid task ID on network error too
          localStorage.removeItem("currentTaskId")
          console.log(`⚠️ Network error validating task ${savedTaskId}, cleared`)
        })
    }
  }, [])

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
                onAnalysisStart={(taskId, prompt) => {
                  console.log("Analysis started:", taskId, prompt)
                  setCurrentTaskId(taskId)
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
