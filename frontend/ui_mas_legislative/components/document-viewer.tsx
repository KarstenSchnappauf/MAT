"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import {
  FileText,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  Search,
  BookOpen,
  MessageSquare,
  AlertTriangle,
  Eye,
  ChevronLeft,
  ChevronRight,
  Download,
  Printer,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Toggle } from "@/components/ui/toggle"
import { Slider } from "@/components/ui/slider"
import { a2aClient, type DocumentAnnotation, type DocumentSection } from "@/lib/a2aClient"

// Mock document content
const mockDocumentContent = `LEGISLATIVE DRAFT - DATA PROTECTION ACT 2024

SECTION 1: DEFINITIONS AND SCOPE

1.1 Definitions
For the purposes of this Act, the following definitions shall apply:

(a) "Personal data" means any information relating to an identified or identifiable natural person;
(b) "Data controller" means the natural or legal person who determines the purposes and means of processing;
(c) "Data processor" means a natural or legal person who processes personal data on behalf of the controller;
(d) "Processing" means any operation performed on personal data, including collection, storage, and use;
(e) "Competent authority" means the designated regulatory body responsible for enforcement.

1.2 Scope of Application
This Act applies to:
- All data controllers and processors established within the jurisdiction
- Processing activities carried out in the context of establishment
- Offering goods or services to data subjects within the jurisdiction

SECTION 2: LAWFUL BASIS FOR PROCESSING

2.1 General Principles
Processing of personal data shall be lawful only if at least one of the following applies:
(a) The data subject has given consent to the processing
(b) Processing is necessary for the performance of a contract
(c) Processing is necessary for compliance with legal obligations
(d) Processing is necessary to protect vital interests

2.2 Special Categories
Processing of special categories of personal data is prohibited except where:
- Explicit consent has been obtained
- Processing is necessary for employment law purposes
- Processing relates to personal data manifestly made public

SECTION 3: RIGHTS OF DATA SUBJECTS

3.1 Right to Information
Data subjects shall have the right to obtain information about processing activities.

3.2 Right of Access
Data subjects shall have the right to obtain confirmation of processing and access to personal data.

3.3 Right to Rectification
Data subjects shall have the right to obtain rectification of inaccurate personal data.

SECTION 4: OBLIGATIONS OF CONTROLLERS

4.1 General Obligations
Data controllers shall implement appropriate technical and organizational measures.

4.2 Penalties
Violations of this section shall be subject to administrative fines up to €5,000.

SECTION 5: DATA PROTECTION OFFICER

5.1 Designation Requirements
Controllers shall designate a data protection officer where processing is carried out by public authorities.

SECTION 6: INTERNATIONAL TRANSFERS

6.1 General Principle
Transfers to third countries are permitted only where adequate protection is ensured.

SECTION 7: ENFORCEMENT

7.1 Supervisory Authority Powers
The competent authority shall have investigative, corrective, and sanctioning powers.
Administrative fines may be imposed up to €10,000 for serious violations.

7.2 Complaint Procedures
Data subjects may lodge complaints with the supervisory authority.

SECTION 8: FINAL PROVISIONS

8.1 Entry into Force
This Act shall enter into force on 01/01/2025.

8.2 Transitional Arrangements
Existing processing operations must comply within 12 months of entry into force.
Organizations have until 31/12/2025 to implement required measures.`

// Mock annotations
const mockAnnotations: DocumentAnnotation[] = [
  {
    id: "ann-001",
    type: "conflict",
    startLine: 32,
    endLine: 32,
    startChar: 65,
    endChar: 71,
    text: "€5,000",
    comment: "Contradicts Section 7.1 which allows fines up to €10,000",
    severity: "critical",
    conflictId: "conf-001",
  },
  {
    id: "ann-002",
    type: "conflict",
    startLine: 44,
    endLine: 44,
    startChar: 45,
    endChar: 52,
    text: "€10,000",
    comment: "Contradicts Section 4.2 penalty amount",
    severity: "critical",
    conflictId: "conf-001",
  },
  {
    id: "ann-003",
    type: "quality",
    startLine: 5,
    endLine: 5,
    startChar: 4,
    endChar: 23,
    text: "Competent authority",
    comment: "Term used without clear definition",
    severity: "high",
  },
  {
    id: "ann-004",
    type: "quality",
    startLine: 52,
    endLine: 52,
    startChar: 25,
    endChar: 35,
    text: "01/01/2025",
    comment: "Inconsistent date format (should be DD/MM/YYYY or MM/DD/YYYY throughout)",
    severity: "medium",
  },
  {
    id: "ann-005",
    type: "quality",
    startLine: 55,
    endLine: 55,
    startChar: 25,
    endChar: 35,
    text: "31/12/2025",
    comment: "Date format inconsistency",
    severity: "medium",
  },
]

// Mock sections
const mockSections: DocumentSection[] = [
  { id: "sec-1", title: "Definitions and Scope", startLine: 3, endLine: 12, level: 1 },
  { id: "sec-1-1", title: "Definitions", startLine: 4, endLine: 8, level: 2 },
  { id: "sec-1-2", title: "Scope of Application", startLine: 9, endLine: 12, level: 2 },
  { id: "sec-2", title: "Lawful Basis for Processing", startLine: 14, endLine: 23, level: 1 },
  { id: "sec-2-1", title: "General Principles", startLine: 15, endLine: 19, level: 2 },
  { id: "sec-2-2", title: "Special Categories", startLine: 20, endLine: 23, level: 2 },
  { id: "sec-3", title: "Rights of Data Subjects", startLine: 25, endLine: 33, level: 1 },
  { id: "sec-4", title: "Obligations of Controllers", startLine: 35, endLine: 39, level: 1 },
  { id: "sec-5", title: "Data Protection Officer", startLine: 41, endLine: 43, level: 1 },
  { id: "sec-6", title: "International Transfers", startLine: 45, endLine: 47, level: 1 },
  { id: "sec-7", title: "Enforcement", startLine: 49, endLine: 53, level: 1 },
  { id: "sec-8", title: "Final Provisions", startLine: 55, endLine: 58, level: 1 },
]

const LINES_PER_PAGE = 20

export function DocumentViewer({ currentTaskId }: { currentTaskId: string | null }) {
  const [zoomLevel, setZoomLevel] = useState(100)
  const [searchTerm, setSearchTerm] = useState("")
  const [showAnnotations, setShowAnnotations] = useState(true)
  const [showConflicts, setShowConflicts] = useState(true)
  const [showQuality, setShowQuality] = useState(true)
  const [selectedAnnotation, setSelectedAnnotation] = useState<DocumentAnnotation | null>(null)
  const [currentPage, setCurrentPage] = useState(1)
  const documentRef = useRef<HTMLDivElement>(null)
  const [documentLines, setDocumentLines] = useState<string[]>([])
  const [sections, setSections] = useState<DocumentSection[]>([])
  const [annotations, setAnnotations] = useState<DocumentAnnotation[]>([])
  const [loading, setLoading] = useState(false)
  const pendingScrollLine = useRef<number | null>(null)

  // Load document from backend
  useEffect(() => {
    if (!currentTaskId) {
      setDocumentLines(mockDocumentContent.split("\n"))
      setSections(mockSections)
      setAnnotations(mockAnnotations)
      setSelectedAnnotation(null)
      setCurrentPage(1)
      pendingScrollLine.current = null
      return
    }

    const loadDocument = async () => {
      setLoading(true)
      try {
        const [docResult, annoResult] = await Promise.all([
          a2aClient.getDocument(currentTaskId),
          a2aClient.getAnnotations(currentTaskId)
        ])
        setDocumentLines(docResult.lines)
        setSections(docResult.sections)
        setAnnotations(annoResult.annotations)
        setSelectedAnnotation(null)
        setCurrentPage(1)
        pendingScrollLine.current = null
      } catch (error) {
        console.error("Failed to load document:", error)
        // Fallback to mock
        setDocumentLines(mockDocumentContent.split("\n"))
        setSections(mockSections)
        setAnnotations(mockAnnotations)
        setSelectedAnnotation(null)
        setCurrentPage(1)
        pendingScrollLine.current = null
      } finally {
        setLoading(false)
      }
    }

    loadDocument()
  }, [currentTaskId])

  const totalPages = Math.max(1, Math.ceil(documentLines.length / LINES_PER_PAGE))

  useEffect(() => {
    setCurrentPage((prev) => {
      if (prev > totalPages) return totalPages
      if (prev < 1) return 1
      return prev
    })
  }, [totalPages])

  const getAnnotationColor = (annotation: DocumentAnnotation) => {
    if (annotation.type === "conflict") {
      switch (annotation.severity) {
        case "critical":
          return "bg-red-200 border-red-400 text-red-900"
        case "high":
          return "bg-orange-200 border-orange-400 text-orange-900"
        default:
          return "bg-yellow-200 border-yellow-400 text-yellow-900"
      }
    } else if (annotation.type === "quality") {
      return "bg-blue-200 border-blue-400 text-blue-900"
    }
    return "bg-gray-200 border-gray-400 text-gray-900"
  }

  const shouldShowAnnotation = (annotation: DocumentAnnotation) => {
    if (!showAnnotations) return false
    if (annotation.type === "conflict" && !showConflicts) return false
    if (annotation.type === "quality" && !showQuality) return false
    return true
  }

  const highlightText = (line: string, lineNumber: number) => {
    const lineAnnotations = annotations.filter(
      (ann) =>
        lineNumber >= ann.startLine &&
        lineNumber <= ann.endLine &&
        shouldShowAnnotation(ann),
    )

    if (lineAnnotations.length === 0) return line

    let highlightedLine = line
    lineAnnotations
      .sort((a, b) => {
        const aStart = lineNumber === a.startLine ? a.startChar : 0
        const bStart = lineNumber === b.startLine ? b.startChar : 0
        return bStart - aStart
      })
      .forEach((annotation) => {
        const startIndexBase = lineNumber === annotation.startLine ? annotation.startChar : 0
        const endIndexBase = lineNumber === annotation.endLine ? annotation.endChar : highlightedLine.length
        const safeStart = Math.max(0, Math.min(startIndexBase, highlightedLine.length))
        const safeEnd = Math.max(safeStart, Math.min(endIndexBase ?? highlightedLine.length, highlightedLine.length))

        if (safeStart === safeEnd) {
          return
        }

        const before = highlightedLine.substring(0, safeStart)
        const highlighted = highlightedLine.substring(safeStart, safeEnd)
        const after = highlightedLine.substring(safeEnd)

        highlightedLine = `${before}<span class="annotation ${getAnnotationColor(annotation)} px-1 rounded cursor-pointer" data-annotation-id="${annotation.id}" title="${annotation.comment}">${highlighted}</span>${after}`
      })

    return highlightedLine
  }

  const jumpToSection = (section: DocumentSection) => {
    const targetPage = Math.max(1, Math.ceil(section.startLine / LINES_PER_PAGE))
    pendingScrollLine.current = section.startLine
    setCurrentPage(targetPage)
  }

  const handleZoomChange = (value: number[]) => {
    setZoomLevel(value[0])
  }

  const resetZoom = () => {
    setZoomLevel(100)
  }

  const getCurrentPageLines = () => {
    const startLine = (currentPage - 1) * LINES_PER_PAGE
    const endLine = Math.min(startLine + LINES_PER_PAGE, documentLines.length)
    return documentLines.slice(startLine, endLine)
  }

  useEffect(() => {
    if (pendingScrollLine.current === null) {
      return
    }

    const lineId = `line-${pendingScrollLine.current}`
    const raf = requestAnimationFrame(() => {
      const element = document.getElementById(lineId)
      if (element) {
        element.scrollIntoView({ behavior: "smooth", block: "start" })
      }
      pendingScrollLine.current = null
    })

    return () => cancelAnimationFrame(raf)
  }, [currentPage, documentLines])

  const sectionsToRender = sections.length > 0 ? sections : mockSections
  const annotationLookup = useMemo(() => {
    const map = new Map<string, DocumentAnnotation>()
    annotations.forEach((annotation) => {
      map.set(annotation.id, annotation)
    })
    return map
  }, [annotations])

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-6 h-[800px]">
      {/* Document Navigation Sidebar */}
      <div className="lg:col-span-1">
        <Card className="h-full">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <BookOpen className="h-5 w-5" />
              Document Navigation
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <ScrollArea className="h-[700px]">
              <div className="p-4 space-y-2">
                {sectionsToRender.map((section) => (
                  <Button
                    key={section.id}
                    variant="ghost"
                    className={`w-full justify-start text-left h-auto py-2 px-2 ${
                      section.level === 2 ? "ml-4 text-sm" : ""
                    }`}
                    onClick={() => jumpToSection(section)}
                  >
                    <div>
                      <div className="font-medium">{section.title}</div>
                      <div className="text-xs text-muted-foreground">
                        Lines {section.startLine}-{section.endLine}
                      </div>
                    </div>
                  </Button>
                ))}
              </div>
            </ScrollArea>
          </CardContent>
        </Card>
      </div>

      {/* Main Document Viewer */}
      <div className="lg:col-span-2">
        <Card className="h-full">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2">
                <FileText className="h-5 w-5" />
                Document Viewer
              </CardTitle>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm">
                  <Download className="h-4 w-4 mr-2" />
                  Export
                </Button>
                <Button variant="outline" size="sm">
                  <Printer className="h-4 w-4 mr-2" />
                  Print
                </Button>
              </div>
            </div>

            {/* Toolbar */}
            <div className="flex items-center gap-4 pt-4">
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={() => setZoomLevel(Math.max(50, zoomLevel - 10))}>
                  <ZoomOut className="h-4 w-4" />
                </Button>
                <div className="w-24">
                  <Slider
                    value={[zoomLevel]}
                    onValueChange={handleZoomChange}
                    min={50}
                    max={200}
                    step={10}
                    className="w-full"
                  />
                </div>
                <Button variant="outline" size="sm" onClick={() => setZoomLevel(Math.min(200, zoomLevel + 10))}>
                  <ZoomIn className="h-4 w-4" />
                </Button>
                <Button variant="outline" size="sm" onClick={resetZoom}>
                  <RotateCcw className="h-4 w-4" />
                </Button>
                <span className="text-sm text-muted-foreground">{zoomLevel}%</span>
              </div>

              <Separator orientation="vertical" className="h-6" />

              <div className="flex items-center gap-2">
                <Toggle pressed={showAnnotations} onPressedChange={setShowAnnotations} size="sm">
                  <MessageSquare className="h-4 w-4 mr-1" />
                  Annotations
                </Toggle>
                <Toggle pressed={showConflicts} onPressedChange={setShowConflicts} size="sm">
                  <AlertTriangle className="h-4 w-4 mr-1" />
                  Conflicts
                </Toggle>
                <Toggle pressed={showQuality} onPressedChange={setShowQuality} size="sm">
                  <Eye className="h-4 w-4 mr-1" />
                  Quality
                </Toggle>
              </div>
            </div>

            {/* Search */}
            <div className="relative pt-2">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                placeholder="Search in document..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="pl-10"
              />
            </div>
          </CardHeader>

          <CardContent className="p-0">
            {loading && (
              <div className="px-6 py-2 text-sm text-muted-foreground border-b">Loading document…</div>
            )}
            <ScrollArea className="h-[500px]">
              <div
                ref={documentRef}
                className="p-6 font-mono text-sm leading-relaxed"
                style={{ fontSize: `${zoomLevel}%` }}
              >
                {getCurrentPageLines().map((line, index) => {
                  const globalLineNumber = (currentPage - 1) * LINES_PER_PAGE + index + 1
                  const highlightedLine = highlightText(line, globalLineNumber)
                  const isSearchMatch = searchTerm && line.toLowerCase().includes(searchTerm.toLowerCase())

                  return (
                    <div
                      key={globalLineNumber}
                      id={`line-${globalLineNumber}`}
                      className={`flex gap-4 py-1 px-2 rounded ${
                        isSearchMatch ? "bg-yellow-100" : ""
                      } hover:bg-muted/50`}
                    >
                      <span className="text-muted-foreground text-xs w-8 flex-shrink-0 text-right">{globalLineNumber}</span>
                      <div
                        className="flex-1"
                        dangerouslySetInnerHTML={{ __html: highlightedLine }}
                        onClick={(e) => {
                          const target = e.target as HTMLElement
                          if (target.classList.contains("annotation")) {
                            const annotationId = target.getAttribute("data-annotation-id")
                            const annotation = annotationId ? annotationLookup.get(annotationId) : undefined
                            if (annotation) {
                              setSelectedAnnotation(annotation)
                            }
                          }
                        }}
                      />
                    </div>
                  )
                })}
              </div>
            </ScrollArea>

            {/* Pagination */}
            <div className="flex items-center justify-between p-4 border-t">
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setCurrentPage(Math.max(1, currentPage - 1))}
                  disabled={currentPage === 1}
                >
                  <ChevronLeft className="h-4 w-4" />
                  Previous
                </Button>
                <span className="text-sm text-muted-foreground">
                  Page {currentPage} of {totalPages}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setCurrentPage(Math.min(totalPages, currentPage + 1))}
                  disabled={currentPage === totalPages}
                >
                  Next
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
              <div className="text-sm text-muted-foreground">{documentLines.length} lines total</div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Annotation Details Sidebar */}
      <div className="lg:col-span-1">
        <Card className="h-full">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <MessageSquare className="h-5 w-5" />
              Annotations
            </CardTitle>
            <CardDescription>Click on highlighted text to view details</CardDescription>
          </CardHeader>
          <CardContent>
            <ScrollArea className="h-[600px]">
              {selectedAnnotation ? (
                <div className="space-y-4">
                  <div>
                    <div className="flex items-center gap-2 mb-2">
                      <Badge className={getAnnotationColor(selectedAnnotation)}>
                        {selectedAnnotation.type.toUpperCase()}
                      </Badge>
                      {selectedAnnotation.severity && (
                        <Badge variant="outline">{selectedAnnotation.severity.toUpperCase()}</Badge>
                      )}
                    </div>
                    <h4 className="font-semibold">Selected Text</h4>
                    <p className="text-sm bg-muted p-2 rounded mt-1">“{selectedAnnotation.text}”</p>
                  </div>

                  <div>
                    <h4 className="font-semibold">Comment</h4>
                    <p className="text-sm text-muted-foreground mt-1">{selectedAnnotation.comment}</p>
                  </div>

                  <div>
                    <h4 className="font-semibold">Location</h4>
                    <p className="text-sm text-muted-foreground mt-1">
                      Line {selectedAnnotation.startLine}, Characters {selectedAnnotation.startChar}-
                      {selectedAnnotation.endChar}
                    </p>
                  </div>

                  {selectedAnnotation.conflictId && (
                    <div>
                      <h4 className="font-semibold">Related Conflict</h4>
                      <Button variant="outline" size="sm" className="mt-1 bg-transparent">
                        View Conflict Details
                      </Button>
                    </div>
                  )}

                  <Separator />

                  <div className="space-y-2">
                    <Button variant="outline" size="sm" className="w-full bg-transparent">
                      Add Comment
                    </Button>
                    <Button variant="outline" size="sm" className="w-full bg-transparent">
                      Mark as Resolved
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="text-center py-8">
                    <MessageSquare className="h-12 w-12 text-muted-foreground mx-auto mb-4" />
                    <h3 className="text-lg font-semibold mb-2">No annotation selected</h3>
                    <p className="text-muted-foreground text-sm">
                      Click on highlighted text in the document to view annotation details
                    </p>
                  </div>

                  <Separator />

                  <div>
                    <h4 className="font-semibold mb-3">All Annotations</h4>
                    <div className="space-y-2">
                      {annotations.map((annotation) => (
                        <Button
                          key={annotation.id}
                          variant="ghost"
                          className="w-full justify-start h-auto py-2 px-2"
                          onClick={() => setSelectedAnnotation(annotation)}
                        >
                          <div className="text-left">
                            <div className="flex items-center gap-2 mb-1">
                              <Badge className={getAnnotationColor(annotation)} size="sm">
                                {annotation.type}
                              </Badge>
                              {annotation.severity && (
                                <Badge variant="outline" size="sm">
                                  {annotation.severity}
                                </Badge>
                              )}
                            </div>
                            <div className="text-xs text-muted-foreground">
                              Line {annotation.startLine}: “{annotation.text}”
                            </div>
                          </div>
                        </Button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </ScrollArea>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
