import i18n from '@/i18n';

/** BCP 47 tag of the active UI language, for toLocale* calls. */
export function uiLocale(): string {
  return i18n.language || 'en-US';
}

/** Localized "year month" label for a `YYYY-MM` key. */
export function formatMonthLabel(monthKey: string): string {
  const [year, month] = monthKey.split('-').map(Number);
  return i18n.t('fishStats.monthLabel', { year, month });
}

/** Narrow weekday labels, Monday first, in the active UI language. */
export function narrowWeekdays(): string[] {
  const fmt = new Intl.DateTimeFormat(uiLocale(), { weekday: 'narrow', timeZone: 'UTC' });
  return Array.from({ length: 7 }, (_, i) => fmt.format(new Date(Date.UTC(2024, 0, 1 + i))));
}
