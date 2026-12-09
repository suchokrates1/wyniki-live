/**
 * Time zones a tournament can be set to: its venue's wall clock. The schedule, the stream
 * days and "today" follow it. Same list as ZONE_CHOICES in wyniki/database/tournament_time.py
 * (test_tournament_time.py checks they agree); the server accepts any other IANA name too.
 */

export const DEFAULT_ZONE = 'Europe/Warsaw';

export const TOURNAMENT_ZONES = [
  'Europe/Warsaw', 'Europe/Vilnius', 'Europe/Riga', 'Europe/Tallinn', 'Europe/Helsinki',
  'Europe/Kyiv', 'Europe/Bucharest', 'Europe/Sofia', 'Europe/Athens', 'Europe/Istanbul',
  'Europe/Berlin', 'Europe/Prague', 'Europe/Bratislava', 'Europe/Vienna', 'Europe/Budapest',
  'Europe/Zagreb', 'Europe/Belgrade', 'Europe/Rome', 'Europe/Paris', 'Europe/Brussels',
  'Europe/Amsterdam', 'Europe/Copenhagen', 'Europe/Stockholm', 'Europe/Oslo', 'Europe/Zurich',
  'Europe/Madrid', 'Europe/Lisbon', 'Europe/London', 'Europe/Dublin', 'Atlantic/Canary',
  'America/New_York', 'America/Chicago', 'America/Los_Angeles', 'America/Sao_Paulo', 'Asia/Tokyo',
  'Asia/Shanghai', 'Asia/Kolkata', 'Asia/Dubai', 'Australia/Perth', 'Australia/Sydney',
  'Pacific/Auckland', 'Africa/Johannesburg',
];

/** The offered zones, plus the tournament's own when it is not one of them. */
export function zoneOptions(current = '') {
  const zones = TOURNAMENT_ZONES.includes(current) || !current ? TOURNAMENT_ZONES : [current, ...TOURNAMENT_ZONES];
  return zones.map((zone) => ({ value: zone, label: zone.replace(/_/g, ' ') }));
}
