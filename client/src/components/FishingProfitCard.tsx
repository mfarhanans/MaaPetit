import { useState, type ReactNode } from 'react';
import clsx from 'clsx';
import { useTranslation } from 'react-i18next';
import { RotateCcw, SlidersHorizontal } from 'lucide-react';
import {
  DEFAULT_FISHING_PROFIT_SETTINGS,
  DEFAULT_STAR_WEIGHTS,
  formatDough,
  getSoupTierDisplayLabel,
  normalizeStarWeights,
  SOUP_PROFICIENCY_TIERS,
  STAR_WEIGHT_PRESETS,
  type FishingProfitEstimate,
  type FishingProfitSettings,
  type RadiantPolicy,
  type SoupProficiencyTier,
  type SoupScope,
} from '@/utils/fishingProfit';
import { Segmented } from './ui/FeaturePage';

export interface FishingProfitCardProps {
  title: string;
  subtitle?: string;
  headerAside?: ReactNode;
  estimate: FishingProfitEstimate;
  settings: FishingProfitSettings;
  onChangeSettings: (next: FishingProfitSettings) => void;
  emptyHint?: string;
  className?: string;
}

export function FishingProfitCard({
  title,
  subtitle,
  headerAside,
  estimate,
  settings,
  onChangeSettings,
  emptyHint,
  className,
}: FishingProfitCardProps) {
  const { t } = useTranslation();
  const [settingsOpen, setSettingsOpen] = useState(false);

  const normalized = normalizeStarWeights(settings.starWeights);
  const pct1 = Math.round(normalized.p1 * 100);
  const pct2 = Math.round(normalized.p2 * 100);
  const pct3 = Math.max(0, 100 - pct1 - pct2);
  const weightSum = settings.starWeights.star1 + settings.starWeights.star2 + settings.starWeights.star3;

  const soupLabel = getSoupTierDisplayLabel(settings);
  const scopeLabel =
    settings.soupScope === 'normal_only' ? t('profitCard.scopeNormalShort') : t('profitCard.scopeAllShort');
  const hasAnyPriced = estimate.pricedCount > 0;

  const totalForShare = Math.max(1, estimate.soupStrategyWeighted);
  const goldShare = Math.round((estimate.byRarity.gold.soupTotalWeighted / totalForShare) * 100);
  const purpleShare = Math.round((estimate.byRarity.purple.soupTotalWeighted / totalForShare) * 100);
  const normalShare = hasAnyPriced ? Math.max(0, 100 - goldShare - purpleShare) : 0;

  const updateWeights = (key: 'star1' | 'star2' | 'star3', raw: string) => {
    const parsed = Number(raw);
    const val = Number.isFinite(parsed) ? Math.min(100, Math.max(0, parsed)) : 0;
    onChangeSettings({
      ...settings,
      starWeights: { ...settings.starWeights, [key]: val },
    });
  };

  const handleTierChange = (tier: SoupProficiencyTier) => {
    const preset = SOUP_PROFICIENCY_TIERS.find((item) => item.id === tier);
    onChangeSettings({
      ...settings,
      soupTier: tier,
      customSoupMultiplier: preset ? preset.multiplier : settings.customSoupMultiplier,
    });
  };

  const handleCustomMultChange = (raw: string) => {
    const parsed = Number(raw);
    const clamped = Number.isFinite(parsed) ? Math.min(5, Math.max(1, parsed)) : 1.2;
    onChangeSettings({
      ...settings,
      soupTier: 'custom',
      customSoupMultiplier: clamped,
    });
  };

  const handleScopeChange = (soupScope: SoupScope) => {
    onChangeSettings({ ...settings, soupScope });
  };

  const handleRadiantPolicyChange = (radiantPolicy: RadiantPolicy) => {
    onChangeSettings({ ...settings, radiantPolicy });
  };

  const handleReset = () => {
    onChangeSettings({
      ...DEFAULT_FISHING_PROFIT_SETTINGS,
      starWeights: { ...DEFAULT_STAR_WEIGHTS },
    });
  };

  return (
    <section className={clsx('mp-card shrink-0', className)}>
      <div className="mp-card-head flex-wrap">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <h2 className="mp-card-title">{title}</h2>
          {subtitle && <span className="text-xs text-text-muted">{subtitle}</span>}
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {headerAside}
          <button
            type="button"
            aria-expanded={settingsOpen}
            onClick={() => setSettingsOpen((prev) => !prev)}
            className={clsx(
              'mp-btn mp-btn-sm tabular-nums',
              settingsOpen && '!border-accent !bg-[var(--mp-accent-soft)] !text-accent font-semibold',
            )}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>
              {pct1}:{pct2}:{pct3} · {soupLabel}
            </span>
          </button>
        </div>
      </div>

      <div className="p-4 space-y-3">
        {/* 可折叠参数设置面板（Tier-2 嵌套表面 bg-bg-canvas） */}
        {settingsOpen && (
          <div className="rounded-[8px] border border-border bg-bg-canvas p-3.5 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-border">
              <span className="font-semibold text-text-primary">{t('profitCard.settingsTitleFish')}</span>
              <button type="button" onClick={handleReset} className="mp-btn mp-btn-sm mp-btn-ghost !h-7 !px-2 !text-xs">
                <RotateCcw className="h-3 w-3" />
                <span>{t('profitCard.reset')}</span>
              </button>
            </div>

            {/* 1/2/3星概率权重 */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-text-secondary tabular-nums">
                  {weightSum !== 100
                    ? t('profitCard.weightsLabelSum', { p1: pct1, p2: pct2, p3: pct3, sum: weightSum })
                    : t('profitCard.weightsLabel', { p1: pct1, p2: pct2, p3: pct3 })}
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {STAR_WEIGHT_PRESETS.map((preset) => {
                    const active =
                      settings.starWeights.star1 === preset.weights.star1 &&
                      settings.starWeights.star2 === preset.weights.star2 &&
                      settings.starWeights.star3 === preset.weights.star3;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        onClick={() =>
                          onChangeSettings({
                            ...settings,
                            starWeights: { ...preset.weights },
                          })
                        }
                        className={clsx(
                          'h-6 rounded-[4px] border px-2 text-xs tabular-nums transition-colors',
                          active
                            ? 'border-accent bg-[var(--mp-accent-soft)] font-semibold text-accent'
                            : 'border-border bg-bg-elevated text-text-secondary hover:border-border-strong hover:text-text-primary',
                        )}
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                {(
                  [
                    ['star1', t('profitCard.weightStar', { n: 1 })],
                    ['star2', t('profitCard.weightStar', { n: 2 })],
                    ['star3', t('profitCard.weightStar', { n: 3 })],
                  ] as const
                ).map(([key, label]) => (
                  <label
                    key={key}
                    className="flex items-center justify-between gap-2 rounded-[6px] border border-border bg-bg-elevated px-2.5 py-1.5"
                  >
                    <span className="text-text-secondary">{label}</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step={1}
                      aria-label={label}
                      value={settings.starWeights[key]}
                      onChange={(e) => updateWeights(key, e.target.value)}
                      className="w-14 h-6 rounded-[4px] border border-border-strong bg-bg-canvas px-1.5 text-right text-xs tabular-nums text-text-primary outline-none focus:border-accent"
                    />
                  </label>
                ))}
              </div>
            </div>

            {/* 时鱼汤食谱熟练度档位 */}
            <div className="space-y-2">
              <span className="text-text-secondary">{t('profitCard.soupMultTitle')}</span>
              <div className="flex flex-wrap items-center gap-2">
                <div role="group" aria-label={t('profitCard.tierGroup')} className="mp-segmented flex-wrap">
                  {SOUP_PROFICIENCY_TIERS.map((tier) => (
                    <button
                      key={tier.id}
                      type="button"
                      aria-pressed={settings.soupTier === tier.id}
                      onClick={() => handleTierChange(tier.id)}
                      className={clsx('mp-seg-item tabular-nums', settings.soupTier === tier.id && 'active')}
                    >
                      {tier.shortLabel} ×{tier.multiplier.toFixed(2)}
                    </button>
                  ))}
                </div>
                <label
                  className={clsx(
                    'inline-flex h-8 items-center gap-1.5 rounded-[8px] border px-2.5 text-xs tabular-nums',
                    settings.soupTier === 'custom'
                      ? 'border-accent bg-[var(--mp-accent-soft)] text-accent font-semibold'
                      : 'border-border-strong bg-bg-elevated text-text-secondary',
                  )}
                >
                  <span>{t('profitCard.customMult')}</span>
                  <input
                    type="number"
                    min={1}
                    max={5}
                    step={0.05}
                    aria-label={t('profitCard.customMultAria')}
                    value={settings.customSoupMultiplier}
                    onChange={(e) => handleCustomMultChange(e.target.value)}
                    className="w-14 h-6 rounded-[4px] border border-border-strong bg-bg-canvas px-1.5 text-right text-xs font-normal tabular-nums text-text-primary outline-none focus:border-accent"
                  />
                </label>
              </div>
            </div>

            {/* 煮汤范围与焕彩策略 */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-text-secondary">{t('profitCard.scopeTitle')}</span>
                <Segmented
                  label={t('profitCard.scopeAria')}
                  className="max-w-full flex-wrap"
                  value={settings.soupScope}
                  onChange={handleScopeChange}
                  options={
                    [
                      ['normal_only', t('profitCard.scopeNormalOption')],
                      ['all_eligible', t('profitCard.scopeAllShort')],
                    ] as const
                  }
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-text-secondary">{t('fishStats.radiantIndividual')}</span>
                <Segmented
                  label={t('profitCard.radiantPolicyAria')}
                  value={settings.radiantPolicy}
                  onChange={handleRadiantPolicyChange}
                  options={
                    [
                      ['keep', t('profitCard.keepFish')],
                      ['sell_star3', t('profitCard.sellStar3Fish')],
                    ] as const
                  }
                />
              </div>
            </div>
          </div>
        )}

        {!hasAnyPriced ? (
          <div className="rounded-[8px] border border-dashed border-border bg-bg-canvas px-4 py-5 text-center text-xs text-text-muted">
            {emptyHint ?? t('profitCard.emptyHintFish')}
          </div>
        ) : (
          <>
            {/* 三列收益核心指标（遵循新版无冗余图标的扁平卡片风格） */}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {/* 1. 生鱼直卖估算 */}
              <div className="rounded-[8px] border border-border bg-bg-canvas p-3.5 flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-2 text-xs text-text-muted tabular-nums">
                  <span className="font-medium">{t('profitCard.directTitle')}</span>
                  <span>{t('profitCard.totalFish', { value: estimate.pricedCount.toLocaleString('zh-CN') })}</span>
                </div>
                <div className="text-2xl font-bold leading-7 tabular-nums text-text-primary flex items-baseline gap-1">
                  <span>{formatDough(estimate.directWeighted)}</span>
                  <span className="text-[13px] font-medium text-text-secondary">{t('profitCard.coins')}</span>
                </div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs tabular-nums text-text-muted">
                  <span>
                    {t('profitCard.rangeLine', { min: formatDough(estimate.directMin), max: formatDough(estimate.directMax) })}
                  </span>
                  {estimate.directCoinsPerHour > 0 && (
                    <span className="font-semibold text-accent">
                      {t('profitCard.approxPerHourSpaced', { value: formatDough(estimate.directCoinsPerHour) })}
                    </span>
                  )}
                </div>
              </div>

              {/* 2. 时鱼汤加工方案估算 */}
              <div className="rounded-[8px] border border-[var(--mp-selected-border)] bg-[var(--mp-accent-soft)] p-3.5 flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-2 text-xs text-text-secondary tabular-nums">
                  <span className="font-semibold text-text-primary">{t('profitCard.soupTitle')}</span>
                  <span className="truncate text-text-muted">
                    {scopeLabel} · {soupLabel}
                  </span>
                </div>
                <div className="flex flex-wrap items-baseline gap-2">
                  <div className="text-2xl font-bold leading-7 tabular-nums text-text-primary flex items-baseline gap-1">
                    <span>{formatDough(estimate.soupStrategyWeighted)}</span>
                    <span className="text-[13px] font-medium text-text-secondary">{t('profitCard.coins')}</span>
                  </div>
                  {estimate.soupNetGainWeighted > 0 && (
                    <span className="mp-pill mp-pill-ok">+{formatDough(estimate.soupNetGainWeighted)}</span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs tabular-nums text-text-secondary">
                  <span>
                    {t('profitCard.soupPots', {
                      pots: estimate.soupPotCount.toLocaleString('zh-CN'),
                      cooked: estimate.cookedFishCount,
                      sold: estimate.directSoldFishCount,
                    })}
                  </span>
                  {estimate.soupCoinsPerHour > 0 && (
                    <span className="font-semibold text-accent">
                      {t('profitCard.approxPerHourSpaced', { value: formatDough(estimate.soupCoinsPerHour) })}
                    </span>
                  )}
                </div>
              </div>

              {/* 3. 分品质收益构成 */}
              <div className="rounded-[8px] border border-border bg-bg-canvas p-3.5 flex flex-col gap-2">
                <div className="flex items-center justify-between text-xs text-text-muted tabular-nums">
                  <span className="font-medium">{t('profitCard.compTitle')}</span>
                  <span>100%</span>
                </div>
                <div className="flex h-2 overflow-hidden rounded-full bg-bg-panel" aria-hidden="true">
                  {goldShare > 0 && <div className="bg-amber-500" style={{ width: `${goldShare}%` }} />}
                  {purpleShare > 0 && <div className="bg-purple-500" style={{ width: `${purpleShare}%` }} />}
                  {normalShare > 0 && <div className="bg-accent" style={{ width: `${normalShare}%` }} />}
                </div>
                <div className="space-y-1 text-xs tabular-nums">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#b45309] dark:text-amber-300">
                      {t(settings.soupScope === 'all_eligible' ? 'profitCard.goldEstimate' : 'profitCard.goldDirect', {
                        count: estimate.byRarity.gold.count,
                      })}
                    </span>
                    <span className="text-text-primary">
                      {t('profitCard.shareValue', { value: formatDough(estimate.byRarity.gold.soupTotalWeighted), pct: goldShare })}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#7c3aed] dark:text-purple-300">
                      {t(settings.soupScope === 'all_eligible' ? 'profitCard.purpleEstimate' : 'profitCard.purpleDirect', {
                        count: estimate.byRarity.purple.count,
                      })}
                    </span>
                    <span className="text-text-primary">
                      {t('profitCard.shareValue', { value: formatDough(estimate.byRarity.purple.soupTotalWeighted), pct: purpleShare })}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-text-secondary">
                      {t('profitCard.normalSoup', { count: estimate.byRarity.normal.count })}
                    </span>
                    <span className="text-text-primary">
                      {t('profitCard.shareValue', { value: formatDough(estimate.byRarity.normal.soupTotalWeighted), pct: normalShare })}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* 口径与未计入说明 */}
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-xs leading-5 text-text-muted">
              <span>
                {t('profitCard.methodNote', {
                  p1: pct1,
                  p2: pct2,
                  p3: pct3,
                  mult: estimate.soupMultiplier.toFixed(2),
                })}
              </span>
              {estimate.excludedRadiantCount > 0 && (
                <span className="mp-pill mp-pill-radiant">
                  {t('profitCard.excludedRadiant', { value: estimate.excludedRadiantCount.toLocaleString('zh-CN') })}
                </span>
              )}
              {estimate.unpricedCount > 0 && (
                <span className="mp-pill mp-pill-neutral">
                  {t('profitCard.unpriced', { value: estimate.unpricedCount.toLocaleString('zh-CN') })}
                </span>
              )}
            </div>
          </>
        )}
      </div>
    </section>
  );
}
