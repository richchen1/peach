import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';

import { Button } from '@/components/base/buttons/button';
import { Checkbox } from '@/components/base/checkbox/checkbox';
import { Input } from '@/components/base/input/input';
import { Select, SelectItem } from '@/components/base/select/select';
import { apiGet, apiSend, errorMessage } from '../../api';
import { t } from '../../i18n';
import type { DownloadProviderKey, DownloadsSnapshot, DownloadSubmitResult } from '../bundle';
import { DOWNLOADS_KEY, DOWNLOADS_URL, downloadsInterval, failureText } from '../activity/downloads-panel';
import { ImageWithFallback } from '../components/image-with-fallback';
import { ModalFrame, ModalHeader } from '../components/modal-frame';
import { Note } from '../components/note';
import { QueryErrorNote } from '../components/query-error-note';
import { SourceLabel } from '../components/source-label';
import { ErrorText, FieldLabel, Help } from '../settings/section';
import { busyProps, useAction } from '../settings/use-action';
import type { AnimeMode, AnimeSubject } from './anime-sections';

export interface AnimeResourceItem {
  id: string;
  title: string;
  magnet: string;
  torrent_url: string;
  info_hash?: string;
  size_text?: string;
  seeders?: number | null;
  published_at?: string;
  source: 'mikan' | 'dmhy' | 'nyaa' | 'sukebei' | 'indexer' | string;
  source_label?: string;
  source_url?: string;
  chinese?: boolean;
  collection?: boolean;
}

interface AnimeResourcesResponse {
  query: string;
  sources: string[];
  indexers_configured?: number;
  items: AnimeResourceItem[];
  warnings: string[];
}

type ResourceSource = 'all' | 'mikan' | 'dmhy' | 'nyaa' | 'sukebei' | 'indexer';

const SOURCE_LABELS: Record<string, string> = {
  mikan: 'Mikan',
  dmhy: 'DMHY',
  nyaa: 'Nyaa',
  sukebei: 'Sukebei',
  indexer: 'Indexer',
};

export function buildAnimeDownloadTitle(subject: AnimeSubject): string {
  const title = subject.title.trim();
  const original = subject.original_title?.trim() ?? '';
  if (subject.source === 'bangumi' && original && original !== title) {
    return `${title} / ${original}`;
  }
  return subject.title;
}

const RECEIPTS: Partial<Record<DownloadSubmitResult['outcome'], string>> = {
  submitted: t('manage:cloudDownloadDialog.submitted'),
  adopted: t('manage:cloudDownloadDialog.adopted'),
  adopted_remote: t('manage:cloudDownloadDialog.adoptedRemote'),
  deferred: t('manage:cloudDownloadDialog.deferred'),
};

export function AnimeDetailDialog({
  subject,
  mode,
  wanted,
  busy = false,
  onToggleWant,
  onClose,
}: {
  subject: AnimeSubject | null;
  mode?: AnimeMode;
  wanted: boolean;
  busy?: boolean;
  onToggleWant(subject: AnimeSubject): void;
  onClose(): void;
}) {
  return (
    <ModalFrame
      isOpen={Boolean(subject)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      width="form"
    >
      {subject ? (
        <AnimeDownloadBody
          key={`${subject.source ?? 'bangumi'}:${subject.id}`}
          subject={subject}
          mode={mode}
          wanted={wanted}
          busy={busy}
          onToggleWant={onToggleWant}
          onClose={onClose}
        />
      ) : null}
    </ModalFrame>
  );
}

function AnimeDownloadBody({
  subject,
  mode,
  wanted,
  busy,
  onToggleWant,
  onClose,
}: {
  subject: AnimeSubject;
  mode?: AnimeMode;
  wanted: boolean;
  busy: boolean;
  onToggleWant(subject: AnimeSubject): void;
  onClose(): void;
}) {
  const downloads = useQuery({
    queryKey: DOWNLOADS_KEY,
    queryFn: ({ signal }) => apiGet<DownloadsSnapshot>(`${DOWNLOADS_URL}?limit=50`, signal),
    refetchInterval: downloadsInterval,
  });

  const header = (
    <ModalHeader
      title={t('manage:resourceSearch.searchTorrents')}
      closeLabel={t('manage:cloudDownloadDialog.closePanel')}
      onClose={onClose}
    />
  );

  if (downloads.data) {
    return (
      <AnimeSubmitForm
        header={header}
        snapshot={downloads.data}
        subject={subject}
        mode={mode}
        wanted={wanted}
        wantBusy={busy}
        onToggleWant={onToggleWant}
        onClose={onClose}
      />
    );
  }

  return (
    <div className="flex min-h-0 flex-col">
      {header}
      <div data-modal-body="" data-modal-content="" className="flex flex-col gap-4 overflow-y-auto">
        {downloads.error ? (
          <QueryErrorNote titleKey="manage:cloudDownloadDialog.settingsLoadFailed" query={downloads} />
        ) : null}
      </div>
    </div>
  );
}

function AnimeSubmitForm({
  header,
  snapshot,
  subject,
  mode,
  wanted,
  wantBusy,
  onToggleWant,
  onClose,
}: {
  header: React.ReactNode;
  snapshot: DownloadsSnapshot;
  subject: AnimeSubject;
  mode?: AnimeMode;
  wanted: boolean;
  wantBusy: boolean;
  onToggleWant(subject: AnimeSubject): void;
  onClose(): void;
}) {
  const client = useQueryClient();
  const configured = snapshot.providers.filter((row) => row.configured);
  const first = configured[0];

  const [provider, setProvider] = useState<DownloadProviderKey | ''>(first?.key || '');
  const [target, setTarget] = useState(first?.target || '');
  const [magnet, setMagnet] = useState('');
  const [selectedItems, setSelectedItems] = useState<{ id: string; uri: string; name: string }[]>([]);
  const [input, setInput] = useState(subject.title);
  const [keyword, setKeyword] = useState(subject.title);
  const [source, setSource] = useState<ResourceSource>('all');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [failure, setFailure] = useState('');
  const [progress, setProgress] = useState('');
  const [successText, setSuccessText] = useState('');

  const usable = snapshot.available && configured.some(row => row.key === provider);
  const action = useAction();
  const magnetInput = useRef<HTMLInputElement>(null);
  const downloadForm = useId();

  useEffect(() => {
    setInput(subject.title);
    setKeyword(subject.title);
    setSource('all');
    setMagnet('');
    setSelectedItems([]);
    setFailure('');
    setProgress('');
    setSuccessText('');
  }, [subject.id, subject.title]);

  const resolvedMode: AnimeMode = mode ?? (subject.source === 'anilist' ? 'hentai' : 'anime');
  const isHentai = resolvedMode === 'hentai';
  const resources = useQuery({
    queryKey: ['anime-resources', isHentai ? 'hentai' : 'anime', source, keyword],
    queryFn: ({ signal }) =>
      apiGet<AnimeResourcesResponse>(
        `/api/anime/resources?q=${encodeURIComponent(keyword)}&source=${encodeURIComponent(source)}&mode=${isHentai ? 'hentai' : 'anime'}`,
        signal,
      ),
    enabled: Boolean(keyword.trim()),
    staleTime: 2 * 60_000,
  });

  const chooseProvider = (key: DownloadProviderKey) => {
    setProvider(key);
    setTarget(configured.find((row) => row.key === key)?.target ?? '');
  };

  const searchSubmit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;
    setKeyword(trimmed);
  };

  const manualMagnet = magnet.trim();
  const pendingQueue = (() => {
    const queue: { id: string; uri: string; name: string }[] = [];
    const seen = new Set<string>();
    for (const item of selectedItems) {
      const uri = item.uri.trim();
      if (!uri || seen.has(uri)) continue;
      seen.add(uri);
      queue.push({ ...item, uri });
    }
    if (manualMagnet && !seen.has(manualMagnet)) {
      queue.push({ id: 'manual', uri: manualMagnet, name: manualMagnet });
    }
    return queue;
  })();

  const toggleResult = (item: AnimeResourceItem) => {
    if (!item.magnet) return;
    setFailure('');
    setSuccessText('');
    setSelectedItems((current) => {
      const exists = current.some((row) => row.id === item.id);
      const next = exists
        ? current.filter((row) => row.id !== item.id)
        : [...current, { id: item.id, uri: item.magnet, name: item.title }];
      if (next.length === 1) {
        setMagnet(next[0].uri);
        if (!exists) magnetInput.current?.focus();
      } else if (next.length === 0) {
        setMagnet((value) => (value.trim() === item.magnet.trim() ? '' : value));
      } else if (current.length === 1 && magnet.trim() === current[0].uri.trim()) {
        setMagnet('');
      }
      return next;
    });
  };

  const selectAllResults = (magnetItems: AnimeResourceItem[]) => {
    const unique: { id: string; uri: string; name: string }[] = [];
    const seen = new Set<string>();
    for (const item of magnetItems) {
      if (!item.magnet || seen.has(item.id)) continue;
      seen.add(item.id);
      unique.push({ id: item.id, uri: item.magnet, name: item.title });
    }
    setFailure('');
    setSuccessText('');
    setSelectedItems(unique);
    if (unique.length === 1) {
      setMagnet(unique[0].uri);
    } else if (unique.some((row) => row.uri.trim() === magnet.trim())) {
      setMagnet('');
    }
  };

  const clearSelectedResults = () => {
    setFailure('');
    if (selectedItems.some((row) => row.uri.trim() === magnet.trim())) setMagnet('');
    setSelectedItems([]);
  };

  const removeSelectedResult = (id: string) => {
    const targetItem = items.find((row) => row.id === id);
    if (targetItem) {
      toggleResult(targetItem);
      return;
    }
    setSelectedItems((current) => current.filter((row) => row.id !== id));
  };

  const copyMagnet = async (item: AnimeResourceItem) => {
    if (!item.magnet) return;
    try {
      await navigator.clipboard.writeText(item.magnet);
      setCopiedId(item.id);
      window.setTimeout(() => setCopiedId(current => (current === item.id ? null : current)), 2000);
    } catch {
      // Clipboard fallback ignored if blocked
    }
  };

  const singleResultFailure = (next: DownloadSubmitResult) => {
    const reason = failureText(next.task);
    return next.outcome === 'refused'
      ? t('manage:cloudDownloadDialog.refused')
      : reason
      ? t('manage:cloudDownloadDialog.failedReason', { reason })
      : t('manage:cloudDownloadDialog.failed');
  };

  const submitDownload = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!pendingQueue.length || !usable) return;
    const queue = pendingQueue;
    setFailure('');
    setProgress('');
    setSuccessText('');
    void action.run(
      'submit',
      async (signal) => {
        const outcomes: { item: { id: string; uri: string; name: string }; result?: DownloadSubmitResult; error?: string }[] = [];
        for (let index = 0; index < queue.length; index += 1) {
          if (queue.length > 1) {
            setProgress(t('manage:cloudDownloadDialog.submittingProgress', { current: index + 1, total: queue.length }));
          }
          const entry = queue[index];
          const body = {
            magnet: entry.uri,
            provider,
            target: target.trim(),
            code: '',
            title: buildAnimeDownloadTitle(subject),
            origin:
              subject.source === 'jikan'
                ? `${resolvedMode}:jikan:${subject.id}`
                : `${resolvedMode}:${subject.id}`,
          };
          try {
            const result = await apiSend<DownloadSubmitResult>(DOWNLOADS_URL, body, 'POST', signal);
            outcomes.push({ item: entry, result });
          } catch (error) {
            if (signal.aborted) throw error;
            outcomes.push({ item: entry, error: errorMessage(error) });
          }
        }
        return outcomes;
      },
      (outcomes) => {
        setProgress('');
        void client.invalidateQueries({ queryKey: DOWNLOADS_KEY });
        const failed = outcomes.filter((entry) => !entry.result?.ok);
        const submittedCount = outcomes.filter((entry) => entry.result?.ok && entry.result.outcome === 'submitted').length;
        const skippedCount = outcomes.filter((entry) => entry.result?.ok && entry.result.outcome !== 'submitted').length;
        const succeededCount = submittedCount + skippedCount;

        if (!failed.length) {
          if (outcomes.length === 1 && outcomes[0].result) {
            const text = RECEIPTS[outcomes[0].result.outcome];
            if (text) {
              setSuccessText(text);
              window.setTimeout(() => onClose(), 800);
              return;
            }
          } else {
            setSuccessText(
              skippedCount > 0
                ? t('manage:cloudDownloadDialog.submittedPartial', {
                    total: outcomes.length,
                    submitted: submittedCount,
                    skipped: skippedCount,
                  })
                : t('manage:cloudDownloadDialog.submittedMany', { count: submittedCount }),
            );
            window.setTimeout(() => onClose(), 800);
            return;
          }
        }

        const failedEntries = failed.map((entry) => entry.item);
        const nextSelected = failedEntries.filter((entry) => entry.id !== 'manual');
        const manualFailed = failedEntries.find((entry) => entry.id === 'manual');
        setSelectedItems(nextSelected);
        if (manualFailed) setMagnet(manualFailed.uri);
        else if (nextSelected.length === 1) setMagnet(nextSelected[0].uri);
        else setMagnet('');

        const firstFailure = failed[0];
        if (outcomes.length === 1 && firstFailure.result) {
          setFailure(singleResultFailure(firstFailure.result));
          return;
        }
        const firstReason = firstFailure.result
          ? failureText(firstFailure.result.task) ||
            (firstFailure.result.outcome === 'refused'
              ? t('manage:cloudDownloadDialog.refused')
              : t('manage:cloudDownloadDialog.failed'))
          : firstFailure.error || t('manage:cloudDownloadDialog.failed');
        setFailure(
          succeededCount > 0
            ? t('manage:cloudDownloadDialog.failedSome', {
                succeeded: succeededCount,
                failed: failed.length,
                reason: firstReason,
              })
            : t('manage:cloudDownloadDialog.failedMany', {
                count: failed.length,
                reason: firstReason,
              }),
        );
      },
    );
  };

  const items = resources.data?.items ?? [];
  const magnetItems = items.filter((item) => Boolean(item.magnet));
  const selectedIdSet = new Set(selectedItems.map((item) => item.id));
  const selectedInViewCount = magnetItems.filter((item) => selectedIdSet.has(item.id)).length;
  const allInViewSelected = magnetItems.length > 0 && selectedInViewCount === magnetItems.length;
  const warnings = resources.data?.warnings ?? [];
  const metaLine = [
    subject.original_title && subject.original_title !== subject.title ? subject.original_title : '',
    subject.air_date || '',
    subject.episodes ? t('catalog:anime.episodes', { count: subject.episodes }) : '',
    typeof subject.score === 'number' && subject.score > 0
      ? t('catalog:anime.score', { score: subject.score.toFixed(1) })
      : '',
  ]
    .filter(Boolean)
    .join(' · ');

  const encodedSubQuery = encodeURIComponent((input.trim() || subject.original_title || subject.title).trim());

  return (
    <div className="flex min-h-0 max-h-full flex-col">
      {header}
      <div data-modal-body="footer" data-modal-content="" className="flex flex-col gap-4 overflow-y-auto">
        {/* 作品摘要（对齐 JAV 查找资源弹层） */}
        <div className="flex min-w-0 items-start gap-4" data-resource-work="">
          {subject.cover_url ? (
            <ImageWithFallback
              src={subject.cover_url}
              alt=""
              referrerPolicy="no-referrer"
              className="w-card-cover shrink-0 rounded-2lg"
            />
          ) : null}
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <p className="break-words text-body-medium text-text-primary">{subject.title}</p>
            {metaLine ? <Help>{metaLine}</Help> : null}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button
                size="small"
                variant="secondary"
                disabled={wantBusy}
                onClick={() => onToggleWant(subject)}
              >
                {wanted ? t('catalog:anime.wanted') : t('catalog:anime.addWant')}
              </Button>
              {subject.hanime1_url ? (
                <a
                  href={subject.hanime1_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-caption-1-medium text-text-secondary hover:text-text-primary"
                >
                  {t('catalog:anime.openHanime')} ↗
                </a>
              ) : null}
              {subject.url ? (
                <a
                  href={subject.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-caption-1-medium text-text-secondary hover:text-text-primary"
                >
                  {subject.source === 'jikan'
                    ? t('catalog:anime.openMal')
                    : subject.source === 'anilist'
                    ? t('catalog:anime.openAniList')
                    : t('catalog:anime.openSource')}{' '}
                  ↗
                </a>
              ) : null}
            </div>
          </div>
        </div>

        {/* 资源检索区 */}
        <div className="flex flex-col gap-2.5">
          <form onSubmit={searchSubmit} className="flex flex-col gap-2">
            <FieldLabel>{t('catalog:anime.resourcesSearchLabel')}</FieldLabel>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                className="min-w-44 flex-1"
                placeholder={t('catalog:anime.resourcesPlaceholder')}
                value={input}
                onChange={setInput}
              />
              <Button type="submit" size="small" variant="secondary" disabled={resources.isFetching}>
                {t('catalog:anime.search')}
              </Button>
              <Button
                type="button"
                size="small"
                variant="secondary"
                disabled={resources.isFetching}
                onClick={() => {
                  const base = (input.trim() || subject.title).replace(/\s*(中字|繁中|简中|chs|cht)\s*$/i, '').trim();
                  // i18n-exempt: 资源检索追加中字查询词
                  const next = `${base} 中字`;
                  setInput(next);
                  setKeyword(next);
                }}
              >
                {t('catalog:anime.searchWithZh')}
              </Button>
              {subject.original_title && subject.original_title !== subject.title ? (
                <Button
                  type="button"
                  size="small"
                  variant="secondary"
                  onClick={() => {
                    setInput(subject.original_title!);
                    setKeyword(subject.original_title!);
                  }}
                >
                  {t('catalog:anime.useOriginalTitle')}
                </Button>
              ) : null}
            </div>
          </form>

          <div className="flex flex-wrap items-center gap-1.5">
            {(isHentai
              ? ([
                  ['all', t('catalog:anime.sourceAll')],
                  ['sukebei', t('catalog:anime.sourceSukebei')],
                  ['dmhy', t('catalog:anime.sourceDmhy')],
                  ['nyaa', t('catalog:anime.sourceNyaa')],
                  ['indexer', t('catalog:anime.sourceIndexer')],
                ] as const)
              : ([
                  ['all', t('catalog:anime.sourceAll')],
                  ['mikan', t('catalog:anime.sourceMikan')],
                  ['dmhy', t('catalog:anime.sourceDmhy')],
                  ['nyaa', t('catalog:anime.sourceNyaa')],
                  ['indexer', t('catalog:anime.sourceIndexer')],
                ] as const)
            ).map(([key, label]) => (
              <Button
                key={key}
                size="small"
                variant={source === key ? 'primary' : 'secondary'}
                onClick={() => setSource(key)}
              >
                {label}
              </Button>
            ))}
            {!resources.isLoading && !resources.isError ? (
              <span className="ml-auto text-caption-1-regular text-text-secondary">
                {t('catalog:anime.resourcesCount', { count: items.length })}
              </span>
            ) : null}
          </div>

          {source === 'indexer' && !resources.isLoading && (resources.data?.indexers_configured ?? 0) === 0 ? (
            <Note tone="neutral">
              {t('catalog:anime.indexerHint')}{' '}
              <a href="/settings/downloads" className="underline">
                {t('shell:downloadChannels.settingsLink')}
              </a>
            </Note>
          ) : null}

          {warnings.length > 0 ? (
            <Note tone="neutral">{warnings.join(' · ')}</Note>
          ) : null}

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption-2-regular text-text-secondary">
            <span>{t('catalog:anime.subtitleSearchLabel')}</span>
            <a
              href={`https://assrt.net/sub/?searchword=${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              assrt.net ↗
            </a>
            <a
              href={`https://subhd.tv/search/${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              SubHD ↗
            </a>
            <a
              href={`https://zimuku.org/search?q=${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              zimuku.org ↗
            </a>
            <a
              href={`https://www.subtitlecat.com/index.php?search=${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              SubtitleCat ↗
            </a>
            <a
              href={`https://www.opensubtitles.org/zh/search2/sublanguageid-chi,zht,zhe/moviename-${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              OpenSubtitles ↗
            </a>
            <a
              href={`https://www.a4k.net/search?term=${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              a4k.net ↗
            </a>
            <a
              href={`https://jimaku.cc/?q=${encodedSubQuery}`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              Jimaku.cc ↗
            </a>
            <a
              href={`https://kitsunekko.net/dirlist.php?dir=subtitles%2Fjapanese%2F`}
              target="_blank"
              rel="noreferrer"
              className="text-caption-2-medium text-text-secondary hover:text-text-primary underline"
            >
              Kitsunekko ↗
            </a>
          </div>

          {magnetItems.length > 1 ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Help>
                {selectedInViewCount > 0
                  ? t('manage:resourceSearch.selectedCount', { count: selectedInViewCount })
                  : ''}
              </Help>
              <div className="flex flex-wrap gap-2">
                {!allInViewSelected ? (
                  <Button
                    type="button"
                    size="small"
                    variant="secondary"
                    onClick={() => selectAllResults(magnetItems)}
                  >
                    {t('manage:resourceSearch.selectAll')}
                  </Button>
                ) : null}
                {selectedItems.length > 0 ? (
                  <Button
                    type="button"
                    size="small"
                    variant="secondary"
                    onClick={clearSelectedResults}
                  >
                    {t('manage:resourceSearch.clearSelected')}
                  </Button>
                ) : null}
              </div>
            </div>
          ) : null}

          <div className="flex max-h-56 flex-col gap-1.5 overflow-y-auto rounded-lg border border-border-button-default bg-background-secondary-default/40 p-2">
            {resources.isLoading || resources.isFetching ? (
              <div className="py-5 text-center text-body-2-regular text-text-secondary">
                {t('catalog:anime.resourcesLoading')}
              </div>
            ) : items.length === 0 ? (
              <div className="py-4 text-center text-body-2-regular text-text-secondary">
                {t('catalog:anime.resourcesEmpty')}
              </div>
            ) : (
              items.map(item => {
                const isSelected = selectedIdSet.has(item.id);
                return (
                  <div
                    key={item.id}
                    className={`flex flex-col gap-1.5 rounded-md border px-2.5 py-2 transition ${
                      isSelected
                        ? 'border-accent-500 bg-background-secondary-default'
                        : 'border-transparent bg-background-primary-default/50 hover:border-border-button-default'
                    }`}
                  >
                    <div className="flex min-w-0 items-start gap-2 text-caption-1-medium text-text-primary break-words">
                      {item.magnet ? (
                        <Checkbox
                          size="sm"
                          aria-label={item.title}
                          isSelected={isSelected}
                          onChange={() => toggleResult(item)}
                          className="mt-0.5 shrink-0"
                        />
                      ) : null}
                      <div className="min-w-0 flex-1">
                        <span className="mr-1.5 inline-block rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-medium text-text-secondary">
                          {item.source_label || SOURCE_LABELS[item.source] || item.source}
                        </span>
                        {item.collection ? (
                          <span className="mr-1.5 inline-block rounded bg-accent-500/15 px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                            {t('catalog:anime.collectionBadge')}
                          </span>
                        ) : null}
                        {item.chinese ? (
                          <span className="mr-1.5 inline-block rounded bg-accent-500/15 px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                            {t('catalog:anime.chineseBadge')}
                          </span>
                        ) : null}
                        {item.title}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-caption-2-regular text-text-secondary">
                      {item.size_text ? <span>{item.size_text}</span> : null}
                      {typeof item.seeders === 'number' ? (
                        <span>{t('catalog:anime.seeders', { count: item.seeders })}</span>
                      ) : null}
                      <div className="ml-auto flex flex-wrap items-center gap-1.5">
                        {item.magnet ? (
                          <>
                            <Button
                              size="small"
                              variant={isSelected ? 'primary' : 'secondary'}
                              onClick={() => toggleResult(item)}
                            >
                              {isSelected ? t('catalog:anime.selectedMagnet') : t('catalog:anime.selectMagnet')}
                            </Button>
                            <Button
                              size="small"
                              variant="secondary"
                              onClick={() => void copyMagnet(item)}
                            >
                              {copiedId === item.id ? t('catalog:anime.copied') : t('catalog:anime.copyMagnet')}
                            </Button>
                          </>
                        ) : null}
                        {item.source_url ? (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-caption-2-medium text-text-secondary hover:text-text-primary"
                          >
                            {t('catalog:anime.openTopic')} ↗
                          </a>
                        ) : null}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* 提交下载表单（完全复用 JAV CloudDownloadDialog 字段与接口） */}
        <form
          id={downloadForm}
          aria-label={t('manage:cloudDownloadDialog.submit')}
          noValidate
          onSubmit={submitDownload}
          className="flex flex-col gap-4"
        >
          {selectedItems.length >= 2 ? (
            <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-separator-border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <FieldLabel>{t('manage:cloudDownloadDialog.selectedMagnets', { count: selectedItems.length })}</FieldLabel>
                <Button type="button" variant="secondary" size="small" onClick={clearSelectedResults}>
                  {t('manage:resourceSearch.clearSelected')}
                </Button>
              </div>
              <ul className="flex min-w-0 flex-col gap-2">
                {selectedItems.map((entry) => (
                  <li key={entry.id} className="flex min-w-0 items-center justify-between gap-2">
                    <span className="min-w-0 flex-1 truncate text-body-2-regular text-text-primary" title={entry.name}>
                      {entry.name}
                    </span>
                    <Button type="button" variant="secondary" size="small" onClick={() => removeSelectedResult(entry.id)}>
                      {t('manage:resourceSearch.removeSelected')}
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <Input
            ref={magnetInput}
            label={t('manage:cloudDownloadDialog.magnetLink')}
            placeholder={selectedItems.length >= 2 ? t('manage:cloudDownloadDialog.extraMagnetHint') : 'magnet:?xt=urn:btih:…'}
            autoComplete="off"
            maxLength={4000}
            value={magnet}
            onChange={(value) => {
              setMagnet(value);
              if (selectedItems.length === 1 && value.trim() !== selectedItems[0].uri.trim()) {
                setSelectedItems([]);
              }
            }}
          />

          <div className="flex flex-col gap-1">
            <FieldLabel>{t('manage:cloudDownloadDialog.downloadTo')}</FieldLabel>
            <Select
              aria-label={t('manage:cloudDownloadDialog.downloadTo')}
              selectedKey={provider || null}
              isDisabled={!configured.length}
              onSelectionChange={(key) => {
                if (key !== null) chooseProvider(String(key) as DownloadProviderKey);
              }}
            >
              {configured.map((row) => (
                <SelectItem key={row.key} id={row.key} textValue={row.label}>
                  <SourceLabel source={row.key} label={row.label} />
                </SelectItem>
              ))}
            </Select>
            {provider === '115' ? <Help>{t('manage:cloudDownloadDialog.quotaHint')}</Help> : null}
          </div>

          {!snapshot.available ? <Note tone="neutral">{t('manage:cloudDownloadDialog.primaryOnly')}</Note> : null}
          {!configured.length ? (
            <Note tone="neutral">
              {t('shell:downloadChannels.notConfigured')}
              {t('shell:format.sentenceGap')}
              <a href="/settings/downloads">{t('shell:downloadChannels.settingsLink')}</a>
            </Note>
          ) : null}

          <Input
            label={t('manage:cloudDownloadDialog.targetDirectory')}
            placeholder={t('manage:cloudDownloadDialog.targetPlaceholder')}
            autoComplete="off"
            maxLength={300}
            value={target}
            onChange={setTarget}
          />

          {progress ? <Help role="status">{progress}</Help> : null}
          {successText ? <Note tone="success">{successText}</Note> : null}
          {failure || action.error ? <ErrorText>{failure || action.error}</ErrorText> : null}
        </form>
      </div>

      <footer data-modal-footer="actions">
        <Button variant="secondary" onClick={onClose}>
          {t('manage:shared.cancel')}
        </Button>
        <Button
          type="submit"
          form={downloadForm}
          disabled={!pendingQueue.length || !usable}
          {...busyProps(action.busy === 'submit')}
        >
          {pendingQueue.length > 1
            ? t('manage:cloudDownloadDialog.submitCount', { count: pendingQueue.length })
            : t('manage:cloudDownloadDialog.submit')}
        </Button>
      </footer>
    </div>
  );
}
