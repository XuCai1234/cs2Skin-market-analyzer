import type { ImgHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

const fallbackImage = '/empty-weapon.webp'

interface Props extends Omit<ImgHTMLAttributes<HTMLImageElement>, 'src'> {
  src?: string | null
  frameClassName?: string
}

export function ItemImage({ src, alt, className, frameClassName, loading = 'lazy', ...props }: Props) {
  return (
    <span className={cn('flex shrink-0 items-center justify-center overflow-hidden bg-surface-elevated', frameClassName)}>
      <img
        {...props}
        src={src || fallbackImage}
        alt={alt}
        loading={loading}
        decoding="async"
        className={cn('h-full w-full object-contain', className)}
        onError={(event) => {
          if (event.currentTarget.dataset.fallback === 'true') return
          event.currentTarget.dataset.fallback = 'true'
          event.currentTarget.src = fallbackImage
        }}
      />
    </span>
  )
}
