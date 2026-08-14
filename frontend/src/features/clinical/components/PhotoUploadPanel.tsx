/**
 * HASTA — Clinical Photos · Editorial Wellness
 *
 * Before / after photo upload for a consultation encounter.
 * Two side-by-side columns with uppercase labels, upload pill, and a
 * grid of thumbnails (3-col) with hover-to-delete affordance.
 *
 * All hooks preserved verbatim:
 *   useQuery(['clinical-photos', encounterId])
 *   useMutation upload → POST /clinical/encounters/:id/photos
 *   useMutation deletePhoto → DELETE /clinical/encounters/:id/photos
 */
import { useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Upload, Trash2, ImageOff, Loader2 } from 'lucide-react'
import axios from '@/lib/axios'

interface PhotoListResponse {
  encounterId:  string
  beforePhotos: string[]
  afterPhotos:  string[]
}

interface Props {
  encounterId: string
  readOnly?:   boolean
}

function photoUrl(path: string) {
  return `/api/v1/clinical/photos/${path}`
}

export function PhotoUploadPanel({ encounterId, readOnly = false }: Props) {
  const qc        = useQueryClient()
  const beforeRef = useRef<HTMLInputElement>(null)
  const afterRef  = useRef<HTMLInputElement>(null)

  const { data: photos, isLoading } = useQuery<PhotoListResponse>({
    queryKey: ['clinical-photos', encounterId],
    queryFn:  () => axios.get(`/clinical/encounters/${encounterId}/photos`).then(r => r.data),
  })

  const upload = useMutation({
    mutationFn: async ({ file, photoType }: { file: File; photoType: 'before' | 'after' }) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('photo_type', photoType)
      return axios.post(`/clinical/encounters/${encounterId}/photos`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['clinical-photos', encounterId] }),
  })

  const deletePhoto = useMutation({
    mutationFn: ({ url, photoType }: { url: string; photoType: 'before' | 'after' }) =>
      axios.delete(`/clinical/encounters/${encounterId}/photos`, {
        data: { photoType, url },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['clinical-photos', encounterId] }),
  })

  function handleFileChange(
    e: React.ChangeEvent<HTMLInputElement>,
    photoType: 'before' | 'after',
  ) {
    const file = e.target.files?.[0]
    if (!file) return
    upload.mutate({ file, photoType })
    e.target.value = ''
  }

  if (isLoading) {
    return (
      <div
        className="flex items-center justify-center gap-2 py-10"
        style={{ color: 'var(--ink-400)', fontSize: '12.5px' }}
      >
        <Loader2 size={13} className="animate-spin" />
        Loading photos…
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
      {(['before', 'after'] as const).map(type => {
        const photoList = type === 'before' ? (photos?.beforePhotos ?? []) : (photos?.afterPhotos ?? [])
        const inputRef  = type === 'before' ? beforeRef : afterRef

        return (
          <div key={type}>
            <div className="flex items-center justify-between mb-2.5">
              <div className="flex items-center gap-2">
                <span
                  className="w-1.5 h-1.5 rounded-full"
                  style={{
                    background: type === 'before' ? 'var(--mon-500)' : 'var(--gold-500)',
                  }}
                />
                <h4
                  style={{
                    fontSize: '10px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    textTransform: 'uppercase',
                    color: 'var(--ink-500)',
                  }}
                >
                  {type} photos
                </h4>
                {photoList.length > 0 && (
                  <span
                    style={{
                      fontSize: '11px',
                      fontFamily: 'var(--font-mono)',
                      color: 'var(--ink-400)',
                      letterSpacing: '0.02em',
                    }}
                  >
                    · {photoList.length}
                  </span>
                )}
              </div>

              {!readOnly && (
                <>
                  <input
                    ref={inputRef}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    className="hidden"
                    onChange={e => handleFileChange(e, type)}
                  />
                  <button
                    type="button"
                    onClick={() => inputRef.current?.click()}
                    disabled={upload.isPending}
                    className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive disabled:opacity-50"
                    style={{
                      background: 'white',
                      border: '1px solid var(--linen-300)',
                      color: 'var(--ink-700)',
                      fontWeight: 500,
                      letterSpacing: '-0.005em',
                    }}
                    onMouseEnter={(e) => {
                      if (!upload.isPending) e.currentTarget.style.background = 'var(--linen-100)'
                    }}
                    onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
                  >
                    {upload.isPending ? (
                      <Loader2 size={11} className="animate-spin" />
                    ) : (
                      <Upload size={11} />
                    )}
                    {upload.isPending ? 'Uploading…' : 'Upload'}
                  </button>
                </>
              )}
            </div>

            {photoList.length === 0 ? (
              <div
                className="flex flex-col items-center justify-center rounded-xl h-28"
                style={{
                  background: 'var(--linen-50)',
                  border: '1px dashed var(--linen-400)',
                }}
              >
                <ImageOff size={18} style={{ color: 'var(--ink-400)', opacity: 0.6 }} />
                <span
                  className="mt-1.5"
                  style={{
                    fontSize: '11px',
                    color: 'var(--ink-400)',
                    fontStyle: 'italic',
                  }}
                >
                  No {type} photos yet
                </span>
              </div>
            ) : (
              <div className="grid grid-cols-3 gap-2">
                {photoList.map(url => (
                  <div
                    key={url}
                    className="relative group rounded-lg overflow-hidden aspect-square"
                    style={{
                      background: 'var(--linen-100)',
                      border: '1px solid var(--linen-300)',
                    }}
                  >
                    <img
                      src={photoUrl(url)}
                      alt={`${type} photo`}
                      className="w-full h-full object-cover"
                      onError={e => {
                        (e.target as HTMLImageElement).src = ''
                        ;(e.target as HTMLImageElement).className = 'hidden'
                      }}
                    />
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() => deletePhoto.mutate({ url, photoType: type })}
                        className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity duration-decisive"
                        style={{
                          background: 'rgba(11,24,17,0.55)',
                          color: 'var(--linen-50)',
                        }}
                        aria-label="Delete photo"
                      >
                        <Trash2 size={16} />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
