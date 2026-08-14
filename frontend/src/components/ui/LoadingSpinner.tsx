interface Props {
  size?:    'sm' | 'md' | 'lg'
  message?: string
  fullPage?: boolean
}

const sizes = { sm: 'h-4 w-4', md: 'h-8 w-8', lg: 'h-12 w-12' }

export function LoadingSpinner({ size = 'md', message, fullPage }: Props) {
  const spinner = (
    <div className="flex flex-col items-center gap-3">
      <svg
        className={`animate-spin text-[#1B4F8A] ${sizes[size]}`}
        fill="none"
        viewBox="0 0 24 24"
      >
        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/>
        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"/>
      </svg>
      {message && <p className="text-sm text-gray-500">{message}</p>}
    </div>
  )

  if (fullPage) {
    return (
      <div className="flex h-full min-h-[400px] items-center justify-center">
        {spinner}
      </div>
    )
  }
  return spinner
}
