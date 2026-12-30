/* 作品详情标题栏里的「AI 去码」入口：弹窗选择预设并加入队列，不后台轮询。 */
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { RiSparkling2Line } from '@remixicon/react';
import { Focusable } from 'react-aria-components';

import { Button, ButtonLink } from '@/components/base/buttons/button';
import { Tooltip, TooltipTrigger } from '@/components/base/tooltip/tooltip';

import { apiSend, errorMessage } from '../../api';
import { t } from '../../i18n';
import { ModalFrame, ModalHeader } from '../components/modal-frame';
import { Note } from '../components/note';
import { Select, SelectItem } from '../components/select';
import { queryClient } from '../query';
import {
  DEMOSAIC_ENQUEUE_URL, DEMOSAIC_JOBS_KEY, DEMOSAIC_SETTINGS_KEY, fetchDemosaicJobs, fetchDemosaicSettings,
  type DemosaicEnqueueResponse, type DemosaicPreset,
} from '../settings/demosaic-settings';
import { Help } from '../settings/section';
import { busyProps, useAction } from '../settings/use-action';

export function DemosaicAction({ id, onStatus, onToast }: {
  id: number;
  onStatus(text: string): void;
  onToast?(text: string): void;
}) {
  const [open, setOpen] = useState(false);
  const [presetOverride, setPresetOverride] = useState<DemosaicPreset | null>(null);
  const action = useAction();

  const settingsQuery = useQuery({
    queryKey: DEMOSAIC_SETTINGS_KEY,
    queryFn: ({ signal }) => fetchDemosaicSettings(signal),
    enabled: open,
  });
  const jobsQuery = useQuery({
    queryKey: DEMOSAIC_JOBS_KEY,
    queryFn: ({ signal }) => fetchDemosaicJobs(signal),
    enabled: open,
  });

  const jobs = jobsQuery.data;
  const isRunning = jobs?.current?.asset_id === id && jobs.status === 'running';
  const isQueued = Boolean(jobs?.queue?.some((item) => item.asset_id === id));
  const preset: DemosaicPreset = presetOverride ?? settingsQuery.data?.settings.preset ?? 'standard';
  const configured = settingsQuery.data ? settingsQuery.data.status.configured : true;
  const loadError = settingsQuery.error || jobsQuery.error;
  const displayError = action.error || (loadError ? errorMessage(loadError) : '');

  const triggerTip = isRunning
    ? t('catalog:demosaic.triggerTipRunning')
    : isQueued
      ? t('catalog:demosaic.triggerTipQueued')
      : t('catalog:demosaic.triggerTip');

  const enqueue = () => {
    if (!configured || action.busy) return;
    void action.run(
      'enqueue',
      (signal) => apiSend<DemosaicEnqueueResponse>(DEMOSAIC_ENQUEUE_URL, { asset_ids: [id], preset }, 'POST', signal),
      (result) => {
        queryClient.setQueryData(DEMOSAIC_JOBS_KEY, result);
        const receipt = result.added > 0
          ? t('catalog:demosaic.receiptAdded')
          : result.already_queued > 0
            ? t('catalog:demosaic.receiptAlreadyQueued')
            : t('catalog:demosaic.receiptSkipped');
        onStatus(receipt);
        onToast?.(receipt);
        setOpen(false);
      },
    );
  };

  const portalContainer = typeof document !== 'undefined'
    ? (document.querySelector('dialog[open]') || undefined)
    : undefined;

  return (
    <>
      <span className="relative inline-flex">
        <TooltipTrigger>
          <Focusable>
            <Button
              type="button"
              variant="ghost"
              size="small"
              iconOnly
              leadingIcon={RiSparkling2Line}
              data-demosaic={id}
              data-demosaic-state={isRunning ? 'running' : isQueued ? 'queued' : undefined}
              aria-haspopup="dialog"
              aria-expanded={open}
              aria-label={triggerTip}
              onClick={() => {
                setPresetOverride(null);
                action.setError('');
                setOpen(true);
              }}
            />
          </Focusable>
          <Tooltip size="sm">{triggerTip}</Tooltip>
        </TooltipTrigger>
        {isRunning || isQueued ? (
          <span
            aria-hidden
            className={isRunning
              ? 'pointer-events-none absolute top-0.5 right-0.5 size-1.5 rounded-full bg-notification-success-foreground'
              : 'pointer-events-none absolute top-0.5 right-0.5 size-1.5 rounded-full bg-status-yellow-text'}
          />
        ) : null}
      </span>
      <ModalFrame isOpen={open} onOpenChange={setOpen} width="form" portalContainer={portalContainer}>
        <ModalHeader title={t('catalog:demosaic.title')} onClose={() => setOpen(false)} />
        <div data-modal-body="footer" data-modal-content="" className="flex min-w-0 flex-col gap-3 overflow-y-auto wrap-anywhere">
          {settingsQuery.isLoading ? <Help role="status">{t('catalog:demosaic.loading')}</Help> : null}
          {!settingsQuery.isLoading && !configured ? (
            <Note
              tone="warning"
              title={t('catalog:demosaic.notConfigured')}
              action={(
                <ButtonLink size="small" variant="secondary" href="/settings/media" onClick={() => setOpen(false)}>
                  {t('catalog:demosaic.openSettings')}
                </ButtonLink>
              )}
            >
              {t('catalog:demosaic.configureGuide')}
            </Note>
          ) : null}
          {isRunning && jobs?.current ? (
            <Note tone="info">
              {jobs.current.remaining
                ? t('catalog:demosaic.runningStatusRemaining', {
                    percent: jobs.current.percent,
                    remaining: jobs.current.remaining,
                  })
                : t('catalog:demosaic.runningStatus', { percent: jobs.current.percent })}
            </Note>
          ) : isQueued ? (
            <Note tone="info">{t('catalog:demosaic.queuedStatus')}</Note>
          ) : null}
          {configured && !settingsQuery.isLoading ? (
            <div className="flex flex-col gap-2">
              <Select
                aria-label={t('catalog:demosaic.preset')}
                selectedKey={preset}
                isDisabled={Boolean(action.busy)}
                onSelectionChange={(key) => {
                  if (key === 'standard' || key === 'fast') setPresetOverride(key);
                }}
              >
                <SelectItem id="standard">{t('catalog:demosaic.presetStandard')}</SelectItem>
                <SelectItem id="fast">{t('catalog:demosaic.presetFast')}</SelectItem>
              </Select>
              <Help>{t('catalog:demosaic.originalKeptHint')}</Help>
            </div>
          ) : null}
          {displayError ? <Note tone="error">{displayError}</Note> : null}
        </div>
        <footer data-modal-footer="actions">
          <Button variant="secondary" size="small" onClick={() => setOpen(false)}>
            {t('catalog:shared.close')}
          </Button>
          <Button
            size="small"
            disabled={!configured || settingsQuery.isLoading || Boolean(action.busy)}
            {...busyProps(action.busy === 'enqueue')}
            onClick={enqueue}
          >
            {action.busy === 'enqueue' ? t('catalog:demosaic.enqueueing') : t('catalog:demosaic.enqueue')}
          </Button>
        </footer>
      </ModalFrame>
    </>
  );
}
