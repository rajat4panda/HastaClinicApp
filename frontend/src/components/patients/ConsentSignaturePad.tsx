/**
 * ConsentSignaturePad.tsx
 *
 * Digital signature capture using an HTML canvas.
 * On submit:
 *   1. Exports canvas as a PNG data-URL
 *   2. Uploads to backend presigned URL (or falls back to base64 direct storage)
 *   3. Calls onSigned(url) so the parent form can PATCH /consent
 *
 * Usage:
 *   <ConsentSignaturePad
 *     patientName="Priya Sharma"
 *     onSigned={(url) => recordConsent({ signature_url: url })}
 *     onCancel={() => setShowPad(false)}
 *   />
 */

import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface Props {
  patientName: string
  onSigned: (signatureUrl: string) => void | Promise<void>
  onCancel?: () => void
  isLoading?: boolean
}

export function ConsentSignaturePad({ patientName, onSigned, onCancel, isLoading }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [isDrawing, setIsDrawing] = useState(false)
  const [isEmpty, setIsEmpty] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const lastPos = useRef<{ x: number; y: number } | null>(null)

  // ── Canvas setup ───────────────────────────────────────────────────────────

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')!
    ctx.lineWidth = 2
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = '#1e293b'
    // HiDPI fix
    const dpr = window.devicePixelRatio || 1
    const rect = canvas.getBoundingClientRect()
    canvas.width = rect.width * dpr
    canvas.height = rect.height * dpr
    ctx.scale(dpr, dpr)
  }, [])

  const getPos = (e: React.MouseEvent | React.TouchEvent): { x: number; y: number } => {
    const canvas = canvasRef.current!
    const rect = canvas.getBoundingClientRect()
    if ('touches' in e) {
      return {
        x: e.touches[0].clientX - rect.left,
        y: e.touches[0].clientY - rect.top,
      }
    }
    return { x: e.clientX - rect.left, y: e.clientY - rect.top }
  }

  const startDraw = useCallback((e: React.MouseEvent | React.TouchEvent) => {
    e.preventDefault()
    setIsDrawing(true)
    setIsEmpty(false)
    const pos = getPos(e)
    lastPos.current = pos
    const ctx = canvasRef.current!.getContext('2d')!
    ctx.beginPath()
    ctx.moveTo(pos.x, pos.y)
  }, [])

  const draw = useCallback(
    (e: React.MouseEvent | React.TouchEvent) => {
      if (!isDrawing) return
      e.preventDefault()
      const pos = getPos(e)
      const ctx = canvasRef.current!.getContext('2d')!
      ctx.lineTo(pos.x, pos.y)
      ctx.stroke()
      lastPos.current = pos
    },
    [isDrawing],
  )

  const stopDraw = useCallback(() => {
    setIsDrawing(false)
    lastPos.current = null
  }, [])

  const clearCanvas = useCallback(() => {
    const canvas = canvasRef.current!
    const ctx = canvas.getContext('2d')!
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    setIsEmpty(true)
  }, [])

  // ── Submit ─────────────────────────────────────────────────────────────────

  const handleSubmit = async () => {
    if (isEmpty) return
    setSubmitting(true)
    try {
      const canvas = canvasRef.current!
      // Export as data URL (base64 PNG)
      // In production: upload to S3 presigned URL and store the CDN URL.
      // For now we store the data URL directly — replace with upload logic as needed.
      const dataUrl = canvas.toDataURL('image/png')
      await onSigned(dataUrl)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-4">
      {/* Consent text */}
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <p className="font-semibold mb-1">Digital Consent Declaration</p>
        <p>
          I, <span className="font-semibold">{patientName}</span>, consent to the proposed
          aesthetic/dental procedures and confirm that all information provided is accurate. I
          understand the nature of the treatment, potential risks, and post-treatment care
          requirements.
        </p>
      </div>

      {/* Canvas */}
      <div className="space-y-1">
        <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          Sign below
        </p>
        <div
          className={cn(
            'relative rounded-lg border-2 border-dashed border-slate-300 bg-slate-50',
            'transition-colors',
            isDrawing && 'border-teal-400 bg-white',
          )}
          style={{ height: 160 }}
        >
          <canvas
            ref={canvasRef}
            className="absolute inset-0 w-full h-full cursor-crosshair rounded-lg touch-none"
            onMouseDown={startDraw}
            onMouseMove={draw}
            onMouseUp={stopDraw}
            onMouseLeave={stopDraw}
            onTouchStart={startDraw}
            onTouchMove={draw}
            onTouchEnd={stopDraw}
          />
          {isEmpty && (
            <p className="pointer-events-none absolute inset-0 flex items-center justify-center text-sm text-slate-400 select-none">
              Draw your signature here
            </p>
          )}
        </div>
        <p className="text-xs text-muted-foreground">
          Signed electronically — {new Date().toLocaleString()}
        </p>
      </div>

      {/* Actions */}
      <div className="flex gap-2 justify-end">
        <Button variant="ghost" size="sm" onClick={clearCanvas} disabled={isEmpty || submitting}>
          Clear
        </Button>
        {onCancel && (
          <Button variant="outline" size="sm" onClick={onCancel} disabled={submitting}>
            Cancel
          </Button>
        )}
        <Button
          size="sm"
          onClick={handleSubmit}
          disabled={isEmpty || submitting || isLoading}
          className="bg-teal-600 hover:bg-teal-700 text-white"
        >
          {submitting || isLoading ? 'Saving…' : 'Confirm & Sign'}
        </Button>
      </div>
    </div>
  )
}
