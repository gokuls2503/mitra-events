import { createContext } from 'react'

import type { SiteSettings } from './api'

export const SITE_URL = (import.meta.env.VITE_SITE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

/** Share preview photo for pages that have none of their own, and until a home banner is uploaded. */
export const DEFAULT_SHARE_IMAGE = '/images/hero-stage.jpg'

/** Towns the business serves, for Google's business details. */
export function serviceAreas(site: SiteSettings | undefined) {
  return [...new Set([site?.city || 'Coimbatore', 'Sulur', 'Pollachi', 'Tirupur'])]
}

/** What the business does, for search results and Google's business details when the admin hasn't written an SEO description. */
export function siteDescription(site: SiteSettings | undefined) {
  if (site?.seo_description) return site.seo_description
  const call = site?.phone ? ` Call ${site.phone} for a quote.` : ''
  return `Wedding, reception, engagement and birthday stage decoration in ${serviceAreas(site).join(', ')} by Mitra Events.${call}`
}

/** The address lines without the town/pincode line, which Google gets in its own fields. */
function streetAddress(address: string) {
  const lines = address
    .split('\n')
    .map((l) => l.trim().replace(/,$/, ''))
    .filter(Boolean)
  const street = lines.filter((l) => !/\b\d{6}\b/.test(l))
  return (street.length ? street : lines).join(', ') || undefined
}

/** Profile links without share-tracking codes (e.g. Instagram's ?igsh=, ?obrf=). */
function cleanProfileUrl(url: string) {
  try {
    const u = new URL(url)
    return `${u.origin}${u.pathname}`
  } catch {
    return url
  }
}

/** A normal Google Maps link from the embed link the admin pastes. */
function mapLink(embedUrl: string) {
  if (!embedUrl) return undefined
  try {
    const u = new URL(embedUrl)
    u.searchParams.delete('output')
    return u.toString()
  } catch {
    return undefined
  }
}

export interface HeadData {
  title: string
  description: string
  path: string
  image?: string | null
  jsonLd?: Record<string, unknown>[]
  noindex?: boolean
}

/** During pre-rendering, <Seo> reports here so the build script can write real <head> tags. */
export const HeadCollectorContext = createContext<{ set: (d: HeadData) => void } | null>(null)

export function absolute(url: string | null | undefined) {
  if (!url) return undefined
  return url.startsWith('http') ? url : `${SITE_URL}${url}`
}

const escapeHtml = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

/** Used by the pre-render script to produce the static <head> for a page. */
export function renderHeadTags(head: HeadData, site: SiteSettings | undefined): string {
  const url = `${SITE_URL}${head.path}`
  const image = absolute(head.image || site?.hero_image || DEFAULT_SHARE_IMAGE)
  const jsonLd = [...(site ? [localBusinessJsonLd(site)] : []), ...(head.jsonLd ?? [])]
  return [
    `<title>${escapeHtml(head.title)}</title>`,
    `<meta name="description" content="${escapeHtml(head.description)}" />`,
    `<meta name="robots" content="${head.noindex ? 'noindex' : 'index,follow'}" />`,
    // A page kept out of search (the 404) has no address of its own to point at.
    head.noindex ? '' : `<link rel="canonical" href="${escapeHtml(url)}" />`,
    `<meta property="og:type" content="website" />`,
    `<meta property="og:locale" content="en_IN" />`,
    `<meta property="og:site_name" content="${escapeHtml(site?.business_name ?? 'Mitra Events')}" />`,
    `<meta property="og:title" content="${escapeHtml(head.title)}" />`,
    `<meta property="og:description" content="${escapeHtml(head.description)}" />`,
    head.noindex ? '' : `<meta property="og:url" content="${escapeHtml(url)}" />`,
    image ? `<meta property="og:image" content="${escapeHtml(image)}" />` : '',
    image ? `<meta property="og:image:alt" content="${escapeHtml(head.title)}" />` : '',
    `<meta name="twitter:card" content="summary_large_image" />`,
    `<script type="application/ld+json" id="site-jsonld">${JSON.stringify(jsonLd).replace(/</g, '\\u003c')}</script>`,
  ]
    .filter(Boolean)
    .join('\n    ')
}

export function localBusinessJsonLd(site: SiteSettings) {
  return {
    '@context': 'https://schema.org',
    '@type': 'LocalBusiness',
    '@id': `${SITE_URL}/#business`,
    name: site.business_name,
    description: siteDescription(site),
    slogan: site.tagline || undefined,
    url: `${SITE_URL}/`,
    logo: absolute('/favicon-512.png'),
    telephone: site.phone || undefined,
    email: site.email || undefined,
    image: absolute(site.hero_image || DEFAULT_SHARE_IMAGE),
    address: {
      '@type': 'PostalAddress',
      streetAddress: streetAddress(site.address),
      postalCode: site.address.match(/\b\d{6}\b/)?.[0],
      addressLocality: site.city,
      addressRegion: 'Tamil Nadu',
      addressCountry: 'IN',
    },
    areaServed: serviceAreas(site),
    hasMap: mapLink(site.map_embed_url),
    sameAs: [site.instagram_url, site.facebook_url, site.youtube_url].filter(Boolean).map(cleanProfileUrl),
  }
}

/** Builds a page title like "Packages | Mitra Events Management". */
export function pageTitle(page: string | null, site: SiteSettings | undefined) {
  const brand = site?.business_name ?? 'Mitra Events Management'
  if (!page) return `${brand} | Event Decorations in ${site?.city ?? 'Coimbatore'}`
  // Google shows about 60 characters; past that the short name keeps the brand visible.
  const full = `${page} | ${brand}`
  return full.length > 60 ? `${page} | Mitra Events` : full
}
