import clsx from 'clsx'
import { ChevronRight, ImageIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { formatAmount } from '@/shared/format'
import { Drawer } from '@/shared/ui/Drawer'

import { useLeadImages, useLeadItems, type ItemsPayload, type LeadImage } from './api'
import { ImagesTab } from './ImagesTab'
import { ItemsTab } from './ItemsTab'
import { MediaThumb, mediaCount } from './MediaThumb'

type Tab = 'design' | 'stage' | 'items' | 'garland'

const TITLES: Record<Tab, string> = { design: 'Design references', stage: 'Stage / venue', items: 'Items & materials', garland: 'Garland' }

const TAB_LABELS: Record<Tab, string> = { design: 'Design', stage: 'Stage', items: 'Items', garland: 'Garland' }

/**
 * Design, Stage, Items and Garland summary cards, plus the drawer they open.
 * Used on the lead page, and on the event page after the lead is converted.
 */
export function LeadReferences({ leadId, eyebrow, canWrite }: { leadId: number; eyebrow: string; canWrite: boolean }) {
  const [tab, setTab] = useState<Tab | null>(null)
  const images = useLeadImages(leadId)
  const items = useLeadItems(leadId)
  const garland = useLeadItems(leadId, 'garland')
  const design = (images.data ?? []).filter((i) => i.section === 'design')
  const stage = (images.data ?? []).filter((i) => i.section === 'stage')
  const garlandMedia = (images.data ?? []).filter((i) => i.section === 'garland')

  return (
    <>
      <ImagesCard title="Design" images={design} loading={images.isLoading} error={!!images.error} onOpen={() => setTab('design')} />
      <ImagesCard title="Stage / venue" images={stage} loading={images.isLoading} error={!!images.error} onOpen={() => setTab('stage')} />
      <ItemsCard title="Items" items={items} empty="No materials yet" canWrite={canWrite} onOpen={() => setTab('items')} />
      <ItemsCard title="Garland" items={garland} empty="No garlands yet" canWrite={canWrite} media={garlandMedia} onOpen={() => setTab('garland')} />

      <Drawer
        open={tab !== null}
        onClose={() => setTab(null)}
        eyebrow={eyebrow}
        title={tab ? TITLES[tab] : ''}
        header={
          <div role="tablist" aria-label="Sections" className="flex gap-1">
            {(['design', 'stage', 'items', 'garland'] as const).map((t) => (
              <button
                key={t}
                role="tab"
                aria-selected={tab === t}
                onClick={() => setTab(t)}
                className={clsx('h-11 rounded-full px-4 text-sm', tab === t ? 'bg-brand-700 text-white' : 'bg-white text-stone-600 ring-1 ring-stone-200')}
              >
                {TAB_LABELS[t]}
              </button>
            ))}
          </div>
        }
      >
        {tab === 'design' && <ImagesTab key="design" leadId={leadId} section="design" canWrite={canWrite} />}
        {tab === 'stage' && <ImagesTab key="stage" leadId={leadId} section="stage" canWrite={canWrite} />}
        {tab === 'items' && <ItemsTab leadId={leadId} canWrite={canWrite} />}
        {tab === 'garland' && (
          <div className="space-y-6">
            <ItemsTab key="garland" leadId={leadId} section="garland" canWrite={canWrite} />
            <section className="space-y-3 border-t border-stone-200 pt-5">
              <h3 className="text-sm font-semibold tracking-wide text-stone-800 uppercase">Photos & videos</h3>
              <ImagesTab key="garland-media" leadId={leadId} section="garland" canWrite={canWrite} />
            </section>
          </div>
        )}
      </Drawer>
    </>
  )
}

function ItemsCard({
  title,
  items,
  empty,
  canWrite,
  media,
  onOpen,
}: {
  title: string
  items: { data?: ItemsPayload; isLoading: boolean; error: unknown }
  empty: string
  canWrite: boolean
  media?: LeadImage[]
  onOpen: () => void
}) {
  const { data, isLoading, error } = items
  const extra = media?.length ? ` · ${mediaCount(media)}` : ''
  return (
    <SummaryCard title={title} count={data ? `${data.count} item${data.count === 1 ? '' : 's'}${extra}` : undefined} onOpen={onOpen}>
      {isLoading && <Skeleton rows />}
      {!!error && <p className="text-sm text-red-700">Couldn't load items.</p>}
      {data && data.count === 0 && !media?.length && (
        <p className="text-sm text-stone-500">
          {empty}
          {canWrite ? ' — tap to add' : ''}.
        </p>
      )}
      {data && data.count > 0 && (
        <>
          <ul className="space-y-1 text-sm">
            {data.items.slice(0, 3).map((i) => (
              <li key={i.id} className="flex justify-between gap-3">
                <span className="truncate text-stone-700">{i.name}</span>
                <span className="shrink-0 tabular-nums">{formatAmount(i.amount)}</span>
              </li>
            ))}
          </ul>
          {data.count > 3 && <p className="mt-1 text-xs text-stone-500">+{data.count - 3} more</p>}
          <div className="mt-2 flex justify-between border-t border-stone-100 pt-2 text-sm font-semibold">
            <span>Total</span>
            <span className="tabular-nums">{formatAmount(data.total)}</span>
          </div>
        </>
      )}
      {!!media?.length && (
        <span className={clsx('grid grid-cols-3 gap-2', data && data.count > 0 && 'mt-3')}>
          {media.slice(0, 3).map((img) => (
            <MediaThumb key={img.id} item={img} className="aspect-square w-full rounded-lg" />
          ))}
        </span>
      )}
    </SummaryCard>
  )
}

function SummaryCard({ title, count, onOpen, children }: { title: string; count?: string; onOpen: () => void; children: ReactNode }) {
  return (
    <button
      onClick={onOpen}
      className="block w-full rounded-xl border border-stone-200 bg-white p-5 text-left transition hover:border-brand-300 focus-visible:outline-2 focus-visible:outline-brand-700"
    >
      <span className="mb-3 flex items-center gap-2">
        <span className="font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">{title}</span>
        {count && (
          <span className="ml-auto flex items-center text-xs text-stone-500">
            {count} <ChevronRight className="size-3.5" />
          </span>
        )}
      </span>
      {children}
    </button>
  )
}

function ImagesCard({ title, images, loading, error, onOpen }: { title: string; images: LeadImage[]; loading: boolean; error: boolean; onOpen: () => void }) {
  return (
    <SummaryCard title={title} count={loading || error ? undefined : mediaCount(images)} onOpen={onOpen}>
      {loading && <Skeleton />}
      {error && <span className="text-sm text-red-700">Couldn't load images.</span>}
      {!loading && !error && images.length === 0 && (
        <span className="flex items-center gap-2 text-sm text-stone-500">
          <ImageIcon className="size-4" /> No photos or videos yet
        </span>
      )}
      {images.length > 0 && (
        <span className="grid grid-cols-3 gap-2">
          {images.slice(0, 3).map((img) => (
            <MediaThumb key={img.id} item={img} className="aspect-square w-full rounded-lg" />
          ))}
        </span>
      )}
    </SummaryCard>
  )
}

function Skeleton({ rows }: { rows?: boolean }) {
  return rows ? (
    <span className="block space-y-2" aria-busy="true">
      <span className="block h-4 animate-pulse rounded bg-stone-100" />
      <span className="block h-4 w-2/3 animate-pulse rounded bg-stone-100" />
    </span>
  ) : (
    <span className="grid grid-cols-3 gap-2" aria-busy="true">
      {[0, 1, 2].map((n) => (
        <span key={n} className="aspect-square animate-pulse rounded-lg bg-stone-100" />
      ))}
    </span>
  )
}
