import { useEffect, useMemo, useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';
import clsx from 'clsx';
import { SelectDropdown } from './ui/SelectDropdown';
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Download,
  Filter,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import i18n from '@/i18n';
import { petitServerDayKey } from '@/stores/accountStateStore';
import {
  countFishMapByRarity,
  FISH_RARITY_META,
  formatFishSelectOption,
  getFishRarity,
  raritySortRank,
  type FishRarity,
} from '@/utils/fishRarity';
import {
  buildFishingStatsExportFilename,
  resolveClearAccountTarget,
  type FishingClearTarget,
} from '@/utils/fishingAccounts';
import {
  calcWeightedUnitPrice,
  estimateFishingProfit,
  formatDough,
  formatUnitDough,
  loadFishingProfitSettings,
  lookupFishPriceInfo,
  saveFishingProfitSettings,
  type FishingProfitSettings,
} from '@/utils/fishingProfit';
import { reconcileStaleRunningDays } from '@/utils/fishingSessionStatus';
import { formatMonthLabel, narrowWeekdays, uiLocale } from '@/utils/uiLocale';
import { ConfirmDialog } from './ConfirmDialog';
import { FishingProfitCard } from './FishingProfitCard';
import { Segmented } from './ui/FeaturePage';

export type FishingMode = 'spot' | 'coastal' | 'bazaar_bridge' | 'assist';

export interface FishingModeBucket {
  sessions: number;
  completed: number;
  casts: number;
  catches: number;
  gold_catches: number;
  purple_catches?: number;
  gold_rarity_catches?: number;
  radiant_catches?: number;
  new_catches: number;
  unidentified_catches: number;
  eats: number;
  escaped: number;
  timeouts: number;
  duration_secs: number;
  last_run_at?: string | null;
}

export interface FishingHourlyBucket {
  catches: number;
  active_secs: number;
}

export interface FishingLastCatch {
  time: string;
  name: string;
  rarity?: string | null;
  radiant?: boolean;
  cast_no?: number;
}

export interface FishingSessionEntry {
  id: string;
  session_id: string;
  mode: FishingMode | string;
  started_at: string;
  updated_at?: string | null;
  ended_at?: string | null;
  duration_secs: number;
  status: 'running' | 'completed' | 'stopped' | 'interrupted' | string;
  stop_reason?: string;
  casts: number;
  catches: number;
  gold_catches: number;
  purple_catches?: number;
  gold_rarity_catches?: number;
  radiant_catches?: number;
  new_catches: number;
  unidentified_catches?: number;
  eats: number;
  escaped: number;
  timeouts: number;
  red_pauses?: number;
  record_harvest?: boolean;
  fish?: Record<string, number>;
  fish_rarity?: Record<string, string>;
  radiant_fish?: Record<string, number>;
  hourly?: Record<string, FishingHourlyBucket>;
  last_catch?: FishingLastCatch | null;
  meta?: Record<string, unknown>;
}

export interface FishingDaySummary {
  sessions?: number;
  completed_sessions?: number;
  casts?: number;
  catches?: number;
  gold_catches?: number;
  purple_catches?: number;
  gold_rarity_catches?: number;
  radiant_catches?: number;
  new_catches?: number;
  unidentified_catches?: number;
  eats?: number;
  escaped?: number;
  timeouts?: number;
  duration_secs?: number;
  by_mode?: Record<string, FishingModeBucket>;
}

export interface FishingDayDoc {
  summary?: FishingDaySummary;
  fish?: Record<string, number>;
  fish_rarity?: Record<string, string>;
  radiant_fish?: Record<string, number>;
  hourly?: Record<string, FishingHourlyBucket>;
  last_catch?: FishingLastCatch | null;
  sessions?: FishingSessionEntry[];
}

export interface FishingTotals {
  first_recorded_at?: string | null;
  active_days: number;
  total_sessions: number;
  completed_sessions: number;
  total_casts: number;
  total_catches: number;
  total_gold_catches: number;
  total_purple_catches?: number;
  total_gold_rarity_catches?: number;
  total_radiant_catches?: number;
  total_new_catches: number;
  total_unidentified_catches: number;
  total_eats: number;
  total_escaped: number;
  total_timeouts: number;
  total_duration_secs: number;
  best_catches_per_hour: number;
  fish?: Record<
    string,
    {
      count: number;
      last_caught_at?: string | null;
      rarity?: string | null;
      radiant_count?: number;
    }
  >;
  by_mode?: Record<string, FishingModeBucket>;
}

export function RadiantBadge({ count }: { count?: number }) {
  const { t } = useTranslation();
  if (count !== undefined && count <= 0) return null;
  return (
    <span
      title={count && count > 1 ? t('fishStats.radiantIndividualCount', { count }) : t('fishStats.radiantIndividual')}
      className="mp-pill mp-pill-radiant shrink-0"
    >
      {count && count > 1 ? t('fishStats.radiantBadgeCount', { count }) : t('fishStats.radiantBadge')}
    </span>
  );
}

export function FishRarityBadge({
  rarity,
  verbose = false,
}: {
  rarity: FishRarity;
  verbose?: boolean;
}) {
  if (rarity === 'normal') return null;
  const meta = FISH_RARITY_META[rarity];
  return (
    <span
      title={meta.label}
      className={clsx(
        'mp-pill shrink-0',
        rarity === 'gold' ? 'mp-pill-gold' : 'mp-pill-purple',
      )}
    >
      {verbose ? meta.label : meta.short}
    </span>
  );
}

export interface FishingStatsAccount {
  key: string;
  uid?: string | null;
  label: string;
  days_count: number;
  updated_at?: string | null;
}

export interface FishingStatsResponse {
  selected_key: string;
  accounts: FishingStatsAccount[];
  stats: {
    schema_version: number;
    scope: string;
    account_key: string;
    updated_at?: string | null;
    totals?: FishingTotals;
    days: Record<string, FishingDayDoc>;
  };
}

interface FishingModeMeta {
  label: string;
  shortLabel: string;
  desc: string;
  tone: string;
}

function fishingModeMeta(mode: FishingMode, tone: string): FishingModeMeta {
  const text = (field: string) => i18n.t(`fishStats.mode.${mode}.${field}`);
  // Getters keep the labels in step with the active UI language.
  return {
    get label() {
      return text('label');
    },
    get shortLabel() {
      return text('shortLabel');
    },
    get desc() {
      return text('desc');
    },
    tone,
  };
}

export const MODE_META: Record<FishingMode, FishingModeMeta> = {
  spot: fishingModeMeta('spot', 'bg-sky-500/15 text-sky-700 dark:text-sky-300'),
  coastal: fishingModeMeta('coastal', 'bg-accent/15 text-accent'),
  bazaar_bridge: fishingModeMeta('bazaar_bridge', 'bg-purple-500/15 text-purple-700 dark:text-purple-300'),
  assist: fishingModeMeta('assist', 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'),
};

export function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  if (safe < 60) return i18n.t('fishStats.durationSeconds', { count: safe });
  const totalMinutes = Math.max(1, Math.round(safe / 60));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours === 0) return i18n.t('fishStats.durationMinutes', { count: minutes });
  if (minutes === 0) return i18n.t('fishStats.durationHours', { count: hours });
  return i18n.t('fishStats.durationHoursMinutes', { hours, minutes });
}

export function formatTimeOnly(iso?: string | null): string {
  if (!iso) return '--:--:--';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso.slice(11, 19) || iso;
  return date.toLocaleTimeString(uiLocale(), { hour12: false });
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return i18n.t('fishStats.noRecord');
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(uiLocale(), { hour12: false });
}

export function calcCatchesPerHour(catches: number, durationSecs: number): number {
  if (catches <= 0 || durationSecs < 30) return 0;
  return Number((catches / (durationSecs / 3600)).toFixed(1));
}

type ChartMetric = 'catches' | 'rare' | 'duration' | 'rate';
type ModeFilter = 'all' | FishingMode;

function monthDaysList(monthKey: string): string[] {
  const [y, m] = monthKey.split('-').map(Number);
  if (!y || !m) return [];
  const total = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return Array.from({ length: total }, (_, idx) => `${monthKey}-${String(idx + 1).padStart(2, '0')}`);
}

function shiftMonth(monthKey: string, delta: number): string {
  const [y, m] = monthKey.split('-').map(Number);
  const d = new Date(Date.UTC(y, (m || 1) - 1 + delta, 1));
  return d.toISOString().slice(0, 7);
}

function formatCompactCount(val: number): string {
  if (val >= 10000) return `${(val / 10000).toFixed(1)}w`;
  return val.toLocaleString('zh-CN');
}

function dayRarityCounts(
  day: FishingDayDoc | undefined,
  knownRarity: Record<string, string>,
): { gold: number; purple: number } {
  if (!day) return { gold: 0, purple: 0 };
  const mergedHint = day.fish_rarity ? { ...knownRarity, ...day.fish_rarity } : knownRarity;
  const fromNames = countFishMapByRarity(day.fish, mergedHint);
  return {
    gold: Math.max(fromNames.gold, day.summary?.gold_rarity_catches ?? 0),
    purple: Math.max(fromNames.purple, day.summary?.purple_catches ?? 0),
  };
}

function dayMetricValue(
  day: FishingDayDoc | undefined,
  metric: ChartMetric,
  fishFilter: string,
  knownRarity: Record<string, string>,
): number {
  if (!day) return 0;
  if (fishFilter !== 'all' && metric === 'catches') {
    return day.fish?.[fishFilter] ?? 0;
  }
  const s = day.summary;
  if (!s) return 0;
  if (metric === 'catches') return s.catches ?? 0;
  if (metric === 'rare') {
    const rc = dayRarityCounts(day, knownRarity);
    return rc.gold + rc.purple;
  }
  if (metric === 'duration') return Math.round((s.duration_secs ?? 0) / 60);
  return calcCatchesPerHour(s.catches ?? 0, s.duration_secs ?? 0);
}

export function FishingReportPanel({
  data,
  expectedAccountKey,
  loading,
  error,
  onRefresh,
  onClear,
  clearing,
  monthKey: controlledMonthKey,
  onMonthKeyChange,
  selectedDay: controlledSelectedDay,
  onSelectedDayChange,
  hideToolbar = false,
  onNavigateFlows,
  onNavigateAssist,
  canOpenAssist = false,
  profitSettings: externalProfitSettings,
  onChangeProfitSettings: externalOnChangeProfitSettings,
}: {
  data: FishingStatsResponse | null;
  expectedAccountKey?: string;
  loading: boolean;
  error: string;
  onRefresh: () => void;
  onClear: (target: FishingClearTarget) => Promise<void>;
  clearing: boolean;
  monthKey?: string;
  onMonthKeyChange?: (next: string) => void;
  selectedDay?: string;
  onSelectedDayChange?: (next: string) => void;
  hideToolbar?: boolean;
  onNavigateFlows?: () => void;
  onNavigateAssist?: () => void;
  canOpenAssist?: boolean;
  profitSettings?: FishingProfitSettings;
  onChangeProfitSettings?: (next: FishingProfitSettings) => void;
}) {
  const { t } = useTranslation();
  const todayKey = petitServerDayKey();
  const daysMap = useMemo(
    () => reconcileStaleRunningDays(data?.stats?.days),
    [data?.stats?.days],
  );
  const availableDayKeys = useMemo(() => Object.keys(daysMap).sort(), [daysMap]);

  const [internalMonthKey, setInternalMonthKey] = useState<string>(() => todayKey.slice(0, 7));
  const [internalSelectedDay, setInternalSelectedDay] = useState<string>(todayKey);
  const monthKey = controlledMonthKey ?? internalMonthKey;
  const setMonthKey = (next: string | ((prev: string) => string)) => {
    const resolved = typeof next === 'function' ? next(monthKey) : next;
    if (onMonthKeyChange) onMonthKeyChange(resolved);
    else setInternalMonthKey(resolved);
  };
  const selectedDay = controlledSelectedDay ?? internalSelectedDay;
  const setSelectedDay = (next: string) => {
    if (onSelectedDayChange) onSelectedDayChange(next);
    else setInternalSelectedDay(next);
  };
  const [leftView, setLeftView] = useState<'calendar' | 'trend'>('calendar');
  const [metric, setMetric] = useState<ChartMetric>('catches');
  const [fishFilter, setFishFilter] = useState<string>('all');
  const [modeFilter, setModeFilter] = useState<ModeFilter>('all');
  const [profitScope, setProfitScope] = useState<'day' | 'month'>('day');
  const [hoverDay, setHoverDay] = useState<string | null>(null);
  const [pendingClearTarget, setPendingClearTarget] = useState<FishingClearTarget | null>(null);
  const [localProfitSettings, setLocalProfitSettings] = useState<FishingProfitSettings>(() =>
    loadFishingProfitSettings(),
  );
  const profitSettings = externalProfitSettings ?? localProfitSettings;
  const handleChangeProfitSettings = (next: FishingProfitSettings) => {
    if (externalOnChangeProfitSettings) {
      externalOnChangeProfitSettings(next);
    } else {
      setLocalProfitSettings(next);
      saveFishingProfitSettings(next);
    }
  };

  const monthDays = useMemo(() => monthDaysList(monthKey), [monthKey]);
  const leadingEmptyCells = useMemo(() => {
    if (!monthDays.length) return 0;
    const [y, m] = monthKey.split('-').map(Number);
    const weekday = new Date(Date.UTC(y, m - 1, 1)).getUTCDay();
    return (weekday + 6) % 7;
  }, [monthDays.length, monthKey]);

  const knownFishRarity = useMemo(() => {
    const map: Record<string, string> = {};
    for (const [name, info] of Object.entries(data?.stats?.totals?.fish ?? {})) {
      if (info?.rarity === 'gold' || info?.rarity === 'purple') {
        map[name] = info.rarity;
      }
    }
    for (const dayDoc of Object.values(daysMap)) {
      for (const [name, r] of Object.entries(dayDoc.fish_rarity ?? {})) {
        if (r === 'gold' || (r === 'purple' && map[name] !== 'gold')) {
          map[name] = r;
        }
      }
    }
    return map;
  }, [data?.stats?.totals?.fish, daysMap]);

  const availableSpecies = useMemo(() => {
    const totals = new Map<string, number>();
    for (const dayDoc of Object.values(daysMap)) {
      for (const [name, qty] of Object.entries(dayDoc.fish ?? {})) {
        if (qty > 0) totals.set(name, (totals.get(name) ?? 0) + qty);
      }
    }
    return [...totals.entries()].sort((a, b) => {
      const ra = raritySortRank(getFishRarity(a[0], knownFishRarity[a[0]]));
      const rb = raritySortRank(getFishRarity(b[0], knownFishRarity[b[0]]));
      if (ra !== rb) return ra - rb;
      return b[1] - a[1] || a[0].localeCompare(b[0], 'zh-CN');
    });
  }, [daysMap, knownFishRarity]);

  useEffect(() => {
    if (!loading && fishFilter !== 'all' && !availableSpecies.some(([name]) => name === fishFilter)) {
      setFishFilter('all');
    }
  }, [availableSpecies, fishFilter, loading]);

  const monthTotals = useMemo(() => {
    let casts = 0;
    let catches = 0;
    let gold = 0;
    let goldQuality = 0;
    let purpleQuality = 0;
    let radiant = 0;
    let newCatches = 0;
    let eats = 0;
    let escaped = 0;
    let timeouts = 0;
    let durationSecs = 0;
    let activeDays = 0;
    let filteredFishTotal = 0;
    const monthFish = new Map<string, number>();

    for (const day of monthDays) {
      const doc = daysMap[day];
      if (!doc) continue;
      const s = doc.summary ?? {};
      const rc = dayRarityCounts(doc, knownFishRarity);
      if ((s.sessions ?? doc.sessions?.length ?? 0) > 0) activeDays += 1;
      casts += s.casts ?? 0;
      catches += s.catches ?? 0;
      gold += s.gold_catches ?? 0;
      goldQuality += rc.gold;
      purpleQuality += rc.purple;
      radiant += s.radiant_catches ?? 0;
      newCatches += s.new_catches ?? 0;
      eats += s.eats ?? 0;
      escaped += s.escaped ?? 0;
      timeouts += s.timeouts ?? 0;
      durationSecs += s.duration_secs ?? 0;
      if (fishFilter !== 'all') {
        filteredFishTotal += doc.fish?.[fishFilter] ?? 0;
      }
      for (const [fname, qty] of Object.entries(doc.fish ?? {})) {
        if (qty > 0) monthFish.set(fname, (monthFish.get(fname) ?? 0) + qty);
      }
    }
    const topSpecies = [...monthFish.entries()].sort(
      (a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh-CN'),
    )[0];

    return {
      casts,
      catches,
      gold,
      goldQuality,
      purpleQuality,
      radiant,
      newCatches,
      eats,
      escaped,
      timeouts,
      durationSecs,
      activeDays,
      filteredFishTotal,
      topSpecies,
      catchRate: casts > 0 ? Math.round((catches / casts) * 100) : 0,
      goldRate: catches > 0 ? Math.round((gold / catches) * 100) : 0,
      cph: calcCatchesPerHour(catches, durationSecs),
    };
  }, [daysMap, fishFilter, knownFishRarity, monthDays]);

  const selectedDoc = daysMap[selectedDay];

  const chartPeak = useMemo(() => {
    let maxVal = 1;
    for (const day of monthDays) {
      const v = dayMetricValue(daysMap[day], metric, fishFilter, knownFishRarity);
      if (v > maxVal) maxVal = v;
    }
    return maxVal;
  }, [daysMap, fishFilter, knownFishRarity, metric, monthDays]);

  const calendarPeak = useMemo(() => {
    let maxVal = 1;
    for (const day of monthDays) {
      const doc = daysMap[day];
      const v =
        fishFilter !== 'all' ? (doc?.fish?.[fishFilter] ?? 0) : (doc?.summary?.catches ?? 0);
      if (v > maxVal) maxVal = v;
    }
    return maxVal;
  }, [daysMap, fishFilter, monthDays]);

  const selectedDayRarityMap = useMemo(
    () => (selectedDoc?.fish_rarity ? { ...knownFishRarity, ...selectedDoc.fish_rarity } : knownFishRarity),
    [knownFishRarity, selectedDoc?.fish_rarity],
  );

  const selectedDayRarityCounts = useMemo(
    () => dayRarityCounts(selectedDoc, knownFishRarity),
    [knownFishRarity, selectedDoc],
  );

  const selectedDayFish = useMemo(() => {
    const entries = Object.entries(selectedDoc?.fish ?? {}).filter(([, qty]) => qty > 0);
    return entries.sort((a, b) => {
      const ra = raritySortRank(getFishRarity(a[0], selectedDayRarityMap[a[0]]));
      const rb = raritySortRank(getFishRarity(b[0], selectedDayRarityMap[b[0]]));
      if (ra !== rb) return ra - rb;
      return b[1] - a[1] || a[0].localeCompare(b[0], 'zh-CN');
    });
  }, [selectedDoc?.fish, selectedDayRarityMap]);

  const filteredSessions = useMemo(() => {
    const raw = [...(selectedDoc?.sessions ?? [])].reverse();
    return raw.filter((session) => {
      if (modeFilter !== 'all' && session.mode !== modeFilter) return false;
      if (fishFilter !== 'all' && !(session.fish && (session.fish[fishFilter] ?? 0) > 0)) {
        return false;
      }
      return true;
    });
  }, [fishFilter, modeFilter, selectedDoc?.sessions]);

  const monthProfitEstimate = useMemo(() => {
    const fishMap: Record<string, number> = {};
    const radiantMap: Record<string, number> = {};
    let unidentified = 0;
    let durationSecs = 0;

    for (const day of monthDays) {
      const doc = daysMap[day];
      if (!doc) continue;
      durationSecs += doc.summary?.duration_secs ?? 0;
      if (fishFilter === 'all') {
        unidentified += doc.summary?.unidentified_catches ?? 0;
        for (const [name, qty] of Object.entries(doc.fish ?? {})) {
          if (qty > 0) fishMap[name] = (fishMap[name] ?? 0) + qty;
        }
        for (const [name, qty] of Object.entries(doc.radiant_fish ?? {})) {
          if (qty > 0) radiantMap[name] = (radiantMap[name] ?? 0) + qty;
        }
      } else {
        const qty = doc.fish?.[fishFilter] ?? 0;
        if (qty > 0) fishMap[fishFilter] = (fishMap[fishFilter] ?? 0) + qty;
        const rQty = doc.radiant_fish?.[fishFilter] ?? 0;
        if (rQty > 0) radiantMap[fishFilter] = (radiantMap[fishFilter] ?? 0) + rQty;
      }
    }

    return estimateFishingProfit(
      {
        fish: fishMap,
        fishRarity: knownFishRarity,
        radiantFish: radiantMap,
        unidentifiedCatches: unidentified,
        durationSecs: fishFilter === 'all' ? durationSecs : 0,
      },
      profitSettings,
    );
  }, [daysMap, fishFilter, knownFishRarity, monthDays, profitSettings]);

  const selectedDayProfitEstimate = useMemo(() => {
    if (modeFilter === 'all' && fishFilter === 'all') {
      return estimateFishingProfit(
        {
          fish: selectedDoc?.fish,
          fishRarity: selectedDayRarityMap,
          radiantFish: selectedDoc?.radiant_fish,
          unidentifiedCatches: selectedDoc?.summary?.unidentified_catches,
          durationSecs: selectedDoc?.summary?.duration_secs,
        },
        profitSettings,
      );
    }

    const fishMap: Record<string, number> = {};
    const radiantMap: Record<string, number> = {};
    let unidentified = 0;
    let durationSecs = 0;

    for (const session of filteredSessions) {
      durationSecs += session.duration_secs ?? 0;
      if (fishFilter === 'all') {
        unidentified += session.unidentified_catches ?? 0;
        for (const [name, qty] of Object.entries(session.fish ?? {})) {
          if (qty > 0) fishMap[name] = (fishMap[name] ?? 0) + qty;
        }
        for (const [name, qty] of Object.entries(session.radiant_fish ?? {})) {
          if (qty > 0) radiantMap[name] = (radiantMap[name] ?? 0) + qty;
        }
      } else {
        const qty = session.fish?.[fishFilter] ?? 0;
        if (qty > 0) fishMap[fishFilter] = (fishMap[fishFilter] ?? 0) + qty;
        const rQty = session.radiant_fish?.[fishFilter] ?? 0;
        if (rQty > 0) radiantMap[fishFilter] = (radiantMap[fishFilter] ?? 0) + rQty;
      }
    }

    return estimateFishingProfit(
      {
        fish: fishMap,
        fishRarity: selectedDayRarityMap,
        radiantFish: radiantMap,
        unidentifiedCatches: unidentified,
        durationSecs: fishFilter === 'all' ? durationSecs : 0,
      },
      profitSettings,
    );
  }, [
    filteredSessions,
    fishFilter,
    modeFilter,
    profitSettings,
    selectedDayRarityMap,
    selectedDoc,
  ]);

  const activeProfitEstimate =
    profitScope === 'day' ? selectedDayProfitEstimate : monthProfitEstimate;
  const activeProfitFilterHint = useMemo(() => {
    const parts: string[] = [];
    if (profitScope === 'day' && modeFilter !== 'all') {
      parts.push(t('fishStats.filterMode', { label: MODE_META[modeFilter].label }));
    }
    if (fishFilter !== 'all') {
      parts.push(t('fishStats.filterSpecies', { name: fishFilter }));
    }
    return parts.length > 0 ? t('fishStats.filterSummary', { parts: parts.join(' · ') }) : undefined;
  }, [fishFilter, modeFilter, profitScope, t]);

  const activeHoverDay = hoverDay ?? selectedDay;
  const activeHoverVal = dayMetricValue(daysMap[activeHoverDay], metric, fishFilter, knownFishRarity);
  const activeHoverRarity = dayRarityCounts(daysMap[activeHoverDay], knownFishRarity);

  const clearTarget = useMemo(
    () => resolveClearAccountTarget(data, expectedAccountKey),
    [data, expectedAccountKey],
  );

  const handleExportJson = () => {
    if (!data?.stats || !clearTarget) return;
    const blob = new Blob([JSON.stringify(data.stats, null, 2)], {
      type: 'application/json;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = buildFishingStatsExportFilename(clearTarget.key, todayKey);
    a.click();
    URL.revokeObjectURL(url);
  };

  const latestRecordedDay = availableDayKeys[availableDayKeys.length - 1];
  const hasAnyStats = availableDayKeys.length > 0;
  const trendSummary = useMemo(() => {
    const vals = monthDays
      .map((day) => ({ day, val: dayMetricValue(daysMap[day], metric, fishFilter, knownFishRarity) }))
      .filter((item) => item.val > 0);
    if (!vals.length) return null;
    const sum = vals.reduce((acc, item) => acc + item.val, 0);
    const peak = vals.reduce((best, item) => (item.val > best.val ? item : best), vals[0]);
    return { avg: Math.round((sum / vals.length) * 10) / 10, peak };
  }, [monthDays, daysMap, metric, fishFilter, knownFishRarity]);

  return (
    <div className="flex flex-col gap-4 shrink-0 lg:min-h-0 lg:flex-1">
      {/* 独立嵌入模式下的控制条（桌面端统计页已上提至统一 56px 顶栏，不重复渲染） */}
      {!hideToolbar && (
        <div className="flex flex-wrap items-center gap-2 rounded-[8px] border border-border bg-bg-elevated px-4 py-3">
          <div className="flex items-center gap-2">
            <CalendarDays className="h-4 w-4 text-accent" />
            <span className="text-sm font-semibold text-text-primary">{t('fishStats.title')}</span>
            <span className="hidden text-xs text-text-muted sm:inline">
              {t('fishStats.subtitle')}
            </span>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center rounded-[8px] border border-border bg-bg-canvas">
              <button
                type="button"
                onClick={() => setMonthKey((prev) => shiftMonth(prev, -1))}
                aria-label={t('fishStats.prevMonth')}
                className="rounded-l-[8px] p-1.5 text-text-secondary hover:bg-bg-hover"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              <span className="min-w-24 px-2 text-center text-xs font-medium tabular-nums text-text-primary">
                {formatMonthLabel(monthKey)}
              </span>
              <button
                type="button"
                onClick={() => setMonthKey((prev) => shiftMonth(prev, 1))}
                aria-label={t('fishStats.nextMonth')}
                className="rounded-r-[8px] p-1.5 text-text-secondary hover:bg-bg-hover"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
            <button
              type="button"
              onClick={() => {
                setMonthKey(todayKey.slice(0, 7));
                setSelectedDay(todayKey);
              }}
              className="mp-btn mp-btn-sm"
            >
              {t('fishStats.today')}
            </button>
            {latestRecordedDay && latestRecordedDay !== selectedDay && (
              <button
                type="button"
                onClick={() => {
                  setMonthKey(latestRecordedDay.slice(0, 7));
                  setSelectedDay(latestRecordedDay);
                }}
                className="mp-btn mp-btn-sm"
              >
                {t('fishStats.recentRecords')}
              </button>
            )}
            <button
              type="button"
              onClick={handleExportJson}
              disabled={loading || !availableDayKeys.length || !clearTarget}
              title={t('fishStats.exportKindJson', { label: t('fishStats.kind.fish.clearLabel') })}
              className="mp-btn mp-btn-sm"
            >
              <Download className="h-3.5 w-3.5" />
              <span>{t('fishStats.export')}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                if (clearTarget) setPendingClearTarget(clearTarget);
              }}
              disabled={clearing || loading || !availableDayKeys.length || !clearTarget}
              title={t('fishStats.clearKindTitle', { label: t('fishStats.kind.fish.clearLabel') })}
              className="mp-btn mp-btn-sm mp-btn-ghost text-error"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>{t('fishStats.clear')}</span>
            </button>
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="mp-btn mp-btn-sm"
            >
              <RefreshCw className={clsx('h-3.5 w-3.5', loading && 'animate-spin')} />
              <span>{t('fishStats.refresh')}</span>
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-[8px] border border-warning/30 bg-warning/10 px-4 py-3 text-xs text-warning">
          {t('fishStats.loadFailed', { error })}
        </div>
      )}

      {/* 本月核心指标卡片（4 张白卡，#107 焕彩为 0 常驻） */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 shrink-0">
        <div className="mp-card p-4 flex flex-col gap-2">
          <span className="text-xs font-medium text-text-muted">{t('fishStats.monthCatches')}</span>
          <div className="text-2xl font-bold leading-7 tabular-nums text-text-primary flex items-baseline gap-1">
            <span>{monthTotals.catches.toLocaleString('zh-CN')}</span>
            <span className="text-[13px] font-medium text-text-secondary">{t('fishStats.unitFish')}</span>
          </div>
          <div className="flex flex-wrap items-center gap-x-1.5 text-xs text-text-muted tabular-nums">
            <span className="font-semibold text-[#b45309] dark:text-amber-300">
              {t('fishStats.qualityGold', { value: monthTotals.goldQuality.toLocaleString('zh-CN') })}
            </span>
            <span>·</span>
            <span className="font-semibold text-[#7c3aed] dark:text-purple-300">
              {t('fishStats.qualityPurple', { value: monthTotals.purpleQuality.toLocaleString('zh-CN') })}
            </span>
            <span>·</span>
            <span className="font-semibold text-[#c026d3] dark:text-fuchsia-300">
              {t('fishStats.qualityRadiant', { value: monthTotals.radiant.toLocaleString('zh-CN') })}
            </span>
            {monthTotals.gold > 0 && (
              <>
                <span>·</span>
                <span>{t('fishStats.goldEdge', { count: monthTotals.gold })}</span>
              </>
            )}
            {monthTotals.newCatches > 0 && (
              <>
                <span>·</span>
                <span>{t('fishStats.newEntries', { count: monthTotals.newCatches })}</span>
              </>
            )}
          </div>
        </div>

        <div className="mp-card p-3 sm:p-4 flex flex-col gap-2">
          <span className="text-xs font-medium text-text-muted">{t('fishStats.monthDurationEfficiency')}</span>
          <div className="text-lg sm:text-2xl font-bold leading-6 sm:leading-7 tabular-nums text-text-primary">
            {formatDuration(monthTotals.durationSecs)}
          </div>
          <div className="text-xs text-text-muted tabular-nums">
            {monthTotals.cph > 0
              ? t('fishStats.monthAvgActive', { cph: monthTotals.cph, days: monthTotals.activeDays })
              : t('fishStats.monthActiveEats', { days: monthTotals.activeDays, eats: monthTotals.eats })}
          </div>
        </div>

        <div className="mp-card p-4 flex flex-col gap-2">
          <span className="text-xs font-medium text-text-muted">{t('fishStats.monthCasts')}</span>
          <div className="text-2xl font-bold leading-7 tabular-nums text-text-primary flex items-baseline gap-1">
            <span>{monthTotals.casts > 0 ? `${monthTotals.catchRate}%` : '0%'}</span>
            <span className="text-[13px] font-medium text-text-secondary">
              {t('fishStats.castsCount', { value: monthTotals.casts.toLocaleString('zh-CN') })}
            </span>
          </div>
          <div className="text-xs text-text-muted tabular-nums">
            {monthTotals.casts > 0
              ? t('fishStats.escapedTimeouts', { escaped: monthTotals.escaped, timeouts: monthTotals.timeouts })
              : t('fishStats.noCastsMonth')}
          </div>
        </div>

        <div className="mp-card p-4 flex flex-col gap-2">
          <span className="text-xs font-medium text-text-muted">
            {fishFilter === 'all' ? t('fishStats.monthTopSpecies') : t('fishStats.monthSpeciesFiltered', { name: fishFilter })}
          </span>
          <div className="text-xl font-bold leading-7 tabular-nums text-text-primary truncate">
            {fishFilter === 'all' ? (
              monthTotals.topSpecies ? (
                <span className="inline-flex items-center gap-1.5 min-w-0">
                  <span className="truncate">{monthTotals.topSpecies[0]}</span>
                  <span className="text-[13px] font-medium text-text-secondary shrink-0">
                    {t('fishStats.fishCount', { count: monthTotals.topSpecies[1] })}
                  </span>
                </span>
              ) : (
                <span className="text-base font-medium text-text-muted">{t('fishStats.noneIdentified')}</span>
              )
            ) : (
              <span className="inline-flex items-center gap-1.5">
                <span>{monthTotals.filteredFishTotal.toLocaleString('zh-CN')}</span>
                <span className="text-[13px] font-medium text-text-secondary">{t('fishStats.unitFish')}</span>
              </span>
            )}
          </div>
          <div className="text-xs text-text-muted tabular-nums">
            {fishFilter === 'all'
              ? t('fishStats.speciesIdentifiedTotal', { count: availableSpecies.length })
              : t('fishStats.filterTip')}
          </div>
        </div>
      </div>

      {/* 空态：无任何本地记录时显示第八章虚线白框 + 快捷跳转 */}
      {!loading && !hasAnyStats ? (
        <section className="flex-1 min-h-56 rounded-[8px] border border-dashed border-border-strong bg-bg-elevated flex flex-col items-center justify-center text-center gap-3 p-8">
          <h2 className="text-base font-bold text-text-primary">{t('fishStats.kind.fish.emptyTitle')}</h2>
          <p className="text-[13px] leading-5 text-text-muted max-w-[440px]">
            {t('fishStats.kind.fish.emptyHint')}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            {onNavigateFlows && (
              <button type="button" onClick={onNavigateFlows} className="mp-btn mp-btn-sm mp-btn-primary">
                {t('fishStats.goToInstances')}
              </button>
            )}
            {canOpenAssist && onNavigateAssist && (
              <button type="button" onClick={onNavigateAssist} className="mp-btn mp-btn-sm">
                {t('fishStats.openResidentAssist')}
              </button>
            )}
          </div>
        </section>
      ) : (
        <>
          {/* 收益估算卡片（当日 / 本月切换） */}
          <FishingProfitCard
            title={
              profitScope === 'day'
                ? t('fishStats.profitTitle', { scope: selectedDay })
                : t('fishStats.profitTitle', { scope: formatMonthLabel(monthKey) })
            }
            subtitle={activeProfitFilterHint}
            headerAside={
              <Segmented
                label={t('fishStats.profitPeriod')}
                value={profitScope}
                onChange={setProfitScope}
                options={
                  [
                    ['day', t('fishStats.periodDay')],
                    ['month', t('fishStats.periodMonth')],
                  ] as const
                }
              />
            }
            estimate={activeProfitEstimate}
            settings={profitSettings}
            onChangeSettings={handleChangeProfitSettings}
            emptyHint={
              profitScope === 'day'
                ? t('fishStats.profitDayEmpty', { day: selectedDay })
                : t('fishStats.profitMonthEmpty', { month: formatMonthLabel(monthKey) })
            }
          />

          {/* 第八章 stats-02 / stats-02b：440px 左卡（月历|趋势切换）+ 1fr 右卡（当日渔获明细）主从一屏联动 */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[440px_minmax(0,1fr)] shrink-0 lg:flex-1 lg:min-h-[420px]">
          {/* 左卡：月历 / 趋势视图 */}
          <section className="mp-card flex flex-col lg:min-h-0">
            <div className="mp-card-head">
              <div className="flex items-center gap-2 min-w-0">
                <h2 className="mp-card-title truncate">{t('fishStats.dailyCatches', { month: formatMonthLabel(monthKey) })}</h2>
                <span className="hidden sm:inline text-xs text-text-muted shrink-0">
                  {leftView === 'calendar' ? t('fishStats.hintClickDay') : t('fishStats.hintClickBar')}
                </span>
              </div>
              <div className="mp-segmented shrink-0">
                <button
                  type="button"
                  onClick={() => setLeftView('calendar')}
                  className={clsx('mp-seg-item', leftView === 'calendar' && 'active')}
                >
                  {t('fishStats.viewCalendar')}
                </button>
                <button
                  type="button"
                  onClick={() => setLeftView('trend')}
                  className={clsx('mp-seg-item', leftView === 'trend' && 'active')}
                >
                  {t('fishStats.viewTrend')}
                </button>
              </div>
            </div>

            {leftView === 'calendar' ? (
              <div className="p-4 flex flex-col gap-2 flex-1">
                <div className="grid grid-cols-7 gap-1 text-center text-xs font-medium text-text-muted">
                  {narrowWeekdays().map((wd, idx) => (
                    <div key={idx} className="py-1">
                      {wd}
                    </div>
                  ))}
                </div>
                <div className="grid grid-cols-7 gap-1.5">
                  {Array.from({ length: leadingEmptyCells }).map((_, idx) => (
                    <div key={`pad-${idx}`} className="h-[52px] rounded-[4px] bg-bg-canvas/50" />
                  ))}
                  {monthDays.map((day) => {
                    const dayNum = Number(day.slice(8, 10));
                    const doc = daysMap[day];
                    const s = doc?.summary;
                    const filteredQty = fishFilter !== 'all' ? (doc?.fish?.[fishFilter] ?? 0) : 0;
                    const intensityRaw = fishFilter !== 'all' ? filteredQty : (s?.catches ?? 0);
                    const hasActivity =
                      fishFilter !== 'all'
                        ? filteredQty > 0
                        : (s?.sessions ?? doc?.sessions?.length ?? 0) > 0;
                    const ratio = intensityRaw > 0 ? Math.min(1, intensityRaw / calendarPeak) : 0;
                    const isSelected = day === selectedDay;
                    const isToday = day === todayKey;
                    const rc = dayRarityCounts(doc, knownFishRarity);
                    const hasGoldFish = rc.gold > 0;
                    const hasPurpleFish = rc.purple > 0;
                    const hasRadiantFish = (s?.radiant_catches ?? 0) > 0;
                    const hasGoldShadow = (s?.gold_catches ?? 0) > 0;
                    return (
                      <button
                        key={day}
                        type="button"
                        onClick={() => setSelectedDay(day)}
                        className={clsx(
                          'relative flex h-[52px] flex-col justify-between rounded-[4px] border p-1 sm:p-1.5 text-left transition-all overflow-hidden',
                          isSelected
                            ? 'border-accent bg-[var(--mp-accent-soft)] ring-1 ring-accent'
                            : hasActivity
                              ? 'border-border bg-bg-canvas hover:border-accent/50'
                              : 'border-border/50 bg-bg-canvas/40 text-text-muted hover:bg-bg-hover/40',
                        )}
                        style={
                          !isSelected && ratio > 0
                            ? {
                                backgroundColor: `color-mix(in srgb, var(--color-accent) ${Math.round(8 + ratio * 18)}%, transparent)`,
                              }
                            : undefined
                        }
                      >
                        <div className="flex items-center justify-between gap-0.5 min-w-0">
                          <span
                            className={clsx(
                              'text-xs font-semibold tabular-nums leading-none shrink-0',
                              isToday ? 'text-accent' : 'text-text-primary',
                            )}
                          >
                            {dayNum}
                          </span>
                          {(hasGoldFish || hasPurpleFish || hasRadiantFish || hasGoldShadow) && (
                            <span className="inline-flex items-center gap-0.5 shrink-0">
                              {hasRadiantFish && (
                                <span
                                  className="h-1 w-1 sm:h-1.5 sm:w-1.5 rounded-full bg-fuchsia-500"
                                  title={t('fishStats.dayRadiantTitle', { count: s!.radiant_catches })}
                                />
                              )}
                              {(hasGoldFish || hasGoldShadow) && (
                                <span
                                  className="h-1 w-1 sm:h-1.5 sm:w-1.5 rounded-full bg-amber-500"
                                  title={
                                    hasGoldFish
                                      ? hasGoldShadow
                                        ? t('fishStats.dayGoldWithEdgeTitle', { gold: rc.gold, edge: s!.gold_catches })
                                        : t('fishStats.dayGoldTitle', { gold: rc.gold })
                                      : t('fishStats.dayGoldEdgeTitle', { edge: s!.gold_catches })
                                  }
                                />
                              )}
                              {hasPurpleFish && (
                                <span
                                  className="h-1 w-1 sm:h-1.5 sm:w-1.5 rounded-full bg-purple-500"
                                  title={t('fishStats.dayPurpleTitle', { count: rc.purple })}
                                />
                              )}
                            </span>
                          )}
                        </div>
                        <div className="truncate text-xs font-medium tabular-nums text-text-secondary leading-none">
                          {fishFilter !== 'all'
                            ? filteredQty > 0
                              ? `×${formatCompactCount(filteredQty)}`
                              : ''
                            : (s?.catches ?? 0) > 0
                              ? formatCompactCount(s!.catches!)
                              : hasActivity
                                ? '·'
                                : ''}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div className="p-4 flex flex-col gap-3 flex-1 justify-between">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <Segmented
                    label={t('fishStats.chartMetric')}
                    value={metric}
                    onChange={setMetric}
                    options={
                      [
                        ['catches', t('fishStats.metricCatches')],
                        ['rare', t('fishStats.metricRare')],
                        ['duration', t('fishStats.metricDuration')],
                        ['rate', t('fishStats.metricRate')],
                      ] as const
                    }
                  />
                  <span className="text-xs tabular-nums text-text-secondary">
                    {activeHoverDay.slice(5)} ·{' '}
                    <strong className="text-text-primary font-semibold">
                      {metric === 'catches' && t('fishStats.hoverFish', { value: activeHoverVal.toLocaleString('zh-CN') })}
                      {metric === 'rare' &&
                        (activeHoverVal > 0
                          ? t('fishStats.hoverRare', {
                              value: activeHoverVal.toLocaleString('zh-CN'),
                              gold: activeHoverRarity.gold,
                              purple: activeHoverRarity.purple,
                            })
                          : t('fishStats.hoverFish', { value: activeHoverVal.toLocaleString('zh-CN') }))}
                      {metric === 'duration' && t('fishStats.hoverMinutes', { value: activeHoverVal.toLocaleString('zh-CN') })}
                      {metric === 'rate' && t('fishStats.perHour', { count: activeHoverVal })}
                    </strong>
                  </span>
                </div>

                <div className="flex flex-col flex-1 justify-end gap-2">
                  <div
                    className="flex h-52 items-end gap-1 border-b border-border pt-4"
                    onMouseLeave={() => setHoverDay(null)}
                  >
                    {monthDays.map((day) => {
                      const val = dayMetricValue(daysMap[day], metric, fishFilter, knownFishRarity);
                      const heightPct = val > 0 ? Math.max(4, Math.round((val / chartPeak) * 100)) : 0;
                      const isSelected = day === selectedDay;
                      const isHovered = day === hoverDay;
                      return (
                        <button
                          key={day}
                          type="button"
                          onMouseEnter={() => setHoverDay(day)}
                          onClick={() => setSelectedDay(day)}
                          title={`${day}：${val.toLocaleString('zh-CN')}`}
                          className="group flex h-full min-w-0 flex-1 flex-col justify-end"
                        >
                          <div
                            className={clsx(
                              'w-full rounded-t-[4px] transition-all',
                              metric === 'rare'
                                ? isSelected
                                  ? 'bg-purple-500'
                                  : isHovered
                                    ? 'bg-purple-500/80'
                                    : val > 0
                                      ? 'bg-purple-500/50 group-hover:bg-purple-500/75'
                                      : 'bg-border/35'
                                : isSelected
                                  ? 'bg-accent'
                                  : isHovered
                                    ? 'bg-accent/80'
                                    : val > 0
                                      ? 'bg-accent/45 group-hover:bg-accent/70'
                                      : 'bg-border/35',
                            )}
                            style={{ height: val > 0 ? `${heightPct}%` : '2px' }}
                          />
                        </button>
                      );
                    })}
                  </div>
                  <div className="flex gap-1 text-xs tabular-nums text-text-muted">
                    {monthDays.map((day, idx) => {
                      const dayNum = idx + 1;
                      const show = dayNum === 1 || dayNum % 5 === 0 || dayNum === monthDays.length;
                      return (
                        <span key={day} className="min-w-0 flex-1 text-center">
                          {show ? dayNum : ''}
                        </span>
                      );
                    })}
                  </div>
                </div>

                {trendSummary && (
                  <div className="pt-3 border-t border-border flex items-center justify-between text-xs text-text-secondary tabular-nums">
                    <span>
                      <Trans
                        i18nKey="fishStats.trendAvg"
                        values={{ value: trendSummary.avg }}
                        components={{ strong: <strong className="text-text-primary" /> }}
                      />
                    </span>
                    <span>
                      <Trans
                        i18nKey="fishStats.trendPeak"
                        values={{ value: trendSummary.peak.val, day: trendSummary.peak.day.slice(5) }}
                        components={{ strong: <strong className="text-text-primary" /> }}
                      />
                    </span>
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 右卡：选中日渔获明细与流水 */}
          <section className="mp-card flex flex-col min-h-0">
            <div className="mp-card-head flex-wrap">
              <h2 className="mp-card-title">{t('fishStats.dayDetails', { day: selectedDay })}</h2>
              <div className="mp-segmented w-full sm:w-auto max-w-full overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden !gap-0.5 sm:!gap-[2px]">
                {(
                  [
                    ['all', t('fishStats.filterAll')],
                    ['coastal', t('fishStats.mode.coastal.shortLabel')],
                    ['bazaar_bridge', t('fishStats.mode.bazaar_bridge.shortLabel')],
                    ['spot', t('fishStats.mode.spot.shortLabel')],
                    ['assist', t('fishStats.mode.assist.shortLabel')],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setModeFilter(key)}
                    className={clsx(
                      'mp-seg-item flex-1 sm:flex-none !px-1.5 sm:!px-2.5',
                      modeFilter === key && 'active',
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="p-4 flex-1 min-h-0 overflow-y-auto space-y-4">
              {/* 鱼种筛选栏 */}
              {availableSpecies.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <SelectDropdown
                    ariaLabel={t('fishStats.filterBySpecies')}
                    value={fishFilter}
                    onChange={(val) => {
                      setFishFilter(val);
                      if (val !== 'all') setMetric('catches');
                    }}
                    align="start"
                    minMenuWidth={200}
                    className="min-w-[160px] max-w-60"
                    triggerClassName="!h-8 !rounded-[8px] !border-border-strong !bg-bg-elevated !px-2.5 !text-xs !text-text-primary"
                    triggerLeading={<Filter className="h-3.5 w-3.5 text-text-muted" />}
                    options={[
                      { value: 'all', label: t('fishStats.allSpecies') },
                      ...availableSpecies.map(([name, total]) => {
                        const rarity = getFishRarity(name, knownFishRarity[name]);
                        const dotClass =
                          rarity === 'gold'
                            ? 'bg-amber-400'
                            : rarity === 'purple'
                              ? 'bg-purple-400'
                              : 'bg-text-muted/60';
                        return {
                          value: name,
                          label: formatFishSelectOption(name, total, rarity),
                          leading: <span className={`inline-block h-2 w-2 rounded-full ${dotClass}`} />,
                        };
                      }),
                    ]}
                  />
                  {fishFilter !== 'all' && (
                    <button
                      type="button"
                      onClick={() => setFishFilter('all')}
                      className="mp-btn mp-btn-sm mp-btn-ghost"
                    >
                      {t('fishStats.clearSpeciesFilter')}
                    </button>
                  )}
                </div>
              )}

              {/* 当日鱼种标签墙 */}
              {(selectedDayFish.length > 0 || (selectedDoc?.summary?.unidentified_catches ?? 0) > 0) && (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-text-secondary">
                    <span>{t('fishStats.daySpeciesSummary')}</span>
                    {(selectedDayRarityCounts.gold > 0 ||
                      selectedDayRarityCounts.purple > 0 ||
                      (selectedDoc?.summary?.radiant_catches ?? 0) > 0) && (
                      <div className="flex items-center gap-1.5 tabular-nums">
                        {(selectedDoc?.summary?.radiant_catches ?? 0) > 0 && (
                          <span className="mp-pill mp-pill-radiant">
                            {t('fishStats.qualityRadiantFish', { value: selectedDoc!.summary!.radiant_catches!.toLocaleString('zh-CN') })}
                          </span>
                        )}
                        {selectedDayRarityCounts.gold > 0 && (
                          <span className="mp-pill mp-pill-gold">
                            {t('fishStats.qualityGoldFish', { value: selectedDayRarityCounts.gold.toLocaleString('zh-CN') })}
                          </span>
                        )}
                        {selectedDayRarityCounts.purple > 0 && (
                          <span className="mp-pill mp-pill-purple">
                            {t('fishStats.qualityPurpleFish', { value: selectedDayRarityCounts.purple.toLocaleString('zh-CN') })}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {selectedDayFish.map(([name, qty]) => {
                      const active = fishFilter === name;
                      const rarity = getFishRarity(name, selectedDayRarityMap[name]);
                      const priceInfo = lookupFishPriceInfo(name, selectedDayRarityMap[name]);
                      const unitWeighted = priceInfo
                        ? calcWeightedUnitPrice(priceInfo.sellPrices, profitSettings.starWeights)
                        : null;
                      const chipTitle = priceInfo && unitWeighted !== null
                        ? t('fishStats.speciesPriceTitleQty', { name, unit: formatUnitDough(unitWeighted), p1: priceInfo.sellPrices[0], p2: priceInfo.sellPrices[1], p3: priceInfo.sellPrices[2], qty, total: formatDough(unitWeighted * qty) })
                        : undefined;
                      return (
                        <button
                          key={name}
                          type="button"
                          title={chipTitle}
                          onClick={() => {
                            const next = active ? 'all' : name;
                            setFishFilter(next);
                            if (next !== 'all') setMetric('catches');
                          }}
                          className={clsx(
                            'inline-flex h-7 items-center gap-1.5 rounded-[4px] border px-2 text-xs font-medium tabular-nums transition-colors',
                            rarity === 'gold'
                              ? clsx(
                                  'border-[#f59e0b] bg-[#fef3c7] text-[#92400e] dark:border-amber-400/40 dark:bg-amber-500/15 dark:text-amber-200',
                                  active && 'ring-2 ring-accent ring-offset-1 ring-offset-bg-elevated font-semibold',
                                )
                              : rarity === 'purple'
                                ? clsx(
                                    'border-[#a855f7] bg-[#f3e8ff] text-[#6b21a8] dark:border-purple-400/40 dark:bg-purple-500/18 dark:text-purple-200',
                                    active && 'ring-2 ring-accent ring-offset-1 ring-offset-bg-elevated font-semibold',
                                  )
                                : active
                                  ? 'border-accent bg-[var(--mp-accent-soft)] text-accent font-semibold'
                                  : 'border-border bg-bg-canvas text-text-primary hover:border-accent/50',
                          )}
                        >
                          <span>{name}</span>
                          <RadiantBadge count={selectedDoc?.radiant_fish?.[name] ?? 0} />
                          <strong className="font-semibold">×{qty.toLocaleString('zh-CN')}</strong>
                        </button>
                      );
                    })}
                    {(selectedDoc?.summary?.unidentified_catches ?? 0) > 0 && (
                      <span className="inline-flex h-7 items-center gap-1 rounded-[4px] border border-dashed border-border bg-bg-canvas px-2 text-xs tabular-nums text-text-muted">
                        <span>{t('fishStats.unidentifiedNames')}</span>
                        <span>×{selectedDoc!.summary!.unidentified_catches}</span>
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* 当日单次钓鱼会话流水 */}
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs font-bold text-text-secondary">
                  <span>{t('fishStats.singleSessions')}</span>
                  <span className="font-normal text-text-muted tabular-nums">
                    {t('fishStats.sessionsField', { count: filteredSessions.length })}
                  </span>
                </div>

                {loading && !data ? (
                  <div className="py-10 text-center text-xs text-text-muted">{t('fishStats.loadingFish')}</div>
                ) : filteredSessions.length === 0 ? (
                  <div className="rounded-[8px] border border-dashed border-border bg-bg-canvas px-4 py-8 text-center text-xs text-text-muted">
                    <p>
                      {selectedDoc?.sessions?.length
                        ? t('fishStats.noSessionMatch')
                        : t('fishStats.noSessionDay', { day: selectedDay })}
                    </p>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {filteredSessions.map((session) => {
                      const modeInfo = MODE_META[session.mode as FishingMode] ?? {
                        label: session.mode,
                        shortLabel: session.mode,
                        desc: '',
                        tone: 'bg-bg-tertiary text-text-secondary',
                      };
                      const sessionRarityMap = session.fish_rarity
                        ? { ...selectedDayRarityMap, ...session.fish_rarity }
                        : selectedDayRarityMap;
                      const sessionRarityCounts = countFishMapByRarity(session.fish, sessionRarityMap);
                      const sessionGoldQuality = Math.max(
                        sessionRarityCounts.gold,
                        session.gold_rarity_catches ?? 0,
                      );
                      const sessionPurpleQuality = Math.max(
                        sessionRarityCounts.purple,
                        session.purple_catches ?? 0,
                      );
                      const sessionFish = Object.entries(session.fish ?? {})
                        .filter(([, qty]) => qty > 0)
                        .sort((a, b) => {
                          const ra = raritySortRank(getFishRarity(a[0], sessionRarityMap[a[0]]));
                          const rb = raritySortRank(getFishRarity(b[0], sessionRarityMap[b[0]]));
                          if (ra !== rb) return ra - rb;
                          return b[1] - a[1] || a[0].localeCompare(b[0], 'zh-CN');
                        });
                      const cph = calcCatchesPerHour(session.catches, session.duration_secs);
                      const sessionProfit = estimateFishingProfit(
                        {
                          fish: session.fish,
                          fishRarity: sessionRarityMap,
                          radiantFish: session.radiant_fish,
                          unidentifiedCatches: session.unidentified_catches,
                          durationSecs: session.duration_secs,
                        },
                        profitSettings,
                      );
                      const sessionEndTime =
                        session.ended_at ||
                        (session.status !== 'running' ? session.updated_at : null);
                      return (
                        <div
                          key={session.id}
                          className="rounded-[8px] border border-border bg-bg-canvas p-3 space-y-2 tabular-nums"
                        >
                          <div className="flex flex-wrap items-center gap-2 text-[13px]">
                            <span className="font-mono text-xs text-text-muted">
                              {formatTimeOnly(session.started_at)}
                              {sessionEndTime
                                ? ` – ${formatTimeOnly(sessionEndTime)}`
                                : session.status === 'running'
                                  ? ` – ${t('fishStats.ongoing')}`
                                  : ''}
                            </span>
                            <span className="mp-pill mp-pill-accent">{modeInfo.shortLabel}</span>
                            <span className="font-semibold text-text-primary">
                              {session.casts > 0
                                ? t(session.mode === 'assist' ? 'fishStats.sessionCatchesHooks' : 'fishStats.sessionCatchesCasts', {
                                    catches: session.catches,
                                    casts: session.casts,
                                  })
                                : t('fishStats.sessionCatches', { catches: session.catches })}
                            </span>
                            {session.status === 'running' && (
                              <span className="mp-pill mp-pill-ok">
                                <span className="h-1.5 w-1.5 rounded-full bg-success" />
                                {t('fishStats.ongoing')}
                              </span>
                            )}
                            {session.status === 'stopped' && (
                              <span className="mp-pill mp-pill-neutral">
                                {session.stop_reason || t('fishStats.stoppedManually')}
                              </span>
                            )}
                            {session.status === 'interrupted' && (
                              <span className="mp-pill mp-pill-warn">
                                {session.stop_reason || t('fishStats.interrupted')}
                              </span>
                            )}
                            {session.status === 'completed' && session.stop_reason && (
                              <span className="mp-pill mp-pill-neutral">{session.stop_reason}</span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-secondary">
                            <span>{t('fishStats.duration', { value: formatDuration(session.duration_secs) })}</span>
                            {cph > 0 && <span>{t('fishStats.efficiency', { value: t('fishStats.perHour', { count: cph }) })}</span>}
                            {sessionProfit.pricedCount > 0 && (
                              <span
                                className="font-semibold text-text-primary"
                                title={t('fishStats.sessionProfitTitle', { direct: formatDough(sessionProfit.directWeighted), min: formatDough(sessionProfit.directMin), max: formatDough(sessionProfit.directMax), soup: formatDough(sessionProfit.soupStrategyWeighted), pots: sessionProfit.soupPotCount })}
                              >
                                {t('fishStats.estimateAbout', { value: formatDough(sessionProfit.directWeighted) })}
                                {sessionProfit.soupNetGainWeighted > 0
                                  ? t('fishStats.soupSuffix', { value: formatDough(sessionProfit.soupStrategyWeighted) })
                                  : ''}
                              </span>
                            )}
                            {sessionGoldQuality > 0 && (
                              <span className="font-semibold text-[#b45309] dark:text-amber-300">
                                {t('fishStats.qualityGoldFish', { value: sessionGoldQuality })}
                              </span>
                            )}
                            {sessionPurpleQuality > 0 && (
                              <span className="font-semibold text-[#7c3aed] dark:text-purple-300">
                                {t('fishStats.qualityPurpleFish', { value: sessionPurpleQuality })}
                              </span>
                            )}
                            {(session.radiant_catches ?? 0) > 0 && (
                              <span className="font-semibold text-[#c026d3] dark:text-fuchsia-300">
                                {t('fishStats.qualityRadiantFish', { value: session.radiant_catches })}
                              </span>
                            )}
                            {session.gold_catches > 0 && (
                              <span>{t('fishStats.goldEdgeFish', { count: session.gold_catches })}</span>
                            )}
                            {session.new_catches > 0 && (
                              <span className="text-accent">{t('fishStats.newEntriesTimes', { count: session.new_catches })}</span>
                            )}
                            {session.eats > 0 && <span>{t('fishStats.eatsTimes', { count: session.eats })}</span>}
                            {session.escaped > 0 && <span>{t('fishStats.escapedTimes', { count: session.escaped })}</span>}
                            {session.timeouts > 0 && <span>{t('fishStats.timeoutsTimes', { count: session.timeouts })}</span>}
                            {session.record_harvest === false && (
                              <span className="text-text-muted">{t('fishStats.namesOff')}</span>
                            )}
                          </div>
                          {(sessionFish.length > 0 || (session.unidentified_catches ?? 0) > 0) && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              {sessionFish.map(([name, qty]) => {
                                const rarity = getFishRarity(name, sessionRarityMap[name]);
                                return (
                                  <button
                                    key={name}
                                    type="button"
                                    onClick={() => {
                                      setFishFilter(name);
                                      setMetric('catches');
                                    }}
                                    className={clsx(
                                      'inline-flex h-6 items-center gap-1 rounded-[4px] border px-2 text-xs font-medium tabular-nums transition-colors',
                                      rarity === 'gold'
                                        ? 'border-[#f59e0b] bg-[#fef3c7] text-[#92400e] dark:border-amber-400/40 dark:bg-amber-500/15 dark:text-amber-200'
                                        : rarity === 'purple'
                                          ? 'border-[#a855f7] bg-[#f3e8ff] text-[#6b21a8] dark:border-purple-400/40 dark:bg-purple-500/18 dark:text-purple-200'
                                          : 'border-border bg-bg-elevated text-text-secondary hover:border-accent/45 hover:text-text-primary',
                                    )}
                                  >
                                    <span>{name}</span>
                                    <RadiantBadge count={session.radiant_fish?.[name] ?? 0} />
                                    <strong className="font-semibold">×{qty.toLocaleString('zh-CN')}</strong>
                                  </button>
                                );
                              })}
                              {(session.unidentified_catches ?? 0) > 0 && (
                                <span className="inline-flex h-6 items-center rounded-[4px] border border-dashed border-border bg-bg-elevated px-2 text-xs tabular-nums text-text-muted">
                                  {t('fishStats.unidentifiedCount', { count: session.unidentified_catches })}
                                </span>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              <p className="text-xs leading-5 text-text-muted">
                {t('fishStats.footnote')}
              </p>
            </div>
          </section>
          </div>
        </>
      )}

      <ConfirmDialog
        open={pendingClearTarget !== null}
        title={t('fishStats.clearKindTitle', { label: t('fishStats.kind.fish.clearLabel') })}
        message={
          pendingClearTarget?.isScoped && pendingClearTarget.label
            ? t('fishStats.clearConfirmFishScoped', { account: pendingClearTarget.label })
            : t('fishStats.clearConfirmFishAll')
        }
        confirmText={t('fishStats.confirmClear')}
        cancelText={t('common.cancel')}
        destructive
        onConfirm={() => {
          const target = pendingClearTarget;
          setPendingClearTarget(null);
          if (target) {
            void onClear(target);
          }
        }}
        onCancel={() => setPendingClearTarget(null)}
      />
    </div>
  );
}
