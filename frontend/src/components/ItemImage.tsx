import type { ImgHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'
import { API_BASE } from '@/lib/env'

const fallbackImage = '/empty-weapon.webp'

/** App 壳里接口返回的是同源相对路径，需要补上 API 域名 */
function assetUrl(path: string) {
  return API_BASE && path.startsWith('/') ? `${API_BASE}${path}` : path
}

interface Props extends Omit<ImgHTMLAttributes<HTMLImageElement>, 'src'> {
  src?: string | null
  frameClassName?: string
}

export function ItemImage({ src, alt, className, frameClassName, loading = 'lazy', ...props }: Props) {
  return (
    <span className={cn('flex shrink-0 items-center justify-center overflow-hidden bg-surface-elevated', frameClassName)}>
      <img
        {...props}
        src={assetUrl(src || fallbackImage)}
        alt={alt}
        loading={loading}
        decoding="async"
        className={cn('h-full w-full object-contain', className)}
        onError={(event) => {
          if (event.currentTarget.dataset.fallback === 'true') return
          event.currentTarget.dataset.fallback = 'true'
          event.currentTarget.src = assetUrl(fallbackImage)
        }}
      />
    </span>
  )
}
