/** P / B / G tags on a lead's numbers: primary, bride, groom. */

export type PhoneTag = 'P' | 'B' | 'G' | ''

export const PHONE_TAGS: { value: PhoneTag; label: string }[] = [
  { value: '', label: '–' },
  { value: 'P', label: 'P' },
  { value: 'B', label: 'B' },
  { value: 'G', label: 'G' },
]

export const TAG_NAMES: Record<Exclude<PhoneTag, ''>, string> = { P: 'Primary', B: 'Bride', G: 'Groom' }
export const TAG_STYLES: Record<Exclude<PhoneTag, ''>, string> = { P: 'bg-brand-100 text-brand-800', B: 'bg-pink-100 text-pink-800', G: 'bg-sky-100 text-sky-800' }

export interface MobileEntry {
  digits: string
  tag: PhoneTag
}

/** A lead's numbers as form entries: [phone, ...extra_phones] with their tags. */
export function toEntries(phones: string[], tags: string[] = []): MobileEntry[] {
  return phones.map((p, i) => ({ digits: p.replace(/\D/g, '').slice(-10), tag: (tags[i] ?? '') as PhoneTag }))
}

/** Entries back to what the server takes. Emptied boxes are dropped, together with their tags. */
export function fromEntries(entries: MobileEntry[]) {
  const [first, ...rest] = entries
  const kept = rest.filter((e) => e.digits)
  return { phone: `+91${first?.digits ?? ''}`, extra_phones: kept.map((e) => `+91${e.digits}`), phone_tags: [first?.tag ?? '', ...kept.map((e) => e.tag)] }
}
