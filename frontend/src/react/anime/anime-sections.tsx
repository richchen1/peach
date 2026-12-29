import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';
import { apiGet, apiSend } from '../../api';
import { t } from '../../i18n';
import { cardClass } from '../components/card';
import { Icon } from '../settings-panel/icon';
import { AnimeDetailDialog } from './anime-detail-dialog';

export interface AnimeSubject {
  id: number;
  source?: string;
  title: string;
  original_title?: string;
  air_date?: string;
  score?: number | null;
  votes?: number | null;
  rank?: number | null;
  episodes?: number | null;
  cover_url?: string;
  summary?: string;
  tags?: string[];
  url?: string;
  hanime1_url?: string;
  wanted?: boolean;
  added_at?: string;
}

interface AnimeWantsResponse {
  items: AnimeSubject[];
  total: number;
}

interface AnimeCalendarDay {
  id: number;
  en: string;
  cn: string;
  ja: string;
  items: AnimeSubject[];
}

interface AnimeCalendarResponse {
  source: string;
  days: AnimeCalendarDay[];
  error?: string;
}

interface AnimeSearchResponse {
  source: string;
  sources?: string[];
  warnings?: string[];
  sort?: string;
  total: number;
  page?: number;
  limit?: number;
  items: AnimeSubject[];
  error?: string;
}

export type AnimeMode = 'anime' | 'hentai';
export type AnimeCatalogSource = 'bangumi' | 'anilist' | 'jikan' | 'all';

function defaultCatalogSource(mode: AnimeMode): AnimeCatalogSource {
  return mode === 'hentai' ? 'anilist' : 'bangumi';
}

function subjectKey(item: Pick<AnimeSubject, 'id' | 'source'>): string {
  return `${item.source ?? 'bangumi'}:${item.id}`;
}

function sourceLinkLabel(source?: string): string {
  if (source === 'jikan') return 'MAL ↗';
  if (source === 'anilist') return 'AniList ↗';
  return 'Bangumi ↗';
}

const ANIME_WANTS_KEY = ['anime-wants'] as const;

function useAnimeWantActions(mode: AnimeMode = 'anime') {
  const queryClient = useQueryClient();
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: [...ANIME_WANTS_KEY, mode] });
    void queryClient.invalidateQueries({ queryKey: ['anime-calendar', mode] });
    void queryClient.invalidateQueries({ queryKey: ['anime-discover', mode] });
    void queryClient.invalidateQueries({ queryKey: ['anime-online', mode] });
  };
  const add = useMutation({
    mutationFn: (subject: AnimeSubject) =>
      apiSend<AnimeWantsResponse>('/api/anime/wants', { action: 'add', mode, ...subject }, 'POST'),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: ({ id, source }: { id: number; source?: string }) =>
      apiSend<AnimeWantsResponse>('/api/anime/wants', { action: 'remove', mode, id, source }, 'POST'),
    onSuccess: invalidate,
  });
  const clear = useMutation({
    mutationFn: () =>
      apiSend<AnimeWantsResponse>('/api/anime/wants', { action: 'clear', mode }, 'POST'),
    onSuccess: invalidate,
  });
  return { add, remove, clear };
}

function SubjectCard({
  item,
  inWantList = false,
  busy = false,
  onToggleWant,
  onOpenDetail,
}: {
  item: AnimeSubject;
  inWantList?: boolean;
  busy?: boolean;
  onToggleWant(): void;
  onOpenDetail(item: AnimeSubject): void;
}) {
  const wanted = inWantList || !!item.wanted;
  return (
    <article
      className={cardClass({
        variant: 'raised',
        padding: 'none',
        className: 'group flex h-full flex-col overflow-hidden transition hover:border-accent-500',
      })}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={() => onOpenDetail(item)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            onOpenDetail(item);
          }
        }}
        className="relative aspect-avatar-choice w-full cursor-pointer overflow-hidden bg-background-secondary-default"
      >
        {item.cover_url ? (
          <img
            src={item.cover_url}
            alt={item.title}
            loading="lazy"
            referrerPolicy="no-referrer"
            className="size-full object-cover transition group-hover:scale-105"
          />
        ) : (
          <div className="flex size-full items-center justify-center text-text-tertiary">
            <Icon name="sparkles" />
          </div>
        )}
        {typeof item.score === 'number' && item.score > 0 ? (
          <span className="absolute top-2 left-2 rounded-full bg-black/70 px-2 py-0.5 text-caption-1-medium text-white backdrop-blur-sm">
            {item.score.toFixed(1)}
          </span>
        ) : null}
        {item.episodes ? (
          <span className="absolute right-2 bottom-2 rounded-full bg-black/70 px-2 py-0.5 text-caption-1-medium text-white backdrop-blur-sm">
            {t('catalog:anime.episodes', { count: item.episodes })}
          </span>
        ) : null}
      </div>
      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className="flex flex-col gap-0.5">
          <Button
            type="button"
            variant="ghost"
            size="xs"
            onClick={() => onOpenDetail(item)}
            title={item.title}
          >
            <span className="line-clamp-2 text-left">{item.title}</span>
          </Button>
          {item.original_title && item.original_title !== item.title ? (
            <div className="truncate text-caption-1-regular text-text-tertiary" title={item.original_title}>
              {item.original_title}
            </div>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-caption-1-regular text-text-secondary">
          {item.air_date ? <span>{item.air_date}</span> : null}
          {item.rank && item.rank > 0 ? <span>#{item.rank}</span> : null}
        </div>
        {item.tags && item.tags.length > 0 ? (
          <div className="flex flex-wrap gap-1">
            {item.tags.slice(0, 3).map(tag => (
              <span
                key={tag}
                className="rounded-md bg-background-secondary-default px-1.5 py-0.5 text-caption-2-regular text-text-secondary"
              >
                {tag}
              </span>
            ))}
          </div>
        ) : null}
        <div className="mt-auto flex flex-wrap items-center gap-2 pt-2">
          <Button
            size="small"
            variant="primary"
            onClick={() => onOpenDetail(item)}
          >
            {t('catalog:anime.findResources')}
          </Button>
          <Button
            size="small"
            variant="secondary"
            disabled={busy}
            onClick={onToggleWant}
          >
            {inWantList
              ? t('catalog:anime.removeWant')
              : wanted
              ? t('catalog:anime.wanted')
              : t('catalog:anime.addWant')}
          </Button>
          {item.hanime1_url ? (
            <a
              href={item.hanime1_url}
              target="_blank"
              rel="noreferrer"
              className="text-caption-1-medium text-text-secondary hover:text-text-primary"
            >
              {t('catalog:anime.openHanime')} ↗
            </a>
          ) : null}
          {item.url ? (
            <a
              href={item.url}
              target="_blank"
              rel="noreferrer"
              className="ml-auto text-caption-1-medium text-text-secondary hover:text-text-primary"
            >
              {sourceLinkLabel(item.source)}
            </a>
          ) : null}
        </div>
      </div>
    </article>
  );
}

function SubjectSkeleton({ count = 10 }: { count?: number }) {
  return (
    <div className="anime-subject-grid">
      {Array.from({ length: count }).map((_, index) => (
        <div
          key={index}
          className={cardClass({ variant: 'raised', padding: 'none', className: 'aspect-[3/4] animate-pulse' })}
        />
      ))}
    </div>
  );
}

function SourceBanner({ mode = 'anime', source }: { mode?: AnimeMode; source?: AnimeCatalogSource }) {
  const effectiveSource = source ?? defaultCatalogSource(mode);
  const noteKey =
    effectiveSource === 'all'
      ? mode === 'hentai'
        ? 'catalog:anime.allHentaiSourceNote'
        : 'catalog:anime.allAnimeSourceNote'
      : effectiveSource === 'jikan'
      ? 'catalog:anime.jikanSourceNote'
      : mode === 'hentai'
      ? 'catalog:anime.hentaiSourceNote'
      : 'catalog:anime.sourceNote';
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-caption-1-regular text-text-secondary">
      <span>{t(noteKey)}</span>
      <div className="flex items-center gap-3">
        {mode === 'hentai' ? (
          <a
            href="https://hanime1.me/search?genre=%E8%A3%8F%E7%95%AA"
            target="_blank"
            rel="noreferrer"
            className="text-caption-1-medium text-text-secondary hover:text-text-primary"
          >
            Hanime1 ↗
          </a>
        ) : null}
        {effectiveSource === 'jikan' || effectiveSource === 'all' ? (
          <a
            href={mode === 'hentai' ? 'https://myanimelist.net/anime/genre/12/Hentai' : 'https://myanimelist.net/anime.php'}
            target="_blank"
            rel="noreferrer"
            className="text-caption-1-medium text-text-secondary hover:text-text-primary"
          >
            {t('catalog:anime.openMal')} ↗
          </a>
        ) : null}
        {effectiveSource !== 'jikan' ? (
          <a
            href={mode === 'hentai' ? 'https://anilist.co/search/anime?genres=Hentai&isAdult=true' : 'https://bgm.tv/anime'}
            target="_blank"
            rel="noreferrer"
            className="text-caption-1-medium text-text-secondary hover:text-text-primary"
          >
            {mode === 'hentai' ? t('catalog:anime.openAniList') : t('catalog:anime.openSource')} ↗
          </a>
        ) : null}
      </div>
    </div>
  );
}

function CatalogSourceSwitcher({
  mode,
  source,
  onChange,
}: {
  mode: AnimeMode;
  source: AnimeCatalogSource;
  onChange(next: AnimeCatalogSource): void;
}) {
  const options: ReadonlyArray<readonly [AnimeCatalogSource, string]> =
    mode === 'hentai'
      ? [
          ['anilist', t('catalog:anime.catalogSourceAniList')],
          ['jikan', t('catalog:anime.catalogSourceJikan')],
          ['all', t('catalog:anime.catalogSourceAll')],
        ]
      : [
          ['bangumi', t('catalog:anime.catalogSourceBangumi')],
          ['jikan', t('catalog:anime.catalogSourceJikan')],
          ['all', t('catalog:anime.catalogSourceAll')],
        ];
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t('catalog:anime.catalogSourceLabel')}>
      <span className="text-caption-1-regular text-text-secondary">{t('catalog:anime.catalogSourceLabel')}</span>
      {options.map(([value, label]) => (
        <Button
          key={value}
          size="small"
          variant={source === value ? 'primary' : 'secondary'}
          onClick={() => onChange(value)}
        >
          {label}
        </Button>
      ))}
    </div>
  );
}

function ErrorBox({ message, onRetry }: { message: string; onRetry(): void }) {
  return (
    <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-3 p-5' })}>
      <div className="text-body-2-regular text-text-secondary">
        {t('catalog:anime.fetchError', { error: message })}
      </div>
      <Button size="small" variant="secondary" onClick={onRetry}>
        {t('catalog:anime.retry')}
      </Button>
    </div>
  );
}

export function AnimeWants({ mode = 'anime' }: { mode?: AnimeMode }) {
  const [selected, setSelected] = useState<AnimeSubject | null>(null);
  const wants = useQuery({
    queryKey: [...ANIME_WANTS_KEY, mode],
    queryFn: ({ signal }) => apiGet<AnimeWantsResponse>(`/api/anime/wants?mode=${encodeURIComponent(mode)}`, signal),
  });
  const actions = useAnimeWantActions(mode);
  const items = wants.data?.items ?? [];

  if (wants.isLoading) return <SubjectSkeleton count={6} />;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-body-2-regular text-text-secondary">
          {items.length} / {t('catalog:anime.wants')}
        </span>
        {items.length > 0 ? (
          <Button
            size="small"
            variant="secondary"
            disabled={actions.clear.isPending}
            onClick={() => actions.clear.mutate()}
          >
            {t('catalog:anime.clearWants')}
          </Button>
        ) : null}
      </div>
      {items.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:anime.noWantsTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:anime.noWantsDescription')}</p>
        </div>
      ) : (
        <div className="anime-subject-grid">
          {items.map(item => (
            <SubjectCard
              key={subjectKey(item)}
              item={item}
              inWantList
              busy={actions.remove.isPending}
              onToggleWant={() => actions.remove.mutate({ id: item.id, source: item.source })}
              onOpenDetail={setSelected}
            />
          ))}
        </div>
      )}
      <AnimeDetailDialog
        subject={selected}
        mode={mode}
        wanted={Boolean(selected && items.some(item => subjectKey(item) === subjectKey(selected)))}
        busy={actions.add.isPending || actions.remove.isPending}
        onToggleWant={(subject) =>
          items.some(item => subjectKey(item) === subjectKey(subject))
            ? actions.remove.mutate({ id: subject.id, source: subject.source })
            : actions.add.mutate(subject)
        }
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

export function AnimeReleases({ mode = 'anime' }: { mode?: AnimeMode }) {
  const [dayFilter, setDayFilter] = useState<number>(0);
  const [selected, setSelected] = useState<AnimeSubject | null>(null);
  const calendar = useQuery({
    queryKey: ['anime-calendar', mode],
    queryFn: ({ signal }) => apiGet<AnimeCalendarResponse>(`/api/anime/calendar?mode=${encodeURIComponent(mode)}`, signal),
    staleTime: 5 * 60_000,
  });
  const actions = useAnimeWantActions(mode);

  if (calendar.isLoading) return <SubjectSkeleton count={10} />;
  if (calendar.data?.error) {
    return <ErrorBox message={calendar.data.error} onRetry={() => void calendar.refetch()} />;
  }

  const days = calendar.data?.days ?? [];
  const visibleDays = dayFilter === 0 ? days : days.filter(day => day.id === dayFilter);
  const busy = actions.add.isPending || actions.remove.isPending;
  const activeSelected = selected
    ? days.flatMap(day => day.items).find(item => subjectKey(item) === subjectKey(selected)) ?? selected
    : null;

  return (
    <div className="flex flex-col gap-5">
      <SourceBanner mode={mode} />
      {days.length > 1 ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="small"
            variant={dayFilter === 0 ? 'primary' : 'secondary'}
            onClick={() => setDayFilter(0)}
          >
            {t('catalog:anime.weekdayAll')}
          </Button>
          {days.map(day => (
            <Button
              key={day.id}
              size="small"
              variant={dayFilter === day.id ? 'primary' : 'secondary'}
              onClick={() => setDayFilter(day.id)}
            >
              {day.cn || day.en}
            </Button>
          ))}
        </div>
      ) : null}

      {visibleDays.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'p-6 text-body-2-regular text-text-secondary' })}>
          {t('catalog:anime.calendarEmpty')}
        </div>
      ) : (
        visibleDays.map(day => (
          <section key={day.id} className="flex flex-col gap-3">
            <h3 className="text-title-3-medium text-text-primary">
              {day.cn || day.en}
              <span className="ml-2 text-body-2-regular text-text-tertiary">{day.items.length}</span>
            </h3>
            <div className="anime-subject-grid">
              {day.items.map(item => (
                <SubjectCard
                  key={subjectKey(item)}
                  item={item}
                  busy={busy}
                  onToggleWant={() =>
                    item.wanted ? actions.remove.mutate({ id: item.id, source: item.source }) : actions.add.mutate(item)
                  }
                  onOpenDetail={setSelected}
                />
              ))}
            </div>
          </section>
        ))
      )}
      <AnimeDetailDialog
        subject={activeSelected}
        mode={mode}
        wanted={Boolean(activeSelected?.wanted)}
        busy={busy}
        onToggleWant={(subject) =>
          subject.wanted ? actions.remove.mutate({ id: subject.id, source: subject.source }) : actions.add.mutate(subject)
        }
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

export function AnimeDiscover({ mode = 'anime' }: { mode?: AnimeMode }) {
  const [source, setSource] = useState<AnimeCatalogSource>(() => defaultCatalogSource(mode));
  const [sort, setSort] = useState<'heat' | 'date' | 'score' | 'rank' | 'random'>('heat');
  const [release, setRelease] = useState<'all' | 'released' | 'upcoming'>('all');
  const [input, setInput] = useState('');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [randomSeed, setRandomSeed] = useState<number>(() => Date.now());
  const [selected, setSelected] = useState<AnimeSubject | null>(null);
  const limit = 25;

  useEffect(() => {
    setSource(defaultCatalogSource(mode));
    setPage(1);
  }, [mode]);

  const query = useQuery({
    queryKey: ['anime-discover', mode, source, sort, release, keyword, page, sort === 'random' ? randomSeed : 0],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({
        mode,
        source,
        sort,
        release: sort === 'date' ? release : 'all',
        q: keyword,
        page: String(page),
        limit: String(limit),
      });
      if (sort === 'random') {
        params.set('seed', String(randomSeed));
      }
      return apiGet<AnimeSearchResponse>(`/api/anime/discover?${params.toString()}`, signal);
    },
    staleTime: sort === 'random' ? 0 : 2 * 60_000,
  });
  const actions = useAnimeWantActions(mode);
  const busy = actions.add.isPending || actions.remove.isPending;
  const items = query.data?.items ?? [];
  const total = query.data?.total ?? 0;
  const hasNext = sort === 'random' ? items.length > 0 : page * limit < total;
  const activeSelected = selected
    ? items.find(item => subjectKey(item) === subjectKey(selected)) ?? selected
    : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setKeyword(input.trim());
  };

  return (
    <div className="flex flex-col gap-4">
      <SourceBanner mode={mode} source={source} />
      <CatalogSourceSwitcher
        mode={mode}
        source={source}
        onChange={(next) => {
          setSource(next);
          setPage(1);
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {([
            ['heat', t('catalog:anime.sortHeat')],
            ['date', t('catalog:anime.sortDate')],
            ['score', t('catalog:anime.sortScore')],
            ['rank', t('catalog:anime.sortRank')],
            ['random', t('catalog:anime.sortRandom')],
          ] as const).map(([value, label]) => (
            <Button
              key={value}
              size="small"
              variant={sort === value ? 'primary' : 'secondary'}
              onClick={() => {
                setSort(value);
                setPage(1);
                if (value === 'random') {
                  setRandomSeed(Date.now());
                }
              }}
            >
              {label}
            </Button>
          ))}
          {sort === 'random' ? (
            <Button
              size="small"
              variant="secondary"
              disabled={query.isFetching}
              onClick={() => {
                setPage(1);
                setRandomSeed(Date.now());
              }}
            >
              {t('catalog:anime.reshuffle')}
            </Button>
          ) : null}
        </div>
        <form onSubmit={submit} className="ml-auto flex min-w-64 flex-1 items-center gap-2 md:max-w-md">
          <Input
            className="flex-1"
            placeholder={t('catalog:anime.searchPlaceholder')}
            value={input}
            onChange={setInput}
          />
          <Button type="submit" size="small" variant="secondary">
            {t('catalog:anime.search')}
          </Button>
        </form>
      </div>

      {sort === 'date' ? (
        <div className="flex flex-wrap items-center gap-2">
          {([
            ['all', t('catalog:anime.releaseAll')],
            ['released', t('catalog:anime.releaseReleased')],
            ['upcoming', t('catalog:anime.releaseUpcoming')],
          ] as const).map(([value, label]) => (
            <Button
              key={value}
              size="small"
              variant={release === value ? 'primary' : 'secondary'}
              onClick={() => {
                setRelease(value);
                setPage(1);
              }}
            >
              {label}
            </Button>
          ))}
        </div>
      ) : null}

      {query.isLoading ? (
        <SubjectSkeleton count={10} />
      ) : query.data?.error ? (
        <ErrorBox message={query.data.error} onRetry={() => void query.refetch()} />
      ) : items.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:anime.noResultsTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:anime.noResultsDescription')}</p>
        </div>
      ) : (
        <>
          {query.data?.warnings?.length ? (
            <div className="text-caption-1-regular text-text-secondary">
              {t('catalog:anime.partialSourceWarning', { details: query.data.warnings.join(' · ') })}
            </div>
          ) : null}
          <div className="anime-subject-grid">
            {items.map(item => (
              <SubjectCard
                key={subjectKey(item)}
                item={item}
                busy={busy}
                onToggleWant={() =>
                  item.wanted ? actions.remove.mutate({ id: item.id, source: item.source }) : actions.add.mutate(item)
                }
                onOpenDetail={setSelected}
              />
            ))}
          </div>
          <div className="flex items-center justify-center gap-3 pt-2">
            <Button
              size="small"
              variant="secondary"
              disabled={page <= 1}
              onClick={() => setPage(current => Math.max(1, current - 1))}
            >
              {t('catalog:anime.prevPage')}
            </Button>
            <span className="text-body-2-regular text-text-secondary">
              {t('catalog:anime.pageLabel', { page, total })}
            </span>
            <Button
              size="small"
              variant="secondary"
              disabled={!hasNext}
              onClick={() => setPage(current => current + 1)}
            >
              {t('catalog:anime.nextPage')}
            </Button>
          </div>
        </>
      )}
      <AnimeDetailDialog
        subject={activeSelected}
        mode={mode}
        wanted={Boolean(activeSelected?.wanted)}
        busy={busy}
        onToggleWant={(subject) =>
          subject.wanted ? actions.remove.mutate({ id: subject.id, source: subject.source }) : actions.add.mutate(subject)
        }
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

export function AnimeOnlineCatalog({ mode = 'anime' }: { mode?: AnimeMode }) {
  const [source, setSource] = useState<AnimeCatalogSource>(() => defaultCatalogSource(mode));
  const [input, setInput] = useState('');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<AnimeSubject | null>(null);
  const limit = 20;

  useEffect(() => {
    setSource(defaultCatalogSource(mode));
    setPage(1);
  }, [mode]);

  const query = useQuery({
    queryKey: ['anime-online', mode, source, keyword, page],
    queryFn: ({ signal }) =>
      apiGet<AnimeSearchResponse>(
        `/api/anime/online?mode=${encodeURIComponent(mode)}&source=${encodeURIComponent(source)}&q=${encodeURIComponent(keyword)}&page=${page}&limit=${limit}`,
        signal,
      ),
    staleTime: 2 * 60_000,
  });
  const actions = useAnimeWantActions(mode);
  const busy = actions.add.isPending || actions.remove.isPending;
  const activeSelected = selected
    ? (query.data?.items ?? []).find(item => subjectKey(item) === subjectKey(selected)) ?? selected
    : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setKeyword(input.trim());
  };

  const total = query.data?.total ?? 0;
  const hasNext = page * limit < total;

  return (
    <div className="flex flex-col gap-4">
      <SourceBanner mode={mode} source={source} />
      <CatalogSourceSwitcher
        mode={mode}
        source={source}
        onChange={(next) => {
          setSource(next);
          setPage(1);
        }}
      />
      <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
        <Input
          className="min-w-64 flex-1 md:max-w-lg"
          placeholder={t('catalog:anime.searchPlaceholder')}
          value={input}
          onChange={setInput}
        />
        <Button type="submit" size="small" variant="primary">
          {t('catalog:anime.search')}
        </Button>
        {total > 0 ? (
          <span className="ml-auto text-body-2-regular text-text-secondary">
            {t('catalog:anime.pageLabel', { page, total })}
          </span>
        ) : null}
      </form>

      {query.isLoading ? (
        <SubjectSkeleton count={10} />
      ) : query.data?.error ? (
        <ErrorBox message={query.data.error} onRetry={() => void query.refetch()} />
      ) : (query.data?.items ?? []).length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:anime.noResultsTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:anime.noResultsDescription')}</p>
        </div>
      ) : (
        <>
          {query.data?.warnings?.length ? (
            <div className="text-caption-1-regular text-text-secondary">
              {t('catalog:anime.partialSourceWarning', { details: query.data.warnings.join(' · ') })}
            </div>
          ) : null}
          <div className="anime-subject-grid">
            {query.data!.items.map(item => (
              <SubjectCard
                key={subjectKey(item)}
                item={item}
                busy={busy}
                onToggleWant={() =>
                  item.wanted ? actions.remove.mutate({ id: item.id, source: item.source }) : actions.add.mutate(item)
                }
                onOpenDetail={setSelected}
              />
            ))}
          </div>
          <div className="flex items-center justify-center gap-3 pt-2">
            <Button
              size="small"
              variant="secondary"
              disabled={page <= 1}
              onClick={() => setPage(current => Math.max(1, current - 1))}
            >
              {t('catalog:anime.prevPage')}
            </Button>
            <span className="text-body-2-regular text-text-secondary">
              {t('catalog:anime.pageLabel', { page, total })}
            </span>
            <Button
              size="small"
              variant="secondary"
              disabled={!hasNext}
              onClick={() => setPage(current => current + 1)}
            >
              {t('catalog:anime.nextPage')}
            </Button>
          </div>
        </>
      )}
      <AnimeDetailDialog
        subject={activeSelected}
        mode={mode}
        wanted={Boolean(activeSelected?.wanted)}
        busy={busy}
        onToggleWant={(subject) =>
          subject.wanted ? actions.remove.mutate({ id: subject.id, source: subject.source }) : actions.add.mutate(subject)
        }
        onClose={() => setSelected(null)}
      />
    </div>
  );
}
