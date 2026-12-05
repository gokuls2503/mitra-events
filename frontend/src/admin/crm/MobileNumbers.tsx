import clsx from 'clsx'
import { Plus } from 'lucide-react'
import { useId } from 'react'

import { PHONE_TAGS, TAG_NAMES, TAG_STYLES, type MobileEntry, type PhoneTag } from './phoneTags'

const MAX_MOBILES = 5

/** Small "P" / "B" / "G" tag shown next to a number. Nothing for an untagged number. */
export function PhoneTagBadge({ tag, className }: { tag?: string; className?: string }) {
  if (tag !== 'P' && tag !== 'B' && tag !== 'G') return null
  return (
    <span
      title={TAG_NAMES[tag]}
      aria-label={TAG_NAMES[tag]}
      className={clsx('inline-grid size-5 place-items-center rounded text-[11px] font-bold not-italic', TAG_STYLES[tag], className)}
    >
      {tag}
    </span>
  )
}

/**
 * Up to five mobile numbers, each with a fixed "+91" in front and a P / B / G tag
 * (primary, bride, groom) after it. The first is required and can't be removed. Extra
 * boxes have no remove control: an emptied box is dropped on save. A number repeated
 * in a later box blocks saving.
 */
export function MobileNumbers({ values, onChange }: { values: MobileEntry[]; onChange: (values: MobileEntry[]) => void }) {
  const baseId = useId()
  // Only one number can be the primary: choosing P on one clears it from the others.
  const set = (i: number, patch: Partial<MobileEntry>) =>
    onChange(values.map((v, j) => (j === i ? { ...v, ...patch } : patch.tag === 'P' && v.tag === 'P' ? { ...v, tag: '' } : v)))

  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-1.5">
        <label htmlFor={`${baseId}-0`} className="text-sm font-medium text-stone-700">
          Mobile *
        </label>
        {values.length < MAX_MOBILES && (
          <button
            type="button"
            onClick={() => onChange([...values, { digits: '', tag: '' }])}
            aria-label="Add another mobile number"
            // Small plus; the ::after layer gives it a comfortable tap area.
            className="relative grid size-5 place-items-center text-brand-700 after:absolute after:-inset-3 after:content-[''] hover:text-brand-900"
          >
            <Plus className="size-4" strokeWidth={2.5} />
          </button>
        )}
      </div>
      <div className="space-y-2">
        {values.map(({ digits, tag }, i) => {
          const sameAs = digits ? values.findIndex((other, j) => j < i && other.digits === digits) : -1
          return (
            <div key={i}>
              <div className="flex gap-2">
                <div className="flex min-w-0 flex-1 rounded-lg border border-stone-300 bg-white shadow-xs focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-200">
                  <span className="flex items-center border-r border-stone-200 px-3 text-sm text-stone-500 select-none" aria-hidden="true">
                    +91
                  </span>
                  <input
                    id={`${baseId}-${i}`}
                    type="tel"
                    inputMode="numeric"
                    autoComplete={i === 0 ? 'tel-national' : 'off'}
                    aria-label={i === 0 ? undefined : `Mobile number ${i + 1}`}
                    placeholder="10-digit number"
                    required={i === 0}
                    maxLength={10}
                    pattern="[6-9][0-9]{9}"
                    title="A 10-digit Indian mobile number, e.g. 9876543210"
                    value={digits}
                    onChange={(e) => set(i, { digits: e.target.value.replace(/\D/g, '').slice(0, 10) })}
                    ref={(el) => el?.setCustomValidity(sameAs >= 0 ? 'Each mobile number should be different.' : '')}
                    aria-invalid={sameAs >= 0 || undefined}
                    className="block w-full min-w-0 rounded-r-lg bg-white px-3 py-2 text-sm tabular-nums focus:outline-none"
                  />
                </div>
                <select
                  aria-label={`Whose number is mobile ${i + 1}: primary, bride or groom`}
                  title="P = primary · B = bride · G = groom"
                  value={tag}
                  onChange={(e) => set(i, { tag: e.target.value as PhoneTag })}
                  className={clsx(
                    'w-16 shrink-0 rounded-lg border border-stone-300 px-2 text-sm font-semibold shadow-xs focus:border-brand-500 focus:ring-2 focus:ring-brand-200 focus:outline-none',
                    tag ? TAG_STYLES[tag] : 'bg-white text-stone-500',
                  )}
                >
                  {PHONE_TAGS.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              {sameAs >= 0 && <p className="mt-1 text-xs text-red-600">Same as mobile {sameAs + 1}. Each number should be different.</p>}
            </div>
          )
        })}
      </div>
      <p className="mt-1 text-xs text-stone-500">P = primary (the lead's main number; only one) · B = bride · G = groom</p>
    </div>
  )
}
