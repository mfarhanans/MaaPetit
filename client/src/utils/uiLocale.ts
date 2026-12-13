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
