"use client"

import { useState, useEffect, useMemo } from "react"
import {
  MessageSquare,
  ThumbsUp,
  ThumbsDown,
  Star,
  Send,
  User,
  Clock,
  CheckCircle,
  Edit3,
  Save,
  X,
  TrendingUp,
  Award,
  Download,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Label } from "@/components/ui/label"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Slider } from "@/components/ui/slider"
import { a2aClient, type FeedbackEntry } from "@/lib/a2aClient"

type FeedbackType = "validation" | "correction" | "suggestion" | "rating"

interface FeedbackStats {
  totalFeedback: number
  accuracyRate: number
  avgRating: number
  pendingReviews: number
  implementedSuggestions: number
}

// Mock feedback data
const mockFeedback: FeedbackEntry[] = [
  {
    id: "fb-001",
    conflictId: "conf-001",
    conflictTitle: "Contradictory Penalty Provisions",
    feedbackType: "validation",
    isCorrect: true,
    rating: 5,
    comment:
      "Correctly identified contradiction between sections 4.2 and 7.1. This is a critical issue that needs immediate attention.",
    reviewer: "Dr. Sarah Johnson",
    reviewDate: "2024-01-15T14:30:00Z",
    status: "reviewed",
    confidence: 95,
  },
  {
    id: "fb-002",
    conflictId: "conf-002",
    conflictTitle: "Ambiguous Jurisdiction Definition",
    feedbackType: "correction",
    isCorrect: false,
    rating: 2,
    comment: "This is not actually ambiguous. The term 'competent authority' is defined in the parent regulation.",
    correction: "Reference to parent regulation should be checked before flagging as ambiguous.",
    reviewer: "Prof. Michael Chen",
    reviewDate: "2024-01-15T15:45:00Z",
    status: "implemented",
    confidence: 87,
  },
  {
    id: "fb-003",
    conflictId: "conf-003",
    conflictTitle: "Inconsistent Date Formats",
    feedbackType: "suggestion",
    isCorrect: true,
    rating: 4,
    comment: "Good catch on date format inconsistency.",
    suggestion: "Consider adding a rule to automatically detect and suggest standardization of date formats.",
    reviewer: "Dr. Emily Rodriguez",
    reviewDate: "2024-01-15T16:20:00Z",
    status: "pending",
    confidence: 92,
  },
  {
    id: "fb-004",
    conflictId: "conf-004",
    conflictTitle: "Missing Appeal Process",
    feedbackType: "validation",
    isCorrect: true,
    rating: 5,
    comment: "Critical gap correctly identified. Appeal processes are mandatory for enforcement sections.",
    reviewer: "Judge Patricia Williams",
    reviewDate: "2024-01-15T17:10:00Z",
    status: "reviewed",
    confidence: 89,
  },
]

export function FeedbackSystem({ currentTaskId }: { currentTaskId: string | null }) {
  const [selectedConflict, setSelectedConflict] = useState<string>("")
  const [selectedConflictTitle, setSelectedConflictTitle] = useState<string>("")
  const [feedbackType, setFeedbackType] = useState<FeedbackType>("validation")
  const [isCorrect, setIsCorrect] = useState<string>("")
  const [rating, setRating] = useState([4])
  const [comment, setComment] = useState("")
  const [correction, setCorrection] = useState("")
  const [suggestion, setSuggestion] = useState("")
  const [showNewFeedback, setShowNewFeedback] = useState(false)
  const [feedbackList, setFeedbackList] = useState<FeedbackEntry[]>(mockFeedback)
  const [conflictOptions, setConflictOptions] = useState<Array<{ id: string; title: string }>>([])
  const [loadingExport, setLoadingExport] = useState(false)

  const handleFeedbackTypeChange = (value: string) => {
    if (value === "validation" || value === "correction" || value === "suggestion" || value === "rating") {
      setFeedbackType(value)
    }
  }

  // Load conflicts for dropdown
  useEffect(() => {
    if (!currentTaskId) {
      setConflictOptions([])
      return
    }

    const loadConflicts = async () => {
      try {
        const result = await a2aClient.getConflicts(currentTaskId)
        setConflictOptions(
          result.conflicts.map((c) => ({
            id: c.id,
            title: c.title,
          })),
        )
      } catch (error) {
        console.error("Failed to load conflicts:", error)
        setConflictOptions([])
      }
    }

    loadConflicts()
  }, [currentTaskId])

  // Load feedback from backend
  useEffect(() => {
    if (!currentTaskId) {
      setFeedbackList(mockFeedback)
      return
    }

    const loadFeedback = async () => {
      try {
        const result = await a2aClient.listFeedback(currentTaskId)
        setFeedbackList(result.feedback)
      } catch (error) {
        console.error("Failed to load feedback:", error)
        setFeedbackList(mockFeedback)
      }
    }

    loadFeedback()
  }, [currentTaskId])

  // Calculate real statistics from feedback
  const stats = useMemo<FeedbackStats>(() => {
    const total = feedbackList.length
    if (total === 0) {
      return {
        totalFeedback: 0,
        accuracyRate: 0,
        avgRating: 0,
        pendingReviews: 0,
        implementedSuggestions: 0,
      }
    }

    const accuracyRate = (feedbackList.filter((f) => f.isCorrect === true).length / total) * 100
    const avgRating = feedbackList.reduce((sum, f) => sum + (f.rating || 0), 0) / total
    const pending = feedbackList.filter((f) => f.status === "pending").length
    const implemented = feedbackList.filter((f) => f.status === "implemented").length

    return {
      totalFeedback: total,
      accuracyRate: Math.round(accuracyRate * 10) / 10,
      avgRating: Math.round(avgRating * 10) / 10,
      pendingReviews: pending,
      implementedSuggestions: implemented,
    }
  }, [feedbackList])

  const handleSubmitFeedback = async () => {
    if (!currentTaskId) {
      console.log("No task ID - using mock mode")
      return
    }

    try {
      const newFeedback = await a2aClient.createFeedback(currentTaskId, {
        conflict_id: selectedConflict,
        conflict_title: selectedConflictTitle,
        feedback_type: feedbackType,
        is_correct: isCorrect === "true" ? true : isCorrect === "false" ? false : undefined,
        rating: rating[0],
        comment,
        correction,
        suggestion,
        reviewer: "Current User",
      })

      setFeedbackList((prev) => [...prev, newFeedback])

      // Reset form
      setSelectedConflict("")
      setSelectedConflictTitle("")
      setFeedbackType("validation")
      setIsCorrect("")
      setRating([4])
      setComment("")
      setCorrection("")
      setSuggestion("")
      setShowNewFeedback(false)
    } catch (error) {
      console.error("Failed to submit feedback:", error)
    }
  }

  const handleExportTrainingData = async () => {
    if (!currentTaskId) {
      console.log("No task ID - cannot export")
      return
    }

    setLoadingExport(true)
    try {
      const result = await a2aClient.exportTrainingData(currentTaskId)
      console.log("Training data exported:", result)
      alert(`Training data exported successfully!\nFile: ${result.training_file}\nFindings: ${result.findings_count}\nFeedback: ${result.feedback_count}`)
    } catch (error) {
      console.error("Failed to export training data:", error)
      alert("Failed to export training data. Check console for details.")
    } finally {
      setLoadingExport(false)
    }
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case "pending":
        return "bg-yellow-100 text-yellow-800 border-yellow-200"
      case "reviewed":
        return "bg-blue-100 text-blue-800 border-blue-200"
      case "implemented":
        return "bg-green-100 text-green-800 border-green-200"
      default:
        return "bg-gray-100 text-gray-800 border-gray-200"
    }
  }

  const getFeedbackTypeIcon = (type: string) => {
    switch (type) {
      case "validation":
        return <CheckCircle className="h-4 w-4" />
      case "correction":
        return <Edit3 className="h-4 w-4" />
      case "suggestion":
        return <MessageSquare className="h-4 w-4" />
      case "rating":
        return <Star className="h-4 w-4" />
      default:
        return <MessageSquare className="h-4 w-4" />
    }
  }

  const renderStars = (rating: number) => {
    return Array.from({ length: 5 }, (_, i) => (
      <Star key={i} className={`h-4 w-4 ${i < rating ? "fill-yellow-400 text-yellow-400" : "text-gray-300"}`} />
    ))
  }

  return (
    <div className="space-y-6">
      {/* Feedback Statistics */}
      <div className="grid gap-4 md:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Total Feedback</p>
                <p className="text-2xl font-bold">{stats.totalFeedback}</p>
              </div>
              <MessageSquare className="h-8 w-8 text-muted-foreground" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Accuracy Rate</p>
                <p className="text-2xl font-bold text-green-600">{stats.accuracyRate}%</p>
              </div>
              <TrendingUp className="h-8 w-8 text-green-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Avg Rating</p>
                <p className="text-2xl font-bold text-blue-600">{stats.avgRating}/5</p>
              </div>
              <Award className="h-8 w-8 text-blue-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Pending Reviews</p>
                <p className="text-2xl font-bold text-orange-600">{stats.pendingReviews}</p>
              </div>
              <Clock className="h-8 w-8 text-orange-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Implemented</p>
                <p className="text-2xl font-bold text-purple-600">{stats.implementedSuggestions}</p>
              </div>
              <CheckCircle className="h-8 w-8 text-purple-500" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* New Feedback Form */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="flex items-center gap-2">
                <MessageSquare className="h-5 w-5" />
                Provide Feedback
              </CardTitle>
              <CardDescription>Help improve the analysis system with your expert feedback</CardDescription>
            </div>
            <Button
              onClick={() => setShowNewFeedback(!showNewFeedback)}
              variant={showNewFeedback ? "outline" : "default"}
            >
              {showNewFeedback ? (
                <>
                  <X className="h-4 w-4 mr-2" />
                  Cancel
                </>
              ) : (
                <>
                  <Edit3 className="h-4 w-4 mr-2" />
                  New Feedback
                </>
              )}
            </Button>
          </div>
        </CardHeader>

        {showNewFeedback && (
          <CardContent>
            <div className="space-y-6">
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="conflict-select">Select Conflict</Label>
                  <Select
                    value={selectedConflict}
                    onValueChange={(value) => {
                      setSelectedConflict(value)
                      const conflict = conflictOptions.find((c) => c.id === value)
                      setSelectedConflictTitle(conflict?.title || "")
                    }}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder="Choose a conflict to review" />
                    </SelectTrigger>
                    <SelectContent>
                      {conflictOptions.length > 0 ? (
                        conflictOptions.map((conflict) => (
                          <SelectItem key={conflict.id} value={conflict.id}>
                            {conflict.title}
                          </SelectItem>
                        ))
                      ) : (
                        <SelectItem value="none" disabled>
                          No conflicts found
                        </SelectItem>
                      )}
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="feedback-type">Feedback Type</Label>
                  <Select value={feedbackType} onValueChange={handleFeedbackTypeChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="validation">Validation (Correct/Incorrect)</SelectItem>
                      <SelectItem value="correction">Correction</SelectItem>
                      <SelectItem value="suggestion">Suggestion</SelectItem>
                      <SelectItem value="rating">Rating Only</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              {feedbackType === "validation" && (
                <div className="space-y-2">
                  <Label>Is this analysis correct?</Label>
                  <RadioGroup value={isCorrect} onValueChange={setIsCorrect}>
                    <div className="flex items-center space-x-2">
                      <RadioGroupItem value="true" id="correct" />
                      <Label htmlFor="correct" className="flex items-center gap-2">
                        <ThumbsUp className="h-4 w-4 text-green-500" />
                        Yes, this is correct
                      </Label>
                    </div>
                    <div className="flex items-center space-x-2">
                      <RadioGroupItem value="false" id="incorrect" />
                      <Label htmlFor="incorrect" className="flex items-center gap-2">
                        <ThumbsDown className="h-4 w-4 text-red-500" />
                        No, this is incorrect
                      </Label>
                    </div>
                  </RadioGroup>
                </div>
              )}

              <div className="space-y-2">
                <Label htmlFor="rating">Quality Rating</Label>
                <div className="space-y-2">
                  <Slider value={rating} onValueChange={setRating} min={1} max={5} step={1} className="w-full" />
                  <div className="flex items-center gap-2">
                    {renderStars(rating[0])}
                    <span className="text-sm text-muted-foreground">({rating[0]}/5)</span>
                  </div>
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="comment">Comment</Label>
                <Textarea
                  id="comment"
                  placeholder="Provide detailed feedback about this analysis..."
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  rows={3}
                />
              </div>

              {feedbackType === "correction" && (
                <div className="space-y-2">
                  <Label htmlFor="correction">Correction</Label>
                  <Textarea
                    id="correction"
                    placeholder="Provide the correct analysis or interpretation..."
                    value={correction}
                    onChange={(e) => setCorrection(e.target.value)}
                    rows={3}
                  />
                </div>
              )}

              {feedbackType === "suggestion" && (
                <div className="space-y-2">
                  <Label htmlFor="suggestion">Suggestion for Improvement</Label>
                  <Textarea
                    id="suggestion"
                    placeholder="Suggest how the analysis system could be improved..."
                    value={suggestion}
                    onChange={(e) => setSuggestion(e.target.value)}
                    rows={3}
                  />
                </div>
              )}

              <div className="flex gap-2">
                <Button onClick={handleSubmitFeedback} disabled={!selectedConflict || !comment}>
                  <Send className="h-4 w-4 mr-2" />
                  Submit Feedback
                </Button>
                <Button variant="outline" onClick={() => setShowNewFeedback(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          </CardContent>
        )}
      </Card>

      {/* Feedback History */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle>Feedback History</CardTitle>
              <CardDescription>Review and track all feedback provided by legal experts</CardDescription>
            </div>
            {currentTaskId && (
              <Button
                variant="outline"
                size="sm"
                onClick={handleExportTrainingData}
                disabled={loadingExport || feedbackList.length === 0}
              >
                <Download className="h-4 w-4 mr-2" />
                {loadingExport ? "Exporting..." : "Export Training Data"}
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          <ScrollArea className="h-[600px]">
            <div className="space-y-4">
              {feedbackList.map((feedback) => (
                <Card key={feedback.id} className="border-l-4 border-l-blue-500">
                  <CardContent className="p-4">
                    <div className="space-y-3">
                      <div className="flex items-start justify-between">
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            {getFeedbackTypeIcon(feedback.feedbackType)}
                            <h4 className="font-semibold">{feedback.conflictTitle}</h4>
                            <Badge className={getStatusColor(feedback.status)}>{feedback.status.toUpperCase()}</Badge>
                          </div>
                          <div className="flex items-center gap-4 text-sm text-muted-foreground">
                            <div className="flex items-center gap-1">
                              <User className="h-3 w-3" />
                              {feedback.reviewer}
                            </div>
                            <div className="flex items-center gap-1">
                              <Clock className="h-3 w-3" />
                              {new Date(feedback.reviewDate).toLocaleDateString()}
                            </div>
                            <div className="flex items-center gap-1">{renderStars(feedback.rating)}</div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2">
                          {feedback.isCorrect === true && (
                            <Badge className="bg-green-100 text-green-800">
                              <ThumbsUp className="h-3 w-3 mr-1" />
                              Correct
                            </Badge>
                          )}
                          {feedback.isCorrect === false && (
                            <Badge className="bg-red-100 text-red-800">
                              <ThumbsDown className="h-3 w-3 mr-1" />
                              Incorrect
                            </Badge>
                          )}
                          <Badge variant="outline">{feedback.confidence}% confidence</Badge>
                        </div>
                      </div>

                      <p className="text-sm">{feedback.comment}</p>

                      {feedback.correction && (
                        <div className="bg-orange-50 p-3 rounded-lg border border-orange-200">
                          <h5 className="font-medium text-orange-800 mb-1">Correction:</h5>
                          <p className="text-sm text-orange-700">{feedback.correction}</p>
                        </div>
                      )}

                      {feedback.suggestion && (
                        <div className="bg-blue-50 p-3 rounded-lg border border-blue-200">
                          <h5 className="font-medium text-blue-800 mb-1">Suggestion:</h5>
                          <p className="text-sm text-blue-700">{feedback.suggestion}</p>
                        </div>
                      )}

                      <div className="flex gap-2 pt-2">
                        <Button variant="outline" size="sm">
                          View Conflict
                        </Button>
                        {feedback.status === "pending" && (
                          <Button variant="outline" size="sm">
                            <CheckCircle className="h-3 w-3 mr-1" />
                            Mark Reviewed
                          </Button>
                        )}
                        {feedback.suggestion && feedback.status === "reviewed" && (
                          <Button variant="outline" size="sm">
                            <Save className="h-3 w-3 mr-1" />
                            Implement
                          </Button>
                        )}
                      </div>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          </ScrollArea>
        </CardContent>
      </Card>
    </div>
  )
}
