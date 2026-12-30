/* 资源查找弹层：JAV、想要与高清版目标共用搜索、作品资料和下载提交。
 * 下载配置在弹层打开时读取；已提交的任务在活动页查看。 */
import { useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ImageWithFallback } from '../components/image-with-fallback';
import { useQuery, useQueryClient } from '@tanstack/react-query';

import { Button } from '@/components/base/buttons/button';
import { Input } from '@/components/base/input/input';
import { Select, SelectItem } from '@/components/base/select/select';

import { apiGet, apiSend, errorMessage } from '../../api';
import type { DownloadProviderKey, DownloadsSnapshot, DownloadSubmitResult } from '../bundle';
import { ModalFrame, ModalHeader } from '../components/modal-frame';
import { Note } from '../components/note';
import { QueryErrorNote } from '../components/query-error-note';
import { ErrorText, FieldLabel, Help } from '../settings/section';
import { busyProps, useAction } from '../settings/use-action';
import { DOWNLOADS_KEY, DOWNLOADS_URL, downloadsInterval, failureText } from './downloads-panel';
import { ResourceSearch, type SelectedCandidate } from './resource-search';
import { sameWorkCode } from './work-code';
import { SourceLabel } from '../components/source-label';
import { t } from '../../i18n';

/** 入口带进来的上下文。`origin` 记在任务上，如 `asset:12`、`wishlist:5`。 */
export interface DownloadPrefill { code?: string; title?: string; origin?: string; searchReason?: string;
  cover?: string; performers?: string; release_date?: string; duration?: number | null; studio?: string }

const RECEIPTS: Partial<Record<DownloadSubmitResult['outcome'], string>> = {
  submitted: t('manage:cloudDownloadDialog.submitted'),
  adopted: t('manage:cloudDownloadDialog.adopted'),
  adopted_remote: t('manage:cloudDownloadDialog.adoptedRemote'),
  deferred: t('manage:cloudDownloadDialog.deferred'),
};

export function CloudDownloadDialog({ prefill, close, receipt, provider }: {
  /** 空就是关着；不带番号与标题的空对象是「随手贴一条磁力」。 */
  prefill: DownloadPrefill | null;
  close(): void;
  receipt(message: string): void;
  /** 打开时先选中的下载方式，入库页把页上那一份交进来。 */
  provider?: string;
}) {
  return (
    <ModalFrame isOpen={Boolean(prefill)} onOpenChange={(open) => { if (!open) close() }} width="form">
      {prefill ? <Body prefill={prefill} close={close} receipt={receipt} provider={provider} /> : null}
    </ModalFrame>
  );
}

function Body({ prefill, close, receipt, provider }: {
  prefill: DownloadPrefill; close(): void; receipt(message: string): void; provider?: string;
}) {
  const query = useQuery({
    queryKey: DOWNLOADS_KEY,
    queryFn: ({ signal }) => apiGet<DownloadsSnapshot>(`${DOWNLOADS_URL}?limit=50`, signal),
    refetchInterval: downloadsInterval,
  });
  const data = query.data;
  const header = <ModalHeader title={t('manage:resourceSearch.searchTorrents')}
    closeLabel={t('manage:cloudDownloadDialog.closePanel')} onClose={close} />;
  if (data) {
    return <SubmitForm header={header} snapshot={data} prefill={prefill} close={close} receipt={receipt} provider={provider} />;
  }
  return (
    <div className="flex min-h-0 flex-col">
      {header}
      <div data-modal-body="" data-modal-content="" className="flex flex-col gap-4 overflow-y-auto">
        {query.error ? <QueryErrorNote titleKey="manage:cloudDownloadDialog.settingsLoadFailed" query={query} /> : null}
      </div>
    </div>
  );
}

function SubmitForm({ header, snapshot, prefill, close, receipt, provider: preferred }: {
  header: ReactNode; snapshot: DownloadsSnapshot; prefill: DownloadPrefill;
  close(): void; receipt(message: string): void; provider?: string;
}) {
  const client = useQueryClient();
  const configured = snapshot.providers.filter((row) => row.configured);
  const first = configured.find((row) => row.key === preferred) ?? configured[0];
  const [provider, setProvider] = useState<DownloadProviderKey | ''>(first?.key || '');
  const [magnet, setMagnet] = useState('');
  const [selectedItems, setSelectedItems] = useState<SelectedCandidate[]>([]);
  const [code, setCode] = useState(prefill.code ?? '');
  const [target, setTarget] = useState(first?.target || '');
  const [work, setWork] = useState<DownloadPrefill | null>(prefill.code ? prefill : null);
  const [metadataNotice, setMetadataNotice] = useState('');
  const [failure, setFailure] = useState('');
  const [progress, setProgress] = useState('');
  const usable = snapshot.available && configured.some(row => row.key === provider);
  const action = useAction();
  const input = useRef<HTMLInputElement>(null);
  const downloadForm = useId();

  const choose = (key: DownloadProviderKey) => {
    setProvider(key);
    setTarget(configured.find((row) => row.key === key)?.target ?? '');
  };

  const manualMagnet = magnet.trim();
  const pendingQueue: SelectedCandidate[] = (() => {
    const queue: SelectedCandidate[] = [];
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

  const toggleCandidate = (item: SelectedCandidate, selectedCode: string) => {
    setCode(selectedCode);
    setFailure('');
    setSelectedItems((current) => {
      const exists = current.some((row) => row.id === item.id);
      const next = exists ? current.filter((row) => row.id !== item.id) : [...current, item];
      if (next.length === 1) {
        setMagnet(next[0].uri);
        if (!exists) input.current?.focus();
      } else if (next.length === 0) {
        setMagnet((value) => (value.trim() === item.uri.trim() ? '' : value));
      } else if (current.length === 1 && magnet.trim() === current[0].uri.trim()) {
        setMagnet('');
      }
      return next;
    });
  };

  const selectAllCandidates = (items: SelectedCandidate[], selectedCode: string) => {
    const unique: SelectedCandidate[] = [];
    const seen = new Set<string>();
    for (const item of items) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      unique.push(item);
    }
    setCode(selectedCode);
    setFailure('');
    setSelectedItems(unique);
    if (unique.length === 1) {
      setMagnet(unique[0].uri);
    } else if (unique.some((row) => row.uri.trim() === magnet.trim())) {
      setMagnet('');
    }
  };

  const clearSelected = () => {
    setFailure('');
    if (selectedItems.some((row) => row.uri.trim() === magnet.trim())) setMagnet('');
    setSelectedItems([]);
  };

  const removeSelected = (id: string) => {
    const removed = selectedItems.find((row) => row.id === id);
    if (!removed) return;
    toggleCandidate(removed, code);
  };

  const singleResultFailure = (next: DownloadSubmitResult) => {
    const reason = failureText(next.task);
    return next.outcome === 'refused' ? t('manage:cloudDownloadDialog.refused')
      : reason ? t('manage:cloudDownloadDialog.failedReason', { reason }) : t('manage:cloudDownloadDialog.failed');
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!pendingQueue.length || !usable) return;
    const queue = pendingQueue;
    setFailure('');
    setProgress('');
    void action.run('submit', async (signal) => {
      const outcomes: { item: SelectedCandidate; result?: DownloadSubmitResult; error?: string }[] = [];
      for (let index = 0; index < queue.length; index += 1) {
        if (queue.length > 1) {
          setProgress(t('manage:cloudDownloadDialog.submittingProgress', { current: index + 1, total: queue.length }));
        }
        const item = queue[index];
        const body = { magnet: item.uri, provider, target, code, title: work?.title, origin: work?.origin };
        try {
          const result = await apiSend<DownloadSubmitResult>(DOWNLOADS_URL, body, 'POST', signal);
          outcomes.push({ item, result });
        } catch (error) {
          if (signal.aborted) throw error;
          outcomes.push({ item, error: errorMessage(error) });
        }
      }
      return outcomes;
    }, (outcomes) => {
      setProgress('');
      void client.invalidateQueries({ queryKey: DOWNLOADS_KEY });
      const failed = outcomes.filter((entry) => !entry.result?.ok);
      const submittedCount = outcomes.filter((entry) => entry.result?.ok && entry.result.outcome === 'submitted').length;
      const skippedCount = outcomes.filter((entry) => entry.result?.ok && entry.result.outcome !== 'submitted').length;
      const succeededCount = submittedCount + skippedCount;

      if (!failed.length) {
        if (outcomes.length === 1 && outcomes[0].result) {
          const text = RECEIPTS[outcomes[0].result.outcome];
          if (text) { receipt(text); close(); return }
        } else {
          receipt(skippedCount > 0
            ? t('manage:cloudDownloadDialog.submittedPartial', { total: outcomes.length, submitted: submittedCount, skipped: skippedCount })
            : t('manage:cloudDownloadDialog.submittedMany', { count: submittedCount }));
          close();
          return;
        }
      }

      const failedEntries = failed.map((entry) => entry.item);
      const nextSelected = failedEntries.filter((item) => item.id !== 'manual');
      const manualFailed = failedEntries.find((item) => item.id === 'manual');
      setSelectedItems(nextSelected);
      if (manualFailed) setMagnet(manualFailed.uri);
      else if (nextSelected.length === 1) setMagnet(nextSelected[0].uri);
      else setMagnet('');

      const first = failed[0];
      if (outcomes.length === 1 && first.result) {
        setFailure(singleResultFailure(first.result));
        return;
      }
      const firstReason = first.result ? (failureText(first.result.task) || (first.result.outcome === 'refused' ? t('manage:cloudDownloadDialog.refused') : t('manage:cloudDownloadDialog.failed')))
        : (first.error || t('manage:cloudDownloadDialog.failed'));
      setFailure(succeededCount > 0
        ? t('manage:cloudDownloadDialog.failedSome', { succeeded: succeededCount, failed: failed.length, reason: firstReason })
        : t('manage:cloudDownloadDialog.failedMany', { count: failed.length, reason: firstReason }));
    });
  };

  return (
    <div className="flex min-h-0 flex-col">
      {header}
      <div data-modal-body="footer" data-modal-content="" className="flex flex-col gap-4 overflow-y-auto">
        {work?.code || metadataNotice ? <div className="flex min-w-0 items-start gap-4" data-resource-work="">
          {work?.cover ? <ImageWithFallback src={work.cover} alt="" referrerPolicy="no-referrer"
            className="w-card-cover shrink-0 rounded-2lg" /> : null}
          <div className="flex min-w-0 flex-col gap-2">
            <p className="break-words text-body-medium text-text-primary">{work ? [work.code, work.title].filter(Boolean).join(' · ') : metadataNotice}</p>
            {work ? <Help>{[work.performers, work.studio, work.release_date, work.duration ? t('manage:cloudDownloadDialog.minutes', { count: Math.round(work.duration / 60) }) : ''].filter(Boolean).join(' · ')}</Help> : null}
          </div>
        </div> : null}
        <ResourceSearch initialCode={prefill.code ?? ''} reason={prefill.searchReason} onSearch={requested => {
          if (!sameWorkCode(requested, work?.code)) {
            setWork(sameWorkCode(requested, prefill.code) ? prefill : null);
            setMagnet('');
            setSelectedItems([]);
          }
          setCode(requested);
          setMetadataNotice(t('manage:cloudDownloadDialog.loadingMetadata'));
        }} onWork={(next, error) => {
          setMetadataNotice(next ? '' : error
            ? t('manage:cloudDownloadDialog.metadataLookupFailed', { error })
            : t('manage:cloudDownloadDialog.noMetadata'));
          setWork(current => next ? sameWorkCode(current?.code, next.code)
            ? { ...current, ...next, origin: current?.origin || next.origin } : next
            : sameWorkCode(current?.code, prefill.code) ? current : null);
        }} selectedIds={selectedItems.map((item) => item.id)}
          onToggle={toggleCandidate}
          onSelectAll={selectAllCandidates}
          onClearSelected={clearSelected}
          choose={(uri, selectedCode) => {
            setMagnet(uri); setCode(selectedCode); input.current?.focus();
          }} />
        <form id={downloadForm} aria-label={t('manage:cloudDownloadDialog.submit')} noValidate onSubmit={submit}
          className="flex flex-col gap-4">
        {selectedItems.length >= 2 ? <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-separator-border p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <FieldLabel>{t('manage:cloudDownloadDialog.selectedMagnets', { count: selectedItems.length })}</FieldLabel>
            <Button type="button" variant="secondary" size="small" onClick={clearSelected}>
              {t('manage:resourceSearch.clearSelected')}
            </Button>
          </div>
          <ul className="flex min-w-0 flex-col gap-2">
            {selectedItems.map((item) => <li key={item.id} className="flex min-w-0 items-center justify-between gap-2">
              <span className="min-w-0 flex-1 truncate text-body-2-regular text-text-primary" title={item.name}>{item.name}</span>
              <Button type="button" variant="secondary" size="small" onClick={() => removeSelected(item.id)}>
                {t('manage:resourceSearch.removeSelected')}
              </Button>
            </li>)}
          </ul>
        </div> : null}
        <Input ref={input} label={t('manage:cloudDownloadDialog.magnetLink')}
          placeholder={selectedItems.length >= 2 ? t('manage:cloudDownloadDialog.extraMagnetHint') : 'magnet:?xt=urn:btih:…'}
          autoComplete="off" maxLength={4000}
          value={magnet} onChange={(value) => {
            setMagnet(value);
            if (selectedItems.length === 1 && value.trim() !== selectedItems[0].uri.trim()) {
              setSelectedItems([]);
            }
          }} />
        <div className="flex flex-col gap-1">
          <FieldLabel>{t('manage:cloudDownloadDialog.downloadTo')}</FieldLabel>
          <Select aria-label={t('manage:cloudDownloadDialog.downloadTo')} selectedKey={provider || null} isDisabled={!configured.length}
            onSelectionChange={(key) => { if (key !== null) choose(String(key) as DownloadProviderKey) }}>
            {configured.map((row) => <SelectItem key={row.key} id={row.key} textValue={row.label}><SourceLabel source={row.key} label={row.label} /></SelectItem>)}
          </Select>
          {provider === '115' ? <Help>{t('manage:cloudDownloadDialog.quotaHint')}</Help> : null}
        </div>
        {!snapshot.available ? <Note tone="neutral">{t('manage:cloudDownloadDialog.primaryOnly')}</Note> : null}
        {!configured.length ? <Note tone="neutral">{t('shell:downloadChannels.notConfigured')}{t('shell:format.sentenceGap')}<a href="/settings/downloads">{t('shell:downloadChannels.settingsLink')}</a></Note> : null}
        <Input label={t('manage:cloudDownloadDialog.targetDirectory')} placeholder={t('manage:cloudDownloadDialog.targetPlaceholder')} autoComplete="off" maxLength={300}
          value={target} onChange={setTarget} />
        {/* 带着番号进来时它和搜索框是同一个值，选中候选也会跟着换，不再单列一格。 */}
        {prefill.code ? null
          : <Input label={t('manage:shared.code')} placeholder={t('manage:cloudDownloadDialog.optional')} autoComplete="off" maxLength={60} value={code} onChange={value => {
            setCode(value); setMetadataNotice(''); if (!sameWorkCode(value, work?.code)) setWork(null);
          }} />}
        {progress ? <Help role="status">{progress}</Help> : null}
        {failure || action.error ? <ErrorText>{failure || action.error}</ErrorText> : null}
        </form>
      </div>
      <footer data-modal-footer="actions">
        <Button variant="secondary" onClick={close}>{t('manage:shared.cancel')}</Button>
        <Button type="submit" form={downloadForm} disabled={!pendingQueue.length || !usable} {...busyProps(action.busy === 'submit')}>
          {pendingQueue.length > 1 ? t('manage:cloudDownloadDialog.submitCount', { count: pendingQueue.length }) : t('manage:cloudDownloadDialog.submit')}
        </Button>
      </footer>
    </div>
  );
}
