"use client"

import type React from "react"

import { useMemo, useState, useCallback, useRef, useEffect } from "react"
import { Upload, FileText, X, CheckCircle, MessageSquare } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Badge } from "@/components/ui/badge"
import { Textarea } from "@/components/ui/textarea"
import { Label } from "@/components/ui/label"
import { Toggle } from "@/components/ui/toggle"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { a2aClient } from "@/lib/a2aClient"
import { loadSession, updateSession } from "@/lib/sessionManager"
import { useToast } from "@/components/ui/toast"

interface UploadedFile {
  id: string
  name: string
  size: number
  type: string
  uploadProgress: number
  status: "uploading" | "completed" | "error"
  fileId?: string  // Server file ID
}

export function DocumentUpload({ 
  onFileUploaded, 
  onAnalysisStart 
}: { 
  onFileUploaded?: (file: UploadedFile) => void
  onAnalysisStart?: (taskId: string, prompt: string, selectedAgents: string[]) => void
}) {
  const [files, setFiles] = useState<UploadedFile[]>([])
  const [isDragOver, setIsDragOver] = useState(false)
  const [analysisPrompt, setAnalysisPrompt] = useState("")
  const [analysisMode, setAnalysisMode] = useState<"standard" | "detailed" | "intelligent">("intelligent")
  const canonicalAgents = useMemo(
    () => ([
    {
      id: "harmonization-agent",
      label: "Harmonization",
      description: "EU opening clauses & harmonization"
    },
    {
      id: "collision-detector",
      label: "Collision",
      description: "Detect vertical/horizontal conflicts"
    },
    {
      id: "constitution-eu-verifier",
      label: "EU/Constitution",
      description: "GG & EU compliance analysis"
    },
    {
      id: "fundamental-rights-agent",
      label: "Rights",
      description: "Fundamental rights & proportionality"
    },
    {
      id: "competence-agent",
      label: "Competence",
      description: "Bund/Länder/EU competence checks"
    },
    {
      id: "delegation-checker",
      label: "Delegation",
      description: "Art. 80 GG delegation review"
    },
    {
      id: "temporal-logic-agent",
      label: "Temporal",
      description: "Lex posterior & timelines"
    },
    {
      id: "structure-agent",
      label: "Structure",
      description: "Definitions & cross references"
    },
    {
      id: "language-reviewer",
      label: "Language",
      description: "Terminology & manipulation"
    },
    ]),
    []
  )

  const [selectedAgents, setSelectedAgents] = useState<string[]>(
    canonicalAgents.map(agent => agent.id)
  )
  const [agentError, setAgentError] = useState<string>("")
  const [isStarting, setIsStarting] = useState(false)
  const { addToast } = useToast()
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    const session = loadSession()

    if (session.analysisPrompt) {
      setAnalysisPrompt(session.analysisPrompt)
    }

    if (session.analysisMode === "standard" || session.analysisMode === "detailed" || session.analysisMode === "intelligent") {
      setAnalysisMode(session.analysisMode)
    }

    if (session.selectedAgents && session.selectedAgents.length > 0) {
      setSelectedAgents(session.selectedAgents)
    }

    if (session.uploadedFiles && session.uploadedFiles.length > 0) {
      setFiles(
        session.uploadedFiles.map((file) => ({
          id: file.id,
          name: file.name,
          size: file.size,
          type: "application/pdf",
          uploadProgress: file.status === "completed" ? 100 : 0,
          status: file.status,
          fileId: file.fileId,
        }))
      )
    }
  }, [])

  const handleAnalysisModeChange = useCallback((value: string) => {
    if (value === "standard" || value === "detailed" || value === "intelligent") {
      setAnalysisMode(value)
      updateSession({ analysisMode: value })
    }
  }, [])
 
   const toggleAgentSelection = useCallback((agentId: string) => {
     setSelectedAgents(prev => {
       const exists = prev.includes(agentId)
       const next = exists ? prev.filter(id => id !== agentId) : [...prev, agentId]
       updateSession({ selectedAgents: next })
       return next
     })
     setAgentError("")
   }, [])
 
  const handleFiles = useCallback(
    async (fileList: File[]) => {
      const validFiles = fileList.filter(
        (file) =>
          file.type === "application/pdf" ||
          file.type === "text/plain" ||
          file.type === "application/msword" ||
          file.type === "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      )

      for (const file of validFiles) {
        const uploadedFile: UploadedFile = {
          id: Math.random().toString(36).substr(2, 9),
          name: file.name,
          size: file.size,
          type: file.type,
          uploadProgress: 0,
          status: "uploading",
        }

        setFiles((prev) => [...prev, uploadedFile])

        try {
          // Real upload to backend
          const result = await a2aClient.uploadFile(file)
          
          const completedUpload = { ...uploadedFile, uploadProgress: 100, status: "completed", fileId: result.file_id }
          setFiles((prev) =>
            prev.map((f) =>
              f.id === uploadedFile.id
                ? completedUpload
                : f
            )
          )

          if (onFileUploaded) {
            onFileUploaded(completedUpload)
          }

          const session = loadSession()
          const nextUploadedFiles = [
            ...session.uploadedFiles.filter((f) => f.fileId !== completedUpload.fileId && f.id !== completedUpload.id),
            {
              id: completedUpload.id,
              name: completedUpload.name,
              size: completedUpload.size,
              fileId: completedUpload.fileId!,
              status: "completed" as const,
            },
          ]

          updateSession({
            uploadedFiles: nextUploadedFiles,
            analysisMode,
            analysisPrompt,
          })

          addToast({
            variant: "success",
            title: "Upload erfolgreich",
            description: `${file.name} wurde hochgeladen`
          })
        } catch (error) {
          console.error("Upload failed:", error)
          setFiles((prev) =>
            prev.map((f) =>
              f.id === uploadedFile.id
                ? { ...f, status: "error" }
                : f
            )
          )

          addToast({
            variant: "destructive",
            title: "Upload fehlgeschlagen",
            description: error instanceof Error ? error.message : "Unbekannter Fehler"
          })
        }
      }
    },
    [onFileUploaded, addToast, analysisMode, analysisPrompt],
  )

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setIsDragOver(true)
  }, [])

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setIsDragOver(false)
  }, [])

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setIsDragOver(false)

    const droppedFiles = Array.from(e.dataTransfer.files)
    handleFiles(droppedFiles)
  }, [handleFiles])

  const handleFileSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) {
      const selectedFiles = Array.from(e.target.files)
      handleFiles(selectedFiles)
    }
  }, [handleFiles])

  const removeFile = useCallback((fileId: string) => {
    setFiles((prev) => {
      const nextFiles = prev.filter((f) => f.id !== fileId)
      const session = loadSession()
      const updatedUploads = session.uploadedFiles.filter((f) => f.id !== fileId && f.fileId !== fileId)
      updateSession({
        uploadedFiles: updatedUploads,
        status: updatedUploads.length === 0 ? "idle" : session.status,
      })
      return nextFiles
    })
  }, [])

  const formatFileSize = (bytes: number) => {
    if (bytes === 0) return "0 Bytes"
    const k = 1024
    const sizes = ["Bytes", "KB", "MB", "GB"]
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return Number.parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i]
  }

  const handleStartAnalysis = async () => {
    const completedFiles = files.filter(f => f.status === "completed" && f.fileId)
    if (completedFiles.length === 0) return

    if (selectedAgents.length === 0) {
      setAgentError("Bitte wählen Sie mindestens einen Analyse-Agenten aus.")
      addToast({
        variant: "destructive",
        title: "Agentenauswahl erforderlich",
        description: "Wählen Sie mindestens einen Agenten aus, um die Analyse zu starten."
      })
      return
    }

    setIsStarting(true)
    try {
      const result = await a2aClient.startTask({
        pdf_ids: completedFiles.map(f => f.fileId!),
        analysis_prompt: analysisPrompt || undefined,
        flags: { 
          pdf: true, 
          audit: "full",
          mode: analysisMode
        },
        selected_agents: selectedAgents
      })

      if (onAnalysisStart) {
        onAnalysisStart(result.task_id, analysisPrompt, selectedAgents)
      }

      const completedFilesForSession = completedFiles.map((f) => ({
        id: f.id,
        name: f.name,
        size: f.size,
        fileId: f.fileId!,
        status: "completed" as const,
      }))

      updateSession({
        currentTaskId: result.task_id,
        selectedAgents,
        analysisPrompt,
        analysisMode,
        uploadedFiles: completedFilesForSession,
        startTime: new Date().toISOString(),
        status: "analyzing",
      })

      addToast({
        variant: "success",
        title: "Analyse gestartet",
        description: "Die Rechtsprüfung läuft..."
      })

      // Keep prompt visible for user reference (don't clear)
    } catch (error) {
      console.error("Failed to start analysis:", error)
      addToast({
        variant: "destructive",
        title: "Start fehlgeschlagen",
        description: error instanceof Error ? error.message : "Unbekannter Fehler"
      })
    } finally {
      setIsStarting(false)
    }
  }

  return (
    <div className="space-y-4">
      <Card
        className={`border-2 border-dashed transition-colors ${
          isDragOver ? "border-primary bg-primary/5" : "border-border hover:border-primary/50"
        }`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <CardHeader className="text-center pb-4">
          <CardTitle className="flex items-center justify-center gap-2 text-xl">
            <Upload className="h-5 w-5" />
            Upload Legal Draft
          </CardTitle>
          <CardDescription>
            Upload your legal document (PDF, DOC, DOCX, or TXT) for comprehensive analysis
          </CardDescription>
        </CardHeader>
        <CardContent className="text-center">
          <div className="flex flex-col items-center gap-4">
            <div
              className={`flex h-32 w-32 items-center justify-center rounded-full transition-colors ${
                isDragOver ? "bg-primary/10" : "bg-muted"
              }`}
            >
              <Upload
                className={`h-12 w-12 transition-colors ${isDragOver ? "text-primary" : "text-muted-foreground"}`}
              />
            </div>
            <div className="space-y-2">
              <input
                ref={fileInputRef}
                type="file"
                id="file-upload"
                className="hidden"
                accept=".pdf,.txt,.doc,.docx"
                multiple
                onChange={handleFileSelect}
              />
              <Button 
                size="lg" 
                className="font-semibold cursor-pointer" 
                onClick={() => fileInputRef.current?.click()}
              >
                Choose Files
              </Button>
              <p className="text-sm text-muted-foreground">or drag and drop your documents here</p>
              <p className="text-xs text-muted-foreground">Supported formats: PDF, TXT, DOC, DOCX</p>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <MessageSquare className="h-5 w-5" />
            Analysis Focus (Optional)
          </CardTitle>
          <CardDescription>
            Specify the focus of your analysis or provide additional context for the multi-agent system
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="analysis-mode">Analysis Mode</Label>
              <Select value={analysisMode} onValueChange={handleAnalysisModeChange}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="standard">Standard (Fast - 8 results/collection)</SelectItem>
                  <SelectItem value="intelligent">Intelligent (Balanced - 14 results, selective deep web) ⭐</SelectItem>
                  <SelectItem value="detailed">Detailed (Thorough - 20 results, deep web enabled)</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                Intelligent mode (default) balances speed and quality with judge-driven escalation
              </p>
            </div>

            <div className="space-y-2">
              <Label htmlFor="analysis-prompt">Analysis Prompt (Optional)</Label>
              <Textarea
                id="analysis-prompt"
                placeholder="e.g., 'Focus on contract termination clauses and liability limitations' or 'Analyze compliance with GDPR requirements' or 'Check for conflicts in intellectual property sections'"
                value={analysisPrompt}
                onChange={(e) => {
                  const nextPrompt = e.target.value
                  setAnalysisPrompt(nextPrompt)
                  updateSession({ analysisPrompt: nextPrompt })
                }}
                className="min-h-[100px] resize-none"
              />
              <p className="text-xs text-muted-foreground">
                This prompt will guide the analysis agents to focus on specific legal aspects or requirements
              </p>
            </div>

            <div className="space-y-2">
              <Label>Analysis Agents</Label>
              <p className="text-xs text-muted-foreground">
                Wählen Sie die Agenten aus, die für diese Analyse aktiv sein sollen. Mindestens ein Agent ist erforderlich.
              </p>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {canonicalAgents.map(agent => {
                  const active = selectedAgents.includes(agent.id)
                  return (
                    <Toggle
                      key={agent.id}
                      pressed={active}
                      onPressedChange={() => toggleAgentSelection(agent.id)}
                      className={`justify-start h-auto py-3 px-4 text-left border ${active ? "bg-primary text-primary-foreground" : "bg-muted"}`}
                    >
                      <div className="flex flex-col gap-1">
                        <span className="text-sm font-medium leading-tight">{agent.label}</span>
                        <span className={`text-xs ${active ? "text-primary-foreground/80" : "text-muted-foreground"}`}>
                          {agent.description}
                        </span>
                      </div>
                    </Toggle>
                  )
                })}
              </div>
              {agentError && <p className="text-xs text-destructive">{agentError}</p>}
            </div>
          </div>
        </CardContent>
      </Card>

      {files.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-lg">Uploaded Documents</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {files.map((file) => (
                <div key={file.id} className="flex items-center gap-3 p-3 border border-border rounded-lg">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10">
                    <FileText className="h-5 w-5 text-primary" />
                  </div>

                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <p className="text-sm font-medium truncate">{file.name}</p>
                      <Badge
                        variant={
                          file.status === "completed"
                            ? "default"
                            : file.status === "error"
                              ? "destructive"
                              : "secondary"
                        }
                      >
                        {file.status === "completed" && <CheckCircle className="h-3 w-3 mr-1" />}
                        {file.status === "completed" ? "Ready" : file.status === "error" ? "Error" : "Uploading"}
                      </Badge>
                    </div>
                    <p className="text-xs text-muted-foreground mb-2">{formatFileSize(file.size)}</p>
                    {file.status === "uploading" && <Progress value={file.uploadProgress} className="h-1" />}
                  </div>

                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => removeFile(file.id)}
                    className="text-muted-foreground hover:text-destructive"
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {files.some(f => f.status === "completed") && (
        <div className="flex justify-center">
          <Button 
            size="lg" 
            onClick={handleStartAnalysis}
            disabled={isStarting || files.every(f => f.status !== "completed")}
          >
            {isStarting ? "Starting Analysis..." : "Start Analysis"}
          </Button>
        </div>
      )}
    </div>
  )
}
