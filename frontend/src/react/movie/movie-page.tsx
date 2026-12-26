import { useEffect, useState, useSyncExternalStore, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { peachHistory } from '@peach/history';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';
import { apiGet, apiSend } from '../../api';
import { t } from '../../i18n';
import { cardClass } from '../components/card';
import { Icon } from '../settings-panel/icon';
import { MovieDiscover, MovieOnlineCatalog, MovieReleases, MovieWants } from './movie-sections';

export interface MovieSeriesItem {
  id: number;
  name: string;
  count: number;
  cover_asset_id: number | null;
  has_thumb: boolean;
  cover_url?: string;
  has_cover?: boolean;
  latest_added_at?: string | null;
}

export interface MovieSeriesResponse {
  configured: boolean;
  has_library?: boolean;
  keywords?: string[];
  tmdb_configured?: boolean;
  items: MovieSeriesItem[];
}

export interface MovieConfigResponse {
  configured: boolean;
  key_hint: string;
  keywords: string[];
}

const DEFAULT_MOVIE_KEYWORDS = [
  'movie', 'movies', 'film', '电影', '電影', '4k.remux', 'bluray.remux', // i18n-exempt: 默认电影路径匹配关键词
];

export type MovieTab = 'library' | 'series' | 'wants' | 'releases' | 'discover' | 'online';

const MOVIE_TABS: readonly { value: MovieTab; labelKey: string }[] = [
  { value: 'library', labelKey: 'catalog:movie.collection' },
  { value: 'series', labelKey: 'catalog:movie.series' },
  { value: 'wants', labelKey: 'catalog:movie.wants' },
  { value: 'releases', labelKey: 'catalog:movie.releases' },
  { value: 'discover', labelKey: 'catalog:movie.discover' },
  { value: 'online', labelKey: 'catalog:movie.online' },
];

export function movieTab(pathname: string, search: string): MovieTab {
  if (pathname === '/movie') {
    const raw = new URLSearchParams(search).get('tab');
    if (raw === 'library' || raw === 'series' || raw === 'wants' || raw === 'releases' || raw === 'discover' || raw === 'online') {
      return raw;
    }
    return 'series';
  }
  return 'library';
}

const navSeq = () => peachHistory.navigation.seq;

/** 电影专区常驻页头：在 `/?movie=1` 与 `/movie?tab=...` 之间共用，内建 TMDB API Key 与规则配置。 */
export function MoviePageHeader({
  navigate,
  onRulesSaved,
}: {
  navigate(path: string): void;
  onRulesSaved?: () => void;
}) {
  useSyncExternalStore(peachHistory.listen, navSeq);
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<MovieTab>(() => movieTab(location.pathname, location.search));
  const [configOpen, setConfigOpen] = useState(false);
  const [tmdbKeyInput, setTmdbKeyInput] = useState('');
  const [draftKeywords, setDraftKeywords] = useState<string[] | null>(null);
  const [newKeyword, setNewKeyword] = useState('');
  const [savedNotice, setSavedNotice] = useState(false);

  const currentTab = movieTab(location.pathname, location.search);
  useEffect(() => {
    setTab(currentTab);
  }, [currentTab]);

  useEffect(() => {
    const sync = () => setTab(movieTab(location.pathname, location.search));
    const openCfg = () => setConfigOpen(true);
    window.addEventListener('popstate', sync);
    window.addEventListener('peach:route', sync);
    window.addEventListener('peach:movie-open-config', openCfg);
    return () => {
      window.removeEventListener('popstate', sync);
      window.removeEventListener('peach:route', sync);
      window.removeEventListener('peach:movie-open-config', openCfg);
    };
  }, []);

  const configQuery = useQuery({
    queryKey: ['movie-config'],
    queryFn: ({ signal }) => apiGet<MovieConfigResponse>('/api/movie/config', signal),
  });

  const activeKeywords = draftKeywords ?? configQuery.data?.keywords ?? [];

  const saveConfig = useMutation({
    mutationFn: (payload: { tmdbApiKey?: string; keywords?: string[] }) =>
      apiSend<MovieConfigResponse>('/api/movie/config', payload, 'POST'),
    onSuccess: () => {
      setTmdbKeyInput('');
      setDraftKeywords(null);
      setSavedNotice(true);
      void queryClient.invalidateQueries({ queryKey: ['movie-config'] });
      void queryClient.invalidateQueries({ queryKey: ['movie-series'] });
      void queryClient.invalidateQueries({ queryKey: ['movie-releases'] });
      void queryClient.invalidateQueries({ queryKey: ['movie-discover'] });
      void queryClient.invalidateQueries({ queryKey: ['movie-online'] });
      onRulesSaved?.();
      window.setTimeout(() => setSavedNotice(false), 2500);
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

  const switchTab = (next: MovieTab) => {
    setTab(next);
    if (next === 'library') {
      navigate('/?movie=1');
      return;
    }
    navigate(`/movie?tab=${next}`);
  };

  const tmdbConfigured = Boolean(configQuery.data?.configured);

  return (
    <div className="flex w-full flex-col gap-4 px-4 pt-4 pb-2 md:px-6">
      <div className="flex min-w-0 flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h2 data-page-title="" className="text-display-4-medium text-text-primary max-board-narrow:text-title-1-medium">
              {t('catalog:movie.title')}
            </h2>
          </div>
          <div role="tablist" aria-label={t('catalog:movie.tabsLabel')} className="flex flex-wrap items-center gap-2">
            {MOVIE_TABS.map(item => (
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
            variant={tmdbConfigured ? 'secondary' : 'primary'}
            size="small"
            aria-expanded={configOpen}
            onClick={() => setConfigOpen(open => !open)}
          >
            {tmdbConfigured
              ? t('catalog:movie.rulesSummary', { count: (configQuery.data?.keywords ?? []).length })
              : t('catalog:movie.openTmdbConfig')}
          </Button>
        </div>
      </div>

      {configOpen ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col gap-4 p-4' })}>
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-body-2-medium text-text-primary">{t('catalog:movie.tmdbKeyLabel')}</span>
              {tmdbConfigured ? (
                <span className="text-caption-1-regular text-text-secondary">
                  {t('catalog:movie.tmdbKeyConfigured', { hint: configQuery.data?.key_hint || '' })}
                </span>
              ) : (
                <a
                  href="https://www.themoviedb.org/settings/api"
                  target="_blank"
                  rel="noreferrer"
                  className="text-caption-1-medium text-text-secondary hover:text-text-primary"
                >
                  {t('catalog:movie.getTmdbKey')} ↗
                </a>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                className="min-w-64 flex-1"
                placeholder={t('catalog:movie.tmdbKeyPlaceholder')}
                value={tmdbKeyInput}
                onChange={setTmdbKeyInput}
              />
              <Button
                size="small"
                variant="primary"
                disabled={!tmdbKeyInput.trim() || saveConfig.isPending}
                onClick={() => saveConfig.mutate({ tmdbApiKey: tmdbKeyInput.trim() })}
              >
                {t('catalog:movie.tmdbKeySave')}
              </Button>
              {tmdbConfigured ? (
                <Button
                  size="small"
                  variant="secondary"
                  disabled={saveConfig.isPending}
                  onClick={() => saveConfig.mutate({ tmdbApiKey: '' })}
                >
                  {t('catalog:movie.tmdbKeyClear')}
                </Button>
              ) : null}
            </div>
          </div>

          <div className="flex flex-col gap-2 border-t border-border-button-default pt-3">
            <span className="text-body-2-medium text-text-primary">{t('catalog:movie.rulesToggle')}</span>
            <div className="flex flex-wrap items-center gap-2">
              {activeKeywords.length === 0 ? (
                <span className="text-body-2-regular text-text-secondary">{t('catalog:movie.rulesEmpty')}</span>
              ) : activeKeywords.map(word => (
                <span
                  key={word}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border-button-default bg-background-secondary-default px-3 py-1 text-body-2-medium text-text-primary"
                >
                  <span>{word}</span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="xs"
                    aria-label={t('catalog:movie.rulesRemove', { keyword: word })}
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
                placeholder={t('catalog:movie.rulesPlaceholder')}
                value={newKeyword}
                onChange={setNewKeyword}
              />
              <Button type="submit" variant="secondary" size="small">{t('catalog:movie.rulesAdd')}</Button>
              <Button
                type="button"
                variant="secondary"
                size="small"
                onClick={() => setDraftKeywords([...DEFAULT_MOVIE_KEYWORDS])}
              >
                {t('catalog:movie.rulesReset')}
              </Button>
              <Button
                type="button"
                variant="primary"
                size="small"
                disabled={draftKeywords === null || saveConfig.isPending}
                onClick={() => saveConfig.mutate({ keywords: activeKeywords })}
              >
                {t('catalog:movie.rulesSave')}
              </Button>
              {savedNotice ? (
                <span className="text-body-2-regular text-text-secondary">{t('catalog:movie.rulesSaved')}</span>
              ) : null}
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** `/movie?tab=...` 分区正文；馆藏视图直接复用 `/?movie=1` 主目录网格。 */
export function MoviePage({ navigate }: { navigate(path: string): void }) {
  useSyncExternalStore(peachHistory.listen, navSeq);
  const tab = movieTab(location.pathname, location.search);

  useEffect(() => {
    if (location.pathname === '/movie' && new URLSearchParams(location.search).get('tab') === 'library') {
      navigate('/?movie=1');
    }
  }, [navigate, tab]);

  const seriesQuery = useQuery({
    queryKey: ['movie-series'],
    queryFn: ({ signal }) => apiGet<MovieSeriesResponse>('/api/movie/series', signal),
    enabled: tab === 'series',
  });

  const openConfig = () => {
    window.dispatchEvent(new CustomEvent('peach:movie-open-config'));
  };

  if (tab === 'wants') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <MovieWants />
      </div>
    );
  }
  if (tab === 'releases') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <MovieReleases onOpenConfig={openConfig} />
      </div>
    );
  }
  if (tab === 'discover') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <MovieDiscover onOpenConfig={openConfig} />
      </div>
    );
  }
  if (tab === 'online') {
    return (
      <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
        <MovieOnlineCatalog onOpenConfig={openConfig} />
      </div>
    );
  }

  const seriesItems = seriesQuery.data?.items ?? [];

  return (
    <div className="flex w-full flex-col gap-5 px-4 py-4 md:px-6">
      {seriesQuery.isLoading ? (
        <div className="inline-grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className={cardClass({ variant: 'raised', padding: 'none', className: 'aspect-card-cover animate-pulse' })} />
          ))}
        </div>
      ) : seriesItems.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:movie.noSeriesTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:movie.noSeriesDescription')}</p>
        </div>
      ) : (
        <div className="inline-grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
          {seriesItems.map((series) => (
            <a
              key={series.id}
              href={`/series/${series.id}`}
              onClick={(event) => {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
                event.preventDefault();
                navigate(`/series/${series.id}`);
              }}
              className={cardClass({
                variant: 'raised',
                padding: 'none',
                className: 'group flex flex-col overflow-hidden transition hover:border-accent-500',
              })}
            >
              <div className="relative aspect-card-cover w-full overflow-hidden bg-background-secondary-default">
                {series.cover_url ? (
                  <img
                    src={series.cover_url}
                    alt=""
                    loading="lazy"
                    className="size-full object-cover transition group-hover:scale-105"
                  />
                ) : series.cover_asset_id && series.has_thumb ? (
                  <img
                    src={`/thumb?id=${series.cover_asset_id}`}
                    alt=""
                    loading="lazy"
                    className="size-full object-cover transition group-hover:scale-105"
                  />
                ) : (
                  <div className="flex size-full items-center justify-center text-text-tertiary">
                    <Icon name="film" />
                  </div>
                )}
              </div>
              <div className="flex flex-col gap-1 p-3">
                <div className="truncate text-body-2-medium text-text-primary">{series.name}</div>
                <div className="text-body-2-regular text-text-secondary">
                  {t('catalog:movie.itemCount', { count: series.count })}
                </div>
              </div>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}
