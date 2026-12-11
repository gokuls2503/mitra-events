/**
 * Smaller WebP copies of website photos, for <img srcSet>.
 *
 * The backend writes "x.jpg.w640.webp", "x.jpg.w1280.webp" and "x.jpg.w1920.webp" next to every
 * uploaded photo (apps.core.images), and the same copies sit next to the built-in photos in
 * public/images. The browser picks the smallest one that is sharp enough for the screen, so a phone
 * loads ~60 KB instead of a multi-MB original. nginx serves the original if a copy is ever missing.
 */
const WIDTHS = [640, 1280, 1920]
const RESIZABLE = /^\/(media|images)\/[^\s,]+\.(jpe?g|png|webp)$/i

export function photoSrcSet(url: string | null | undefined) {
  if (!url || !RESIZABLE.test(url) || /\.w\d+\.webp$/i.test(url)) return undefined
  return WIDTHS.map((w) => `${url}.w${w}.webp ${w}w`).join(', ')
}

/** `sizes` for the common layouts: how wide the photo shows on screen. */
export const PHOTO_SIZES = {
  full: '100vw',
  half: '(min-width: 768px) 50vw, 100vw',
  third: '(min-width: 640px) 33vw, 100vw',
  card: '(min-width: 1024px) 33vw, (min-width: 640px) 50vw, 100vw',
  grid: '(min-width: 768px) 33vw, 50vw',
  gallery: '(min-width: 1024px) 25vw, (min-width: 768px) 33vw, 50vw',
  avatar: '44px',
} as const
