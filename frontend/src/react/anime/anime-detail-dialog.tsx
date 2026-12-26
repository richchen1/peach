import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';
import { Select, SelectItem } from '@/components/base/select/select';
import { apiGet, apiSend } from '../../api';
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
import type { AnimeSubject } from './anime-sections';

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
  wanted,
  busy = false,
  onToggleWant,
  onClose,
}: {
  subject: AnimeSubject | null;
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
          key={subject.id}
          subject={subject}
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
  wanted,
  busy,
  onToggleWant,
  onClose,
}: {
  subject: AnimeSubject;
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
  wanted,
  wantBusy,
  onToggleWant,
  onClose,
}: {
  header: React.ReactNode;
  snapshot: DownloadsSnapshot;
  subject: AnimeSubject;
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
  const [input, setInput] = useState(subject.title);
  const [keyword, setKeyword] = useState(subject.title);
  const [source, setSource] = useState<ResourceSource>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [failure, setFailure] = useState('');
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
    setSelectedId(null);
    setFailure('');
    setSuccessText('');
  }, [subject.id, subject.title]);

  const isHentai = subject.source === 'anilist';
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

  const selectResult = (item: AnimeResourceItem) => {
    if (!item.magnet) return;
    setMagnet(item.magnet);
    setSelectedId(item.id);
    setFailure('');
    setSuccessText('');
    magnetInput.current?.focus();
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

  const submitDownload = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!magnet.trim() || !usable) return;
    const body = {
      magnet: magnet.trim(),
      provider,
      target: target.trim(),
      code: '',
      title: buildAnimeDownloadTitle(subject),
      origin: `${subject.source === 'anilist' ? 'hentai' : 'anime'}:${subject.id}`,
    };
    setFailure('');
    setSuccessText('');
    void action.run(
      'submit',
      (signal) => apiSend<DownloadSubmitResult>(DOWNLOADS_URL, body, 'POST', signal),
      (next) => {
        void client.invalidateQueries({ queryKey: DOWNLOADS_KEY });
        const text = RECEIPTS[next.outcome];
        if (next.ok && text) {
          setSuccessText(text);
          window.setTimeout(() => onClose(), 800);
          return;
        }
        const reason = failureText(next.task);
        setFailure(
          next.outcome === 'refused'
            ? t('manage:cloudDownloadDialog.refused')
            : reason
            ? t('manage:cloudDownloadDialog.failedReason', { reason })
            : t('manage:cloudDownloadDialog.failed'),
        );
      },
    );
  };

  const items = resources.data?.items ?? [];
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
                  {isHentai ? t('catalog:anime.openAniList') : t('catalog:anime.openSource')} ↗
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
                const isSelected = selectedId === item.id;
                return (
                  <div
                    key={item.id}
                    className={`flex flex-col gap-1.5 rounded-md border px-2.5 py-2 transition ${
                      isSelected
                        ? 'border-accent-500 bg-background-secondary-default'
                        : 'border-transparent bg-background-primary-default/50 hover:border-border-button-default'
                    }`}
                  >
                    <div className="text-caption-1-medium text-text-primary break-words">
                      <span className="mr-1.5 inline-block rounded bg-background-secondary-default px-1.5 py-0.5 text-caption-2-medium text-text-secondary">
                        {item.source_label || SOURCE_LABELS[item.source] || item.source}
                      </span>
                      {item.chinese ? (
                        <span className="mr-1.5 inline-block rounded bg-accent-500/15 px-1.5 py-0.5 text-caption-2-medium text-text-primary">
                          {t('catalog:anime.chineseBadge')}
                        </span>
                      ) : null}
                      {item.title}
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
                              onClick={() => selectResult(item)}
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
          <Input
            ref={magnetInput}
            label={t('manage:cloudDownloadDialog.magnetLink')}
            placeholder="magnet:?xt=urn:btih:…"
            autoComplete="off"
            maxLength={4000}
            value={magnet}
            onChange={(value) => {
              setMagnet(value);
              setSelectedId(null);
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
          disabled={!magnet.trim() || !usable}
          {...busyProps(action.busy === 'submit')}
        >
          {t('manage:cloudDownloadDialog.submit')}
        </Button>
      </footer>
    </div>
  );
}
