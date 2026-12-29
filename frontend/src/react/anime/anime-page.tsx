import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { peachHistory } from '@peach/history';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';
import { LinkButton } from '@/components/base/buttons/link-button';
import { apiGet, apiSend } from '../../api';
import { t } from '../../i18n';
import { cardClass } from '../components/card';
import { spriteGlyph } from '../components/sprite-glyph';
import { NewCatalogProfile } from '../index/catalog-membership';
import type { IndexPerson } from '../index/index-data';
import { RosterDock, useRosterSelection } from '../index/roster-selection';
import { Icon } from '../settings-panel/icon';
import { PLAYLISTS_KEY } from '../playlists/playlists';
import { AnimeDiscover, AnimeOnlineCatalog, AnimeReleases, AnimeWants, type AnimeMode } from './anime-sections';

export interface AnimeSeriesItem {
  id: number;
  name: string;
  count: number;
  cover_asset_id: number | null;
  has_thumb: boolean;
  cover_url?: string;
  has_cover?: boolean;
  has_local_poster?: boolean;
  latest_added_at?: string | null;
}

interface AnimeCompleteItem {
  asset_id: number;
  name: string;
  mode: string;
  provider: string;
  subject_id: number;
  matched_title: string;
  original_title?: string;
  air_date?: string;
  cover_url?: string;
  url?: string;
  tier?: string;
  will_fill_cover: boolean;
  will_fill_fields: string[];
}

interface AnimeCompleteStatus {
  status: 'idle' | 'running' | 'complete' | 'failed';
  phase: 'idle' | 'matching' | 'downloading_covers' | 'writing_metadata' | 'complete' | 'failed';
  apply: boolean;
  covers_only?: boolean;
  mode?: string;
  checked: number;
  total: number;
  matched: number;
  applied_covers: number;
  applied_metadata: number;
  current_name?: string;
  current_title?: string;
  items: AnimeCompleteItem[];
  error?: string;
}

export interface AnimeSeriesResponse {
  configured: boolean;
  has_library?: boolean;
  keywords?: string[];
  items: AnimeSeriesItem[];
}

export type AutoClassifyAction = 'tag' | 'retitle' | 'isolate_junk';

export interface AutoClassifyItem {
  asset_id: number;
  name: string;
  tier: string;
  mode: string;
  tag: string;
  matched_title: string;
  action?: AutoClassifyAction;
  proposed_series?: string;
  proposed_title?: string;
  reason?: string;
  cover_url?: string;
  has_cover?: boolean;
  cover_needed?: boolean;
  tag_needed?: boolean;
}

export interface AutoClassifyResponse {
  ok: boolean;
  count: number;
  applied: number;
  tag_count?: number;
  retitle_count?: number;
  junk_count?: number;
  covers_planned?: number;
  covers_applied?: number;
  cover_errors?: number;
  items: AutoClassifyItem[];
}

const DEFAULT_KEYWORDS = [
  'anime', 'hentai', 'hanime', '动漫', '動漫', '动画', '動畫', // i18n-exempt: 默认动漫路径匹配关键词
  '里番', '裏番', '3d动画', '3d動畫', '[ani]', '【ani】', // i18n-exempt: 默认动漫路径匹配关键词
];

export type AnimeTab = 'library' | 'series' | 'wants' | 'releases' | 'discover' | 'online';

const ANIME_TABS: readonly { value: AnimeTab; labelKey: string }[] = [
  { value: 'library', labelKey: 'catalog:anime.collection' },
  { value: 'series', labelKey: 'catalog:anime.series' },
  { value: 'wants', labelKey: 'catalog:anime.wants' },
  { value: 'releases', labelKey: 'catalog:anime.releases' },
  { value: 'discover', labelKey: 'catalog:anime.discover' },
  { value: 'online', labelKey: 'catalog:anime.online' },
];

export function animeLibraryPath(mode: AnimeMode): string {
  return mode === 'hentai' ? '/?anime=hentai' : '/?anime=1';
}

export function animeMode(search: string): AnimeMode {
  const params = new URLSearchParams(search);
  return params.get('mode') === 'hentai' || params.get('anime') === 'hentai' ? 'hentai' : 'anime';
}

export function animeTab(pathname: string, search: string): AnimeTab {
  if (pathname === '/anime') {
    const raw = new URLSearchParams(search).get('tab');
    if (raw === 'library' || raw === 'series' || raw === 'wants' || raw === 'releases' || raw === 'discover' || raw === 'online') {
      return raw;
    }
    return 'series';
  }
  return 'library';
}

const navSeq = () => peachHistory.navigation.seq;

/** 动漫专区常驻页头：在 `/?anime=1`（完整馆藏网格）与 `/anime?tab=...`（系列、想要、新作、发现、在线目录）之间共用。 */
export function AnimePageHeader({
  navigate,
  onRulesSaved,
}: {
  navigate(path: string): void;
  onRulesSaved?: () => void;
}) {
  useSyncExternalStore(peachHistory.listen, navSeq);
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<AnimeTab>(() => animeTab(location.pathname, location.search));
  const [rulesOpen, setRulesOpen] = useState(false);
  const [draftKeywords, setDraftKeywords] = useState<string[] | null>(null);
  const [newKeyword, setNewKeyword] = useState('');
  const [savedNotice, setSavedNotice] = useState(false);
  const [classifyOpen, setClassifyOpen] = useState(false);
  const [classifyItems, setClassifyItems] = useState<AutoClassifyItem[] | null>(null);
  const [classifyNotice, setClassifyNotice] = useState('');
  const [completeOpen, setCompleteOpen] = useState(false);
  const [completeNotice, setCompleteNotice] = useState('');
  const lastStatusRef = useRef<string>('idle');

  const completeStatus = useQuery({
    queryKey: ['anime-auto-complete-status'],
    queryFn: ({ signal }) => apiGet<AnimeCompleteStatus>('/api/anime/auto-complete', signal),
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 600 : false),
  });

  const job = completeStatus.data;
  const completeRunning = job?.status === 'running';
  const completeItems = job?.items ?? [];

  useEffect(() => {
    const status = job?.status ?? 'idle';
    if (status === 'running') {
      setCompleteOpen(true);
      setCompleteNotice('');
    } else if (lastStatusRef.current === 'running' && status === 'complete' && job) {
      if (job.apply) {
        setCompleteNotice(t('catalog:anime.autoCompleteApplied', {
          metadata: job.applied_metadata || 0,
          covers: job.applied_covers || 0,
        }));
        void queryClient.invalidateQueries({ queryKey: ['anime-series'] });
        void queryClient.invalidateQueries({ queryKey: PLAYLISTS_KEY });
        void queryClient.invalidateQueries({ queryKey: ['catalog-grid'] });
        onRulesSaved?.();
      } else {
        setCompleteNotice('');
      }
    } else if (lastStatusRef.current === 'running' && status === 'failed' && job) {
      setCompleteNotice(t('catalog:anime.autoCompleteFailed', { error: job.error || '' }));
    }
    lastStatusRef.current = status;
  }, [job, onRulesSaved, queryClient]);

  const currentTab = animeTab(location.pathname, location.search);
  useEffect(() => {
    setTab(currentTab);
  }, [currentTab]);

  useEffect(() => {
    const sync = () => setTab(animeTab(location.pathname, location.search));
    window.addEventListener('popstate', sync);
    window.addEventListener('peach:route', sync);
    const observer = new MutationObserver(sync);
    const host = document.getElementById('animeLibraryHeader');
    if (host) observer.observe(host, { attributes: true, attributeFilter: ['hidden'] });
    return () => {
      window.removeEventListener('popstate', sync);
      window.removeEventListener('peach:route', sync);
      observer.disconnect();
    };
  }, []);

  const seriesQuery = useQuery({
    queryKey: ['anime-series'],
    queryFn: ({ signal }) => apiGet<AnimeSeriesResponse>('/api/anime/series', signal),
  });

  const activeKeywords = draftKeywords ?? seriesQuery.data?.keywords ?? [];

  const saveRules = useMutation({
    mutationFn: (keywords: string[]) => apiSend('/api/settings', { animeKeywords: keywords }, 'POST'),
    onSuccess: () => {
      setDraftKeywords(null);
      setSavedNotice(true);
      void queryClient.invalidateQueries({ queryKey: ['anime-series'] });
      onRulesSaved?.();
      window.setTimeout(() => setSavedNotice(false), 2500);
    },
  });

  const runClassify = useMutation({
    mutationFn: (apply: boolean) =>
      apiSend<AutoClassifyResponse>(
        '/api/anime/auto-classify',
        { apply, limit: 100 },
        'POST',
      ),
    onSuccess: (res, apply) => {
      setClassifyOpen(true);
      setClassifyItems(res.items || []);
      if (apply) {
        const hasCounts =
          typeof res.tag_count === 'number' ||
          typeof res.retitle_count === 'number' ||
          typeof res.junk_count === 'number';
        setClassifyNotice(
          hasCounts
            ? t('catalog:anime.autoClassifyAppliedSummary', {
                count: res.applied,
                tagCount: res.tag_count ?? 0,
                retitleCount: res.retitle_count ?? 0,
                junkCount: res.junk_count ?? 0,
              })
            : res.covers_applied
            ? t('catalog:anime.autoClassifyAppliedWithCovers', { count: res.applied, covers: res.covers_applied })
            : t('catalog:anime.autoClassifyApplied', { count: res.applied }),
        );
        void queryClient.invalidateQueries({ queryKey: ['anime-series'] });
        onRulesSaved?.();
      } else {
        setClassifyNotice('');
      }
    },
  });

  const runAutoComplete = useMutation({
    mutationFn: (vars: { apply: boolean; covers_only?: boolean }) =>
      apiSend<AnimeCompleteStatus>(
        '/api/anime/auto-complete',
        { async: true, apply: vars.apply, covers_only: Boolean(vars.covers_only), mode: animeMode(location.search), limit: 80 },
        'POST',
      ),
    onSuccess: (res) => {
      setCompleteOpen(true);
      setCompleteNotice('');
      queryClient.setQueryData(['anime-auto-complete-status'], res);
      void queryClient.invalidateQueries({ queryKey: ['anime-auto-complete-status'] });
    },
  });

  const addKeyword = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = newKeyword.trim();
    if (!trimmed) return;
    if (!activeKeywords.some(word => word.toLowerCase() === trimmed.toLowerCase())) {
      setDraftKeywords([...activeKeywords, trimmed]);
    }
    setNewKeyword('');
  };

  const removeKeyword = (target: string) => {
    setDraftKeywords(activeKeywords.filter(word => word !== target));
  };

  const currentMode = animeMode(location.search);

  const switchMode = (nextMode: AnimeMode) => {
    if (nextMode === currentMode) return;
    if (tab === 'library') {
      navigate(animeLibraryPath(nextMode));
      return;
    }
    navigate(nextMode === 'hentai' ? `/anime?tab=${tab}&mode=hentai` : `/anime?tab=${tab}`);
  };

  const switchTab = (next: AnimeTab) => {
    setTab(next);
    if (next === 'library') {
      navigate(animeLibraryPath(currentMode));
      return;
    }
    navigate(currentMode === 'hentai' ? `/anime?tab=${next}&mode=hentai` : `/anime?tab=${next}`);
  };

  return (
    <div className="flex w-full flex-col gap-4 px-4 pt-4 pb-2 md:px-6">
      <div className="flex min-w-0 flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h2 data-page-title="" className="text-display-4-medium text-text-primary max-board-narrow:text-title-1-medium">
              {currentMode === 'hentai' ? t('catalog:anime.hentaiTitle') : t('catalog:anime.title')}
            </h2>
            <div role="tablist" aria-label={t('catalog:anime.modeLabel')} className="flex items-center gap-1.5">
              <Button
                role="tab"
                aria-selected={currentMode === 'anime'}
                variant={currentMode === 'anime' ? 'primary' : 'secondary'}
                size="small"
                onClick={() => switchMode('anime')}
              >
                {t('catalog:anime.title')}
              </Button>
              <Button
                role="tab"
                aria-selected={currentMode === 'hentai'}
                variant={currentMode === 'hentai' ? 'primary' : 'secondary'}
                size="small"
                onClick={() => switchMode('hentai')}
              >
                {t('catalog:anime.hentaiTitle')}
              </Button>
            </div>
          </div>
          <div role="tablist" aria-label={t('catalog:anime.tabsLabel')} className="flex flex-wrap items-center gap-2">
            {ANIME_TABS.map(item => (
              <Button
                key={item.value}
                role="tab"
                aria-selected={tab === item.value}
                variant={tab === item.value ? 'primary' : 'secondary'}
                size="small"
                onClick={() => switchTab(item.value)}
              >
                {t(item.labelKey)}
              </Button>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            size="small"
            disabled={runAutoComplete.isPending || completeRunning}
            onClick={() => runAutoComplete.mutate({ apply: false })}
          >
            {runAutoComplete.isPending || completeRunning
              ? t('catalog:anime.autoCompleteScanning')
              : t('catalog:anime.autoComplete')}
          </Button>
          <Button
            variant="secondary"
            size="small"
            disabled={runClassify.isPending}
            onClick={() => runClassify.mutate(false)}
          >
            {runClassify.isPending ? t('catalog:anime.autoClassifyScanning') : t('catalog:anime.autoClassify')}
          </Button>
          <Button
            variant="secondary"
            size="small"
            aria-expanded={rulesOpen}
            onClick={() => setRulesOpen(open => !open)}
          >
            {t('catalog:anime.rulesSummary', { count: (seriesQuery.data?.keywords ?? []).length })}
          </Button>
        </div>
      </div>

      {completeOpen ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col gap-3 p-4' })}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-body-2-medium text-text-primary">
              {completeRunning
                ? (job?.phase === 'downloading_covers'
                    ? t('catalog:anime.autoCompletePhaseCovers')
                    : job?.phase === 'writing_metadata'
                    ? t('catalog:anime.autoCompletePhaseMetadata')
                    : t('catalog:anime.autoCompletePhaseMatching'))
                : completeNotice
                ? completeNotice
                : completeItems.length === 0
                ? t('catalog:anime.autoCompleteEmpty')
                : t('catalog:anime.autoCompletePreviewTitle', { count: completeItems.length })}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {!completeRunning && !completeNotice && completeItems.length > 0 ? (
                <>
                  <Button
                    size="small"
                    variant="secondary"
                    disabled={runAutoComplete.isPending}
                    onClick={() => runAutoComplete.mutate({ apply: true, covers_only: true })}
                  >
                    {t('catalog:anime.autoCompleteApplyCoversOnly')}
                  </Button>
                  <Button
                    size="small"
                    variant="primary"
                    disabled={runAutoComplete.isPending}
                    onClick={() => runAutoComplete.mutate({ apply: true })}
                  >
                    {t('catalog:anime.autoCompleteApply', { count: completeItems.length })}
                  </Button>
                </>
              ) : null}
              <Button size="small" variant="secondary" onClick={() => setCompleteOpen(false)}>
                {t('catalog:anime.closeModal')}
              </Button>
            </div>
          </div>
          {completeRunning && job ? (
            <div className="flex flex-col gap-1.5">
              <progress
                className="h-2 w-full overflow-hidden rounded-full accent-accent-500"
                max={job.total > 0 ? job.total : 100}
                value={job.total > 0 ? job.checked : 15}
              />
              <div className="flex flex-wrap items-center justify-between gap-2 text-caption-1-regular text-text-secondary">
                <span>
                  {t('catalog:anime.autoCompleteProgressCounts', {
                    checked: job.checked,
                    total: job.total,
                    matched: job.matched,
                    covers: job.applied_covers,
                    metadata: job.applied_metadata,
                  })}
                </span>
                {job.current_name ? (
                  <span className="max-w-md truncate text-text-tertiary">{job.current_name}</span>
                ) : null}
              </div>
            </div>
          ) : null}
          {!completeNotice && completeItems.length > 0 ? (
            <div className="flex max-h-60 flex-col gap-2 overflow-y-auto text-caption-1-regular text-text-secondary">
              {completeItems.slice(0, 30).map(item => (
                <div key={item.asset_id} className="flex items-center gap-2.5">
                  {item.cover_url ? (
                    <img
                      src={item.cover_url}
                      alt=""
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      className="h-10 w-7 shrink-0 rounded object-cover"
                    />
                  ) : null}
                  <span className="rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                    {item.provider === 'anilist' ? 'AniList' : 'Bangumi'}
                  </span>
                  <span className="max-w-xs truncate text-text-primary">{item.name}</span>
                  <span className="text-text-tertiary">→ {item.matched_title}</span>
                  {item.air_date ? <span className="text-text-tertiary">({item.air_date})</span> : null}
                  <span className="ml-auto flex items-center gap-1">
                    {item.will_fill_cover ? (
                      <span className="rounded bg-accent-500/15 px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                        {t('catalog:anime.autoCompleteCoverBadge')}
                      </span>
                    ) : null}
                    {item.will_fill_fields.length > 0 ? (
                      <span className="rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-regular text-text-secondary">
                        {t('catalog:anime.autoCompleteMetaBadge')}
                      </span>
                    ) : null}
                  </span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {classifyOpen ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col gap-3 p-4' })}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-body-2-medium text-text-primary">
              {classifyNotice
                ? classifyNotice
                : (classifyItems?.length ?? 0) === 0
                ? t('catalog:anime.autoClassifyEmpty')
                : t('catalog:anime.autoClassifyPreviewTitle', { count: classifyItems?.length ?? 0 })}
            </span>
            <div className="flex items-center gap-2">
              {!classifyNotice && (classifyItems?.length ?? 0) > 0 ? (
                <Button
                  size="small"
                  variant="primary"
                  disabled={runClassify.isPending}
                  onClick={() => runClassify.mutate(true)}
                >
                  {t('catalog:anime.autoClassifyApply', { count: classifyItems?.length ?? 0 })}
                </Button>
              ) : null}
              <Button size="small" variant="secondary" onClick={() => setClassifyOpen(false)}>
                {t('catalog:anime.closeModal')}
              </Button>
            </div>
          </div>
          {!classifyNotice && (classifyItems?.length ?? 0) > 0 ? (
            <div className="flex max-h-72 flex-col gap-2 overflow-y-auto text-caption-1-regular text-text-secondary">
              {classifyItems!.slice(0, 30).map((item) => {
                const actionLabel =
                  item.action === 'retitle'
                    ? t('catalog:anime.autoClassifyActionRetitle')
                    : item.action === 'isolate_junk'
                    ? t('catalog:anime.autoClassifyActionJunk')
                    : t('catalog:anime.autoClassifyActionTag');
                return (
                  <div key={`${item.asset_id}-${item.action ?? 'tag'}-${item.tag}`} className="flex items-center gap-2.5">
                    {item.cover_url ? (
                      <img
                        src={item.cover_url}
                        alt=""
                        loading="lazy"
                        referrerPolicy="no-referrer"
                        className="h-12 w-9 shrink-0 rounded bg-background-secondary-default object-cover"
                      />
                    ) : item.has_cover ? (
                      <img
                        src={`/poster?id=${item.asset_id}&c=4`}
                        alt=""
                        loading="lazy"
                        className="h-12 w-9 shrink-0 rounded bg-background-secondary-default object-cover"
                      />
                    ) : (
                      <div className="flex h-12 w-9 shrink-0 items-center justify-center rounded bg-background-secondary-default text-text-tertiary">
                        <Icon name="sparkles" />
                      </div>
                    )}
                    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                      <span className="rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                        {actionLabel}
                      </span>
                      {item.tag ? (
                        <span className="rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                          {item.tag}
                        </span>
                      ) : null}
                      {item.tier ? (
                        <span className="rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-regular text-text-secondary">
                          {item.tier === 'origin' ? t('catalog:anime.autoClassifyTierOrigin') : t('catalog:anime.autoClassifyTierOnline')}
                        </span>
                      ) : null}
                      {item.cover_needed ? (
                        <span className="rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-regular text-text-secondary">
                          {t('catalog:anime.autoClassifyCoverBadge')}
                        </span>
                      ) : null}
                      <span className="truncate max-w-md text-text-primary">{item.name}</span>
                      {item.proposed_series ? (
                        <span className="text-text-secondary">
                          {t('catalog:anime.autoClassifyProposedSeries', { series: item.proposed_series })}
                        </span>
                      ) : null}
                      {item.proposed_title ? (
                        <span className="text-text-tertiary">→ {item.proposed_title}</span>
                      ) : item.matched_title ? (
                        <span className="text-text-tertiary">→ {item.matched_title}</span>
                      ) : null}
                      {item.reason ? <span className="text-text-tertiary">({item.reason})</span> : null}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      ) : null}

      {rulesOpen ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col gap-3 p-4' })}>
          <div className="flex flex-wrap items-center gap-2">
            {activeKeywords.length === 0 ? (
              <span className="text-body-2-regular text-text-secondary">{t('catalog:anime.rulesEmpty')}</span>
            ) : activeKeywords.map((word) => (
              <span
                key={word}
                className="inline-flex items-center gap-1.5 rounded-full border border-border-button-default bg-background-secondary-default px-3 py-1 text-body-2-medium text-text-primary"
              >
                <span>{word}</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="xs"
                  aria-label={t('catalog:anime.rulesRemove', { keyword: word })}
                  onClick={() => removeKeyword(word)}
                >
                  ×
                </Button>
              </span>
            ))}
          </div>
          <form onSubmit={addKeyword} className="flex flex-wrap items-center gap-2">
            <Input
              className="min-w-56 flex-1"
              placeholder={t('catalog:anime.rulesPlaceholder')}
              value={newKeyword}
              onChange={setNewKeyword}
            />
            <Button type="submit" variant="secondary" size="small">{t('catalog:anime.rulesAdd')}</Button>
            <Button
              type="button"
              variant="secondary"
              size="small"
              onClick={() => setDraftKeywords([...DEFAULT_KEYWORDS])}
            >
              {t('catalog:anime.rulesReset')}
            </Button>
            <Button
              type="button"
              variant="primary"
              size="small"
              disabled={draftKeywords === null || saveRules.isPending}
              onClick={() => saveRules.mutate(activeKeywords)}
            >
              {t('catalog:anime.rulesSave')}
            </Button>
            {savedNotice ? (
              <span className="text-body-2-regular text-text-secondary">{t('catalog:anime.rulesSaved')}</span>
            ) : null}
          </form>
        </div>
      ) : null}
    </div>
  );
}

/** `/anime?tab=...` 分区正文；馆藏视图直接复用 `/?anime=1` 主目录网格。 */
export function AnimePage({ navigate }: { navigate(path: string): void }) {
  useSyncExternalStore(peachHistory.listen, navSeq);
  const tab = animeTab(location.pathname, location.search);
  const mode = animeMode(location.search);

  useEffect(() => {
    if (location.pathname === '/anime' && new URLSearchParams(location.search).get('tab') === 'library') {
      navigate(animeLibraryPath(mode));
    }
  }, [mode, navigate, tab]);

  const seriesQuery = useQuery({
    queryKey: ['anime-series', mode],
    queryFn: ({ signal }) =>
      apiGet<AnimeSeriesResponse>(`/api/anime/series?mode=${encodeURIComponent(mode)}`, signal),
    enabled: tab === 'series',
  });
  const [selectMode, setSelectMode] = useState(false);
  const seriesItems = seriesQuery.data?.items ?? [];
  const rosterItems: IndexPerson[] = seriesItems.map((series) => ({
    entity_id: series.id,
    entity_kind: 'series',
    k: series.name,
    n: series.count,
  }));
  const roster = useRosterSelection(selectMode && tab === 'series', rosterItems);

  if (tab === 'wants') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <AnimeWants mode={mode} />
      </div>
    );
  }
  if (tab === 'releases') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <AnimeReleases mode={mode} />
      </div>
    );
  }
  if (tab === 'discover') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <AnimeDiscover mode={mode} />
      </div>
    );
  }
  if (tab === 'online') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <AnimeOnlineCatalog mode={mode} />
      </div>
    );
  }

  const configured = seriesQuery.data?.configured;

  return (
    <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
      {configured !== false ? (
        <div className="flex flex-wrap items-center justify-end gap-2" data-anime-series-actions="">
          <NewCatalogProfile kind="series" onCreated={(target) => navigate(`/series/${target.id}`)} />
          <Button
            variant={selectMode ? 'primary' : 'ghost'}
            leadingIcon={spriteGlyph('pencil')}
            aria-pressed={selectMode}
            disabled={seriesItems.length === 0}
            onClick={() => setSelectMode((current) => !current)}
          >
            <span data-copy-key="catalog.membership.manage">{t('catalog:membership.manage')}</span>
          </Button>
        </div>
      ) : null}
      {configured === false ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-3 p-6' })}>
          <div className="flex items-center gap-2 text-title-3-medium text-text-primary">
            <Icon name="sparkles" />
            <span>{t('catalog:anime.noLibraryTitle')}</span>
          </div>
          <p className="max-w-160 text-body-2-regular text-text-secondary">
            {t('catalog:anime.noLibraryDescription')}
          </p>
          <LinkButton variant="primary" href="/settings/library" onClick={(event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
            event.preventDefault();
            navigate('/settings/library');
          }}>
            {t('catalog:anime.openSettings')}
          </LinkButton>
        </div>
      ) : seriesQuery.isLoading ? (
        <div className="inline-grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className={cardClass({ variant: 'raised', padding: 'none', className: 'aspect-card-cover animate-pulse' })} />
          ))}
        </div>
      ) : seriesItems.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:anime.noSeriesTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:anime.noSeriesDescription')}</p>
        </div>
      ) : (
        <div className="inline-grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
          {seriesItems.map((series) => {
            const picked = selectMode && !!roster.picks?.picked.has(series.id);
            return (
              <a
                key={series.id}
                href={`/series/${series.id}`}
                aria-pressed={selectMode ? picked : undefined}
                data-selected={picked ? '' : undefined}
                onClick={(event) => {
                  if (selectMode) {
                    event.preventDefault();
                    roster.picks?.toggle(series.id);
                    return;
                  }
                  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
                  event.preventDefault();
                  navigate(`/series/${series.id}`);
                }}
                className={cardClass({
                  variant: 'raised',
                  padding: 'none',
                  className: `group flex flex-col overflow-hidden transition ${
                    picked ? 'border-accent-500 ring-2 ring-accent-500/40' : 'hover:border-accent-500'
                  }`,
                })}
              >
                <div className="relative aspect-card-cover w-full overflow-hidden bg-background-secondary-default">
                  {selectMode ? (
                    <span
                      aria-hidden
                      className={`absolute top-2 left-2 z-10 flex size-6 items-center justify-center rounded-full border text-caption-1-medium transition ${
                        picked
                          ? 'border-accent-500 bg-accent-500 text-white'
                          : 'border-white/70 bg-black/50 text-transparent'
                      }`}
                    >
                      ✓
                    </span>
                  ) : null}
                  {series.cover_url ? (
                    <img
                      src={series.cover_url}
                      alt=""
                      loading="lazy"
                      className="size-full object-cover transition group-hover:scale-105"
                    />
                  ) : series.cover_asset_id && (series.has_local_poster || series.has_thumb) ? (
                    <img
                      src={series.has_local_poster ? `/poster?id=${series.cover_asset_id}&c=4` : `/thumb?id=${series.cover_asset_id}`}
                      alt=""
                      loading="lazy"
                      className="size-full object-cover transition group-hover:scale-105"
                    />
                  ) : (
                    <div className="flex size-full items-center justify-center text-text-tertiary">
                      <Icon name="sparkles" />
                    </div>
                  )}
                </div>
                <div className="flex flex-col gap-1 p-3">
                  <div className="truncate text-body-2-medium text-text-primary">{series.name}</div>
                  <div className="text-body-2-regular text-text-secondary">
                    {t('catalog:anime.episodeCount', { count: series.count })}
                  </div>
                </div>
              </a>
            );
          })}
        </div>
      )}
      <RosterDock
        kind="series"
        hiddenView={false}
        selection={roster}
        total={rosterItems.length}
        visible={selectMode}
        exit={() => setSelectMode(false)}
        membershipKind="series"
      />
    </div>
  );
}
