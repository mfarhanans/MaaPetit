import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { isDevLogCallee, scanSource } from './helpers/cjkLiterals';

const SRC_ROOT = fileURLToPath(new URL('../src', import.meta.url));

/**
 * Files that may still hold Chinese literals, with the number allowed. A new literal in any
 * other file, or one more in a listed file, fails the test: move the text into the locale files
 * (`t('namespace.key')`) instead. Lower a count when you remove literals.
 *
 * What remains is not UI copy that needs a translation key:
 * - game data matched against OCR or server text (crop, flower and gift names, account items)
 * - the Chinese community-site payloads sent by the aggregator
 * - fallback labels that the locale files already override, and code paths with an English sibling
 *   (`isZh ? 'cn' : 'en'`)
 * - language names in the language picker, which stay in their own script
 */
const ALLOWED: Record<string, number> = {
  'App.tsx': 2,
  'components/CropWorkbenchModal.tsx': 12,
  'components/NeighborWorkbenchModal.tsx': 1,
  'components/TaskItem.tsx': 1,
  'components/TaskList.tsx': 2,
  'components/aggregator/AggregatorForms.tsx': 4,
  'components/aggregator/aggregatorDraft.ts': 3,
  'components/aggregator/aggregatorIcons.ts': 58,
  'components/aggregator/aggregatorUtils.ts': 8,
  'components/handbook/CookingHandbookDetail.tsx': 3,
  'components/settings/AppearanceSection.tsx': 3,
  'components/shell/DesktopSidebar.tsx': 9,
  'services/aggregatorService.ts': 15,
  'services/explorationService.ts': 7,
  'stores/accountStateStore.ts': 5,
  'stores/appStore.ts': 1,
  'types/exploration.ts': 28,
};

/** `t('key', '中文')` keeps a Chinese default; the locale files carry the real text. */
const isTranslateCall = (callee: string | undefined) => callee === 't' || callee === 'i18n.t';

describe('hardcoded Chinese in client/src', () => {
  const counts = new Map<string, number>();
  for (const hit of scanSource(SRC_ROOT)) {
    if (isDevLogCallee(hit.callee) || isTranslateCall(hit.callee)) continue;
    counts.set(hit.file, (counts.get(hit.file) ?? 0) + 1);
  }

  it('does not grow beyond the allowlist', () => {
    const over = [...counts]
      .filter(([file, count]) => count > (ALLOWED[file] ?? 0))
      .map(([file, count]) => `${file}: ${count} (allowed ${ALLOWED[file] ?? 0})`);
    expect(over, 'Move user-visible Chinese text into the locale files').toEqual([]);
  });

  it('keeps the allowlist free of stale entries', () => {
    const stale = Object.keys(ALLOWED).filter((file) => !counts.has(file));
    expect(stale).toEqual([]);
  });
});
