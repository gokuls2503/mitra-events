import { EVENT_TYPE_LABELS } from '@/public/api'

import type { BookingStatus, FollowUpKind, LeadSource, LeadStatus } from './api'

export const LEAD_STATUSES: { value: LeadStatus; label: string }[] = [
  { value: 'NEW', label: 'New' },
  { value: 'CONTACTED', label: 'Contacted' },
  { value: 'MEETING', label: 'Meeting / site visit' },
  { value: 'QUOTATION_SENT', label: 'Quotation sent' },
  { value: 'NEGOTIATION', label: 'Negotiation' },
  { value: 'WON', label: 'Won' },
  { value: 'LOST', label: 'Lost' },
  { value: 'CANCELLED', label: 'Cancelled' },
]
/** Closed stages: no follow-ups, no new quotations or booking until moved back. */
export const CLOSED_STATUSES: LeadStatus[] = ['LOST', 'CANCELLED']
export const OPEN_STATUSES: LeadStatus[] = ['NEW', 'CONTACTED', 'MEETING', 'QUOTATION_SENT', 'NEGOTIATION']

export const LEAD_SOURCES: { value: LeadSource; label: string }[] = [
  { value: 'PHONE', label: 'Phone call' },
  { value: 'WHATSAPP', label: 'WhatsApp' },
  { value: 'WALK_IN', label: 'Walk-in' },
  { value: 'INSTAGRAM', label: 'Instagram' },
  { value: 'FACEBOOK', label: 'Facebook' },
  { value: 'REFERRAL', label: 'Referral' },
  { value: 'HALL_REFERRAL', label: 'Hall referral' },
  { value: 'WEBSITE', label: 'Website' },
  { value: 'ESTIMATOR', label: 'Website cost estimator' },
  { value: 'OTHER', label: 'Other' },
]

export const FOLLOW_UP_KINDS: { value: FollowUpKind; label: string }[] = [
  { value: 'CALL', label: 'Call' },
  { value: 'WHATSAPP', label: 'WhatsApp' },
  { value: 'MEETING', label: 'Meeting' },
  { value: 'SITE_VISIT', label: 'Site visit' },
  { value: 'EMAIL', label: 'Email' },
]

export const BOOKING_STATUSES: { value: BookingStatus; label: string }[] = [
  { value: 'CONFIRMED', label: 'Confirmed' },
  { value: 'IN_PROGRESS', label: 'In progress' },
  { value: 'COMPLETED', label: 'Completed' },
  { value: 'CANCELLED', label: 'Cancelled' },
]

export const EVENT_TYPES = Object.entries(EVENT_TYPE_LABELS).map(([value, label]) => ({ value, label }))

/** Top border colour of each pipeline column. */
export const LEAD_STATUS_ACCENT: Record<LeadStatus, string> = {
  NEW: 'border-sky-400',
  CONTACTED: 'border-indigo-400',
  MEETING: 'border-violet-400',
  QUOTATION_SENT: 'border-amber-400',
  NEGOTIATION: 'border-orange-400',
  WON: 'border-green-500',
  LOST: 'border-stone-400',
  CANCELLED: 'border-rose-400',
}

/** Event date badge on a lead, in the same colour as its status column. */
export const LEAD_STATUS_DATE: Record<LeadStatus, string> = {
  NEW: 'bg-sky-100 text-sky-800',
  CONTACTED: 'bg-indigo-100 text-indigo-800',
  MEETING: 'bg-violet-100 text-violet-800',
  QUOTATION_SENT: 'bg-amber-100 text-amber-800',
  NEGOTIATION: 'bg-orange-100 text-orange-800',
  WON: 'bg-green-100 text-green-800',
  LOST: 'bg-stone-200 text-stone-700',
  CANCELLED: 'bg-rose-100 text-rose-800',
}
