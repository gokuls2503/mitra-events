import { useVenueNames } from './api'

/** id of the suggestion list: give a Venue input `list={VENUE_LIST_ID}` and render <VenueSuggestions /> once. */
export const VENUE_LIST_ID = 'saved-venues'

/** Saved hall names as typing suggestions, so a lead's venue matches its hall and is counted there. */
export function VenueSuggestions() {
  const { data } = useVenueNames()
  return (
    <datalist id={VENUE_LIST_ID}>
      {data?.map((name) => (
        <option key={name} value={name} />
      ))}
    </datalist>
  )
}
