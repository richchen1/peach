import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';
import { apiGet, apiSend } from '../../api';
import { t } from '../../i18n';
import { cardClass } from '../components/card';
import { Icon } from '../settings-panel/icon';
import { AnimeDetailDialog } from '../anime/anime-detail-dialog';

export interface MovieSubject {
  id: number;
  source?: string;
  title: string;
  original_title?: string;
  air_date?: string;
  score?: number | null;
  votes?: number | null;
  cover_url?: string;
  summary?: string;
  url?: string;
  wanted?: boolean;
  added_at?: string;
}

interface MovieWantsResponse {
  items: MovieSubject[];
  total: number;
}

interface MovieReleaseGroup {
  id: string;
  title: string;
  items: MovieSubject[];
}

interface MovieReleasesResponse {
  source: string;
  configured?: boolean;
  groups: MovieReleaseGroup[];
  error_code?: string;
  error?: string;
}

interface MovieSearchResponse {
  source: string;
  configured?: boolean;
  sort?: string;
  total: number;
  page?: number;
  limit?: number;
  items: MovieSubject[];
  error_code?: string;
  error?: string;
}

function useMovieWantActions() {
  const queryClient = useQueryClient();
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['movie-wants'] });
    void queryClient.invalidateQueries({ queryKey: ['movie-releases'] });
    void queryClient.invalidateQueries({ queryKey: ['movie-discover'] });
    void queryClient.invalidateQueries({ queryKey: ['movie-online'] });
  };
  const add = useMutation({
    mutationFn: (subject: MovieSubject) =>
      apiSend<MovieWantsResponse>('/api/movie/wants', { action: 'add', ...subject }, 'POST'),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: (id: number) =>
      apiSend<MovieWantsResponse>('/api/movie/wants', { action: 'remove', id }, 'POST'),
    onSuccess: invalidate,
  });
  const clear = useMutation({
    mutationFn: () =>
      apiSend<MovieWantsResponse>('/api/movie/wants', { action: 'clear' }, 'POST'),
    onSuccess: invalidate,
  });
  return { add, remove, clear };
}

function MovieCard({
  item,
  inWantList = false,
  busy = false,
  onToggleWant,
  onOpenDetail,
}: {
  item: MovieSubject;
  inWantList?: boolean;
  busy?: boolean;
  onToggleWant(): void;
  onOpenDetail(item: MovieSubject): void;
}) {
  const wanted = inWantList || !!item.wanted;
  const searchUrl = `https://www.themoviedb.org/search?query=${encodeURIComponent(item.original_title || item.title)}`;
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
            <Icon name="film" />
          </div>
        )}
        {typeof item.score === 'number' && item.score > 0 ? (
          <span className="absolute top-2 left-2 rounded-full bg-black/70 px-2 py-0.5 text-caption-1-medium text-white backdrop-blur-sm">
            {item.score.toFixed(1)}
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
        {item.air_date ? (
          <div className="text-caption-1-regular text-text-secondary">{item.air_date}</div>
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
              ? t('catalog:movie.removeWant')
              : wanted
              ? t('catalog:movie.wanted')
              : t('catalog:movie.addWant')}
          </Button>
          <a
            href={item.url || searchUrl}
            target="_blank"
            rel="noreferrer"
            className="ml-auto text-caption-1-medium text-text-secondary hover:text-text-primary"
          >
            TMDB ↗
          </a>
        </div>
      </div>
    </article>
  );
}

function MovieSkeleton({ count = 10 }: { count?: number }) {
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

function SourceBanner() {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-caption-1-regular text-text-secondary">
      <span>{t('catalog:movie.sourceNote')}</span>
      <a
        href="https://www.themoviedb.org/movie"
        target="_blank"
        rel="noreferrer"
        className="text-caption-1-medium text-text-secondary hover:text-text-primary"
      >
        {t('catalog:movie.openSource')} ↗
      </a>
    </div>
  );
}

function TmdbMissingNotice({ onOpenConfig }: { onOpenConfig?(): void }) {
  return (
    <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-3 p-6' })}>
      <div className="text-title-3-medium text-text-primary">{t('catalog:movie.tmdbMissingTitle')}</div>
      <p className="max-w-160 text-body-2-regular text-text-secondary">
        {t('catalog:movie.tmdbMissingDescription')}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {onOpenConfig ? (
          <Button size="small" variant="primary" onClick={onOpenConfig}>
            {t('catalog:movie.openTmdbConfig')}
          </Button>
        ) : null}
        <a
          href="https://www.themoviedb.org/settings/api"
          target="_blank"
          rel="noreferrer"
          className="text-body-2-medium text-text-secondary hover:text-text-primary"
        >
          {t('catalog:movie.getTmdbKey')} ↗
        </a>
      </div>
    </div>
  );
}

function ErrorBox({ message, onRetry }: { message: string; onRetry(): void }) {
  return (
    <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-3 p-5' })}>
      <div className="text-body-2-regular text-text-secondary">
        {t('catalog:movie.fetchError', { error: message })}
      </div>
      <Button size="small" variant="secondary" onClick={onRetry}>
        {t('catalog:movie.retry')}
      </Button>
    </div>
  );
}

export function MovieWants() {
  const [selected, setSelected] = useState<MovieSubject | null>(null);
  const wants = useQuery({
    queryKey: ['movie-wants'],
    queryFn: ({ signal }) => apiGet<MovieWantsResponse>('/api/movie/wants', signal),
  });
  const actions = useMovieWantActions();
  const items = wants.data?.items ?? [];

  if (wants.isLoading) return <MovieSkeleton count={6} />;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-body-2-regular text-text-secondary">
          {items.length} / {t('catalog:movie.wants')}
        </span>
        {items.length > 0 ? (
          <Button
            size="small"
            variant="secondary"
            disabled={actions.clear.isPending}
            onClick={() => actions.clear.mutate()}
          >
            {t('catalog:movie.clearWants')}
          </Button>
        ) : null}
      </div>
      {items.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:movie.noWantsTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:movie.noWantsDescription')}</p>
        </div>
      ) : (
        <div className="anime-subject-grid">
          {items.map(item => (
            <MovieCard
              key={item.id}
              item={item}
              inWantList
              busy={actions.remove.isPending}
              onToggleWant={() => actions.remove.mutate(item.id)}
              onOpenDetail={setSelected}
            />
          ))}
        </div>
      )}
      <AnimeDetailDialog
        subject={selected}
        wanted={Boolean(selected && items.some(item => item.id === selected.id))}
        busy={actions.add.isPending || actions.remove.isPending}
        onToggleWant={(subject) =>
          items.some(item => item.id === subject.id)
            ? actions.remove.mutate(subject.id)
            : actions.add.mutate(subject)
        }
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

export function MovieReleases({ onOpenConfig }: { onOpenConfig?(): void }) {
  const [selected, setSelected] = useState<MovieSubject | null>(null);
  const releases = useQuery({
    queryKey: ['movie-releases'],
    queryFn: ({ signal }) => apiGet<MovieReleasesResponse>('/api/movie/releases', signal),
    staleTime: 5 * 60_000,
  });
  const actions = useMovieWantActions();

  if (releases.isLoading) return <MovieSkeleton count={10} />;
  if (releases.data?.configured === false || releases.data?.error_code === 'tmdb_key_missing') {
    return <TmdbMissingNotice onOpenConfig={onOpenConfig} />;
  }
  if (releases.data?.error) {
    return <ErrorBox message={releases.data.error} onRetry={() => void releases.refetch()} />;
  }

  const groups = releases.data?.groups ?? [];
  const busy = actions.add.isPending || actions.remove.isPending;
  const activeSelected = selected
    ? groups.flatMap(g => g.items).find(item => item.id === selected.id) ?? selected
    : null;

  return (
    <div className="flex flex-col gap-5">
      <SourceBanner />
      {groups.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'p-6 text-body-2-regular text-text-secondary' })}>
          {t('catalog:movie.releasesEmpty')}
        </div>
      ) : (
        groups.map(group => (
          <section key={group.id} className="flex flex-col gap-3">
            <h3 className="text-title-3-medium text-text-primary">
              {group.title}
              <span className="ml-2 text-body-2-regular text-text-tertiary">{group.items.length}</span>
            </h3>
            <div className="anime-subject-grid">
              {group.items.map(item => (
                <MovieCard
                  key={item.id}
                  item={item}
                  busy={busy}
                  onToggleWant={() => (item.wanted ? actions.remove.mutate(item.id) : actions.add.mutate(item))}
                  onOpenDetail={setSelected}
                />
              ))}
            </div>
          </section>
        ))
      )}
      <AnimeDetailDialog
        subject={activeSelected}
        wanted={Boolean(activeSelected?.wanted)}
        busy={busy}
        onToggleWant={(subject) => (subject.wanted ? actions.remove.mutate(subject.id) : actions.add.mutate(subject))}
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

export function MovieDiscover({ onOpenConfig }: { onOpenConfig?(): void }) {
  const [sort, setSort] = useState<'heat' | 'date' | 'score' | 'rank' | 'random'>('heat');
  const [release, setRelease] = useState<'all' | 'released' | 'upcoming'>('all');
  const [input, setInput] = useState('');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [randomSeed, setRandomSeed] = useState<number>(() => Date.now());
  const [selected, setSelected] = useState<MovieSubject | null>(null);
  const limit = 20;

  const query = useQuery({
    queryKey: ['movie-discover', sort, release, keyword, page, sort === 'random' ? randomSeed : 0],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({
        sort,
        release: sort === 'date' ? release : 'all',
        q: keyword,
        page: String(page),
      });
      if (sort === 'random') {
        params.set('seed', String(randomSeed));
      }
      return apiGet<MovieSearchResponse>(`/api/movie/discover?${params.toString()}`, signal);
    },
    staleTime: sort === 'random' ? 0 : 2 * 60_000,
  });
  const actions = useMovieWantActions();
  const busy = actions.add.isPending || actions.remove.isPending;
  const items = query.data?.items ?? [];
  const total = query.data?.total ?? 0;
  const hasNext = sort === 'random' ? items.length > 0 : page * limit < total;
  const activeSelected = selected
    ? items.find(item => item.id === selected.id) ?? selected
    : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setKeyword(input.trim());
  };

  if (query.data?.configured === false || query.data?.error_code === 'tmdb_key_missing') {
    return <TmdbMissingNotice onOpenConfig={onOpenConfig} />;
  }

  return (
    <div className="flex flex-col gap-4">
      <SourceBanner />
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {([
            ['heat', t('catalog:movie.sortHeat')],
            ['date', t('catalog:movie.sortDate')],
            ['score', t('catalog:movie.sortScore')],
            ['rank', t('catalog:movie.sortRank')],
            ['random', t('catalog:movie.sortRandom')],
          ] as const).map(([value, label]) => (
            <Button
              key={value}
              size="small"
              variant={sort === value ? 'primary' : 'secondary'}
              onClick={() => {
                setSort(value);
                setPage(1);
                if (value === 'random') setRandomSeed(Date.now());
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
              {t('catalog:movie.reshuffle')}
            </Button>
          ) : null}
        </div>
        <form onSubmit={submit} className="ml-auto flex min-w-64 flex-1 items-center gap-2 md:max-w-md">
          <Input
            className="flex-1"
            placeholder={t('catalog:movie.searchPlaceholder')}
            value={input}
            onChange={setInput}
          />
          <Button type="submit" size="small" variant="secondary">
            {t('catalog:movie.search')}
          </Button>
        </form>
      </div>

      {sort === 'date' ? (
        <div className="flex flex-wrap items-center gap-2">
          {([
            ['all', t('catalog:movie.releaseAll')],
            ['released', t('catalog:movie.releaseReleased')],
            ['upcoming', t('catalog:movie.releaseUpcoming')],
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
        <MovieSkeleton count={10} />
      ) : query.data?.error ? (
        <ErrorBox message={query.data.error} onRetry={() => void query.refetch()} />
      ) : items.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:movie.noResultsTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:movie.noResultsDescription')}</p>
        </div>
      ) : (
        <>
          <div className="anime-subject-grid">
            {items.map(item => (
              <MovieCard
                key={item.id}
                item={item}
                busy={busy}
                onToggleWant={() => (item.wanted ? actions.remove.mutate(item.id) : actions.add.mutate(item))}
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
              {t('catalog:movie.prevPage')}
            </Button>
            <span className="text-body-2-regular text-text-secondary">
              {t('catalog:movie.pageLabel', { page, total })}
            </span>
            <Button
              size="small"
              variant="secondary"
              disabled={!hasNext}
              onClick={() => setPage(current => current + 1)}
            >
              {t('catalog:movie.nextPage')}
            </Button>
          </div>
        </>
      )}
      <AnimeDetailDialog
        subject={activeSelected}
        wanted={Boolean(activeSelected?.wanted)}
        busy={busy}
        onToggleWant={(subject) => (subject.wanted ? actions.remove.mutate(subject.id) : actions.add.mutate(subject))}
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

export function MovieOnlineCatalog({ onOpenConfig }: { onOpenConfig?(): void }) {
  const [input, setInput] = useState('');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<MovieSubject | null>(null);
  const limit = 20;

  const query = useQuery({
    queryKey: ['movie-online', keyword, page],
    queryFn: ({ signal }) =>
      apiGet<MovieSearchResponse>(
        `/api/movie/online?q=${encodeURIComponent(keyword)}&page=${page}`,
        signal,
      ),
    staleTime: 2 * 60_000,
  });
  const actions = useMovieWantActions();
  const busy = actions.add.isPending || actions.remove.isPending;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setKeyword(input.trim());
  };

  if (query.data?.configured === false || query.data?.error_code === 'tmdb_key_missing') {
    return <TmdbMissingNotice onOpenConfig={onOpenConfig} />;
  }

  const items = query.data?.items ?? [];
  const total = query.data?.total ?? 0;
  const hasNext = page * limit < total;
  const activeSelected = selected
    ? items.find(item => item.id === selected.id) ?? selected
    : null;

  return (
    <div className="flex flex-col gap-4">
      <SourceBanner />
      <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
        <Input
          className="min-w-64 flex-1 md:max-w-lg"
          placeholder={t('catalog:movie.searchPlaceholder')}
          value={input}
          onChange={setInput}
        />
        <Button type="submit" size="small" variant="primary">
          {t('catalog:movie.search')}
        </Button>
        {total > 0 ? (
          <span className="ml-auto text-body-2-regular text-text-secondary">
            {t('catalog:movie.pageLabel', { page, total })}
          </span>
        ) : null}
      </form>

      {query.isLoading ? (
        <MovieSkeleton count={10} />
      ) : query.data?.error ? (
        <ErrorBox message={query.data.error} onRetry={() => void query.refetch()} />
      ) : items.length === 0 ? (
        <div className={cardClass({ variant: 'raised', className: 'flex flex-col items-start gap-2 p-6' })}>
          <div className="text-title-3-medium text-text-primary">{t('catalog:movie.noResultsTitle')}</div>
          <p className="text-body-2-regular text-text-secondary">{t('catalog:movie.noResultsDescription')}</p>
        </div>
      ) : (
        <>
          <div className="anime-subject-grid">
            {items.map(item => (
              <MovieCard
                key={item.id}
                item={item}
                busy={busy}
                onToggleWant={() => (item.wanted ? actions.remove.mutate(item.id) : actions.add.mutate(item))}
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
              {t('catalog:movie.prevPage')}
            </Button>
            <span className="text-body-2-regular text-text-secondary">
              {t('catalog:movie.pageLabel', { page, total })}
            </span>
            <Button
              size="small"
              variant="secondary"
              disabled={!hasNext}
              onClick={() => setPage(current => current + 1)}
            >
              {t('catalog:movie.nextPage')}
            </Button>
          </div>
        </>
      )}
      <AnimeDetailDialog
        subject={activeSelected}
        wanted={Boolean(activeSelected?.wanted)}
        busy={busy}
        onToggleWant={(subject) => (subject.wanted ? actions.remove.mutate(subject.id) : actions.add.mutate(subject))}
        onClose={() => setSelected(null)}
      />
    </div>
  );
}
