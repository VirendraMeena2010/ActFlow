export function BrandMark({ className = '' }: { className?: string }) {
  return (
    <svg className={`af-brand-mark ${className}`} viewBox="0 0 32 32" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M3 26 15 5h7L10 26H3Zm16-11 7 11h-8l-3-5 4-6Z" />
    </svg>
  )
}
