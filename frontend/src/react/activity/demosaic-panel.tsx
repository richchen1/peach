/* 活动页「AI 去码」面板：显示当前去码进度、实时资源遥测（CPU/GPU/VRAM/RAM 与临时盘空间）、待处理队列与最近结果。 */
import { useId } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { fmtSize } from '@peach/legacy/core';

import { Chip } from '@/components/base/badges/chip';
import { Button } from '@/components/base/buttons/button';

import { apiSend } from '../../api';
import { activityKind } from '../../activity-kinds';
import { codedText, stageText } from '../../core/server-text';
import { interfaceLanguage, t } from '../../i18n';
import { withBackoff } from '../../polling';
import { AnimatedNumber } from '../components/animated-number';
import { cardClass } from '../components/card';
import { NameLink } from '../components/name-link';
import { Note } from '../components/note';
import { TaskProgress } from '../components/task-progress';
import {
  DEMOSAIC_JOBS_KEY, DEMOSAIC_QUEUE_URL, fetchDemosaicJobs,
  type DemosaicJobsSnapshot, type DemosaicResources, type DemosaicTempDisk,
} from '../settings/demosaic-settings';
import { ErrorText } from '../settings/section';
import { busyProps, useAction } from '../settings/use-action';
import { ResourceChip } from './resource-chip';
import { RUNNING_POLL_MS, SETTLED_POLL_MS, type TaskResourceMetric } from './tasks';

const LOW_TEMP_DISK_BYTES = 10 * 1024 * 1024 * 1024;

export const demosaicPollInterval = (data: DemosaicJobsSnapshot | undefined): number =>
  data?.status === 'running' ? RUNNING_POLL_MS : SETTLED_POLL_MS;

const demosaicInterval = withBackoff(demosaicPollInterval);

const presetLabel = (preset: string) =>
  preset === 'fast' ? t('manage:demosaicPanel.presetFast') : t('manage:demosaicPanel.presetStandard');

function metricLabel(kind: 'percent' | 'bytes', metric: TaskResourceMetric, value: number | null) {
  if (metric.state === 'sampling') return t('manage:taskResources.sampling');
  if (metric.state !== 'ready' || value === null) return t('manage:taskResources.unavailable');
  if (value === 0) return t('manage:taskResources.idle');
  return kind === 'bytes'
    ? fmtSize(value)
    : `${value.toLocaleString(interfaceLanguage, { maximumFractionDigits: 1 })}%`;
}

function TelemetryChip({ dataKey, name, color, kind, metric, value }: {
  dataKey: 'cpu' | 'gpu' | 'vram' | 'memory';
  name: string;
  color: 'blue' | 'purple' | 'yellow' | 'lime';
  kind: 'percent' | 'bytes';
  metric: TaskResourceMetric;
  value: number | null;
}) {
  const ready = metric.state === 'ready' && value !== null;
  const high = ready && metric.high;
  const label = metricLabel(kind, metric, value);
  const explanation = [metric.reason ? codedText(metric, 'reason') : '', high ? t('manage:taskResources.highUsage') : ''].filter(Boolean).join('\n');
  return (
    <ResourceChip
      color={color}
      high={high}
      tabIndex={explanation ? 0 : undefined}
      title={explanation || undefined}
      data-demosaic-resource={dataKey}
      data-resource-state={metric.state}
      data-resource-high={high || undefined}
      data-resource-idle={ready && value === 0 || undefined}
    >
      <span className="inline-flex items-baseline gap-1">
        <span>{name}</span>{' '}
        {ready && value !== 0 ? <AnimatedNumber value={label} /> : <span>{label}</span>}
      </span>
    </ResourceChip>
  );
}

function TempDiskReadout({ disk }: { disk: DemosaicTempDisk }) {
  const low = disk.total_bytes > 0 && disk.free_bytes < LOW_TEMP_DISK_BYTES;
  const summary = t('manage:demosaicPanel.tempDisk', {
    used: fmtSize(disk.used_bytes),
    free: fmtSize(disk.free_bytes),
  });
  return (
    <span
      data-demosaic-temp-disk=""
      data-low-space={low || undefined}
      title={disk.path || undefined}
      className="inline-flex items-center"
    >
      <Chip variant="caption" color={low ? 'yellow' : 'neutral'}>{summary}</Chip>
    </span>
  );
}

function TelemetryStrip({ resources }: { resources: DemosaicResources }) {
  const hasAny = resources.cpu || resources.gpu || resources.vram || resources.memory || resources.temp_disk;
  if (!hasAny) return null;
  return (
    <div data-demosaic-telemetry="" className="flex min-w-0 flex-wrap items-center gap-2">
      {resources.cpu ? (
        <TelemetryChip dataKey="cpu" name="CPU" color="blue" kind="percent" metric={resources.cpu} value={resources.cpu.percent} />
      ) : null}
      {resources.gpu ? (
        <TelemetryChip dataKey="gpu" name="GPU" color="purple" kind="percent" metric={resources.gpu} value={resources.gpu.percent} />
      ) : null}
      {resources.vram ? (
        <TelemetryChip dataKey="vram" name="VRAM" color="yellow" kind="bytes" metric={resources.vram} value={resources.vram.bytes} />
      ) : null}
      {resources.memory ? (
        <TelemetryChip dataKey="memory" name="RAM" color="lime" kind="bytes" metric={resources.memory} value={resources.memory.bytes} />
      ) : null}
      {resources.temp_disk ? <TempDiskReadout disk={resources.temp_disk} /> : null}
    </div>
  );
}

export function DemosaicPanel() {
  const headingId = useId();
  const client = useQueryClient();
  const action = useAction();
  const query = useQuery({
    queryKey: DEMOSAIC_JOBS_KEY,
    queryFn: ({ signal }) => fetchDemosaicJobs(signal),
    refetchInterval: demosaicInterval,
  });

  const data = query.data;
  if (!data) return null;

  const isRunning = data.status === 'running' && Boolean(data.current);
  const queue = data.queue || [];
  const recent = data.recent || [];
  if (!isRunning && queue.length === 0 && recent.length === 0) return null;

  const applySnapshot = (next: DemosaicJobsSnapshot) => {
    client.setQueryData(DEMOSAIC_JOBS_KEY, next);
  };

  const clearQueue = () => {
    void action.run('clear', (signal) =>
      apiSend<DemosaicJobsSnapshot>(DEMOSAIC_QUEUE_URL, { action: 'clear' }, 'POST', signal), applySnapshot);
  };

  const removeItem = (assetId: number) => {
    void action.run(`remove:${assetId}`, (signal) =>
      apiSend<DemosaicJobsSnapshot>(DEMOSAIC_QUEUE_URL, { action: 'remove', asset_id: assetId }, 'POST', signal), applySnapshot);
  };

  const current = data.current;
  const stageLabel = data.stage || data.stage_code ? stageText(data) : '';
  const speedText = current?.speed_fps != null && Number.isFinite(current.speed_fps)
    ? t('manage:demosaicPanel.speedFps', { fps: current.speed_fps.toLocaleString(interfaceLanguage, { maximumFractionDigits: 1 }) })
    : '';
  const etaText = current?.remaining ? t('manage:demosaicPanel.eta', { remaining: current.remaining }) : '';
  const progressMeta = [stageLabel, speedText, etaText].filter(Boolean).join(' · ');
  const lowSpace = Boolean(data.resources?.temp_disk && data.resources.temp_disk.total_bytes > 0
    && data.resources.temp_disk.free_bytes < LOW_TEMP_DISK_BYTES);

  return (
    <section id="demosaicJobs" data-demosaic-panel="" aria-labelledby={headingId} className="flex min-w-0 flex-col gap-3">
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <h3 id={headingId} className="text-title-2-medium text-text-primary">{t('manage:demosaicPanel.title')}</h3>
        {queue.length > 0 ? (
          <Button
            variant="secondary"
            size="small"
            disabled={Boolean(action.busy)}
            {...busyProps(action.busy === 'clear')}
            onClick={clearQueue}
          >
            {t('manage:demosaicPanel.clearQueue')}
          </Button>
        ) : null}
      </div>

      {action.error ? <ErrorText>{action.error}</ErrorText> : null}
      {lowSpace && data.resources?.temp_disk ? (
        <Note tone="warning">
          {t('manage:demosaicPanel.lowTempDisk', { free: fmtSize(data.resources.temp_disk.free_bytes) })}
        </Note>
      ) : null}

      {isRunning && current ? (
        <div
          data-demosaic-current={current.asset_id}
          className={cardClass({ padding: 'none', className: 'flex flex-col gap-2 px-5 py-4' })}
        >
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <NameLink href={`/assets/${current.asset_id}`} className="min-w-0 truncate text-title-3-medium text-text-primary" title={current.name}>
              {current.code ? `${current.code} · ${current.name}` : current.name}
            </NameLink>
            <Chip variant="caption" color="neutral">{presetLabel(current.preset)}</Chip>
            <Chip color="blue">{t('manage:taskStatus.running')}</Chip>
          </div>
          <TaskProgress
            embedded
            kind={activityKind('video-demosaic', data.stage_code)}
            value={Math.min(100, Math.max(0, current.percent))}
            total={100}
            label={progressMeta ? `${progressMeta} · ${current.percent}%` : `${current.percent}%`}
          />
          {data.resources ? <TelemetryStrip resources={data.resources} /> : null}
        </div>
      ) : null}

      {queue.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2">
          <h4 className="text-body-medium text-text-secondary">
            {t('manage:demosaicPanel.queueTitle', { count: queue.length })}
          </h4>
          <ul data-demosaic-queue="" className="flex min-w-0 flex-col gap-2">
            {queue.map((item) => (
              <li
                key={item.asset_id}
                data-demosaic-queue-item={item.asset_id}
                className={cardClass({ padding: 'none', className: 'flex min-w-0 flex-wrap items-center justify-between gap-3 px-4 py-3' })}
              >
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                  <NameLink href={`/assets/${item.asset_id}`} className="min-w-0 truncate text-body-regular text-text-primary" title={item.name}>
                    {item.code ? `${item.code} · ${item.name}` : item.name}
                  </NameLink>
                  <Chip variant="caption" color="neutral">{presetLabel(item.preset)}</Chip>
                </div>
                <Button
                  variant="secondary"
                  size="small"
                  disabled={Boolean(action.busy)}
                  {...busyProps(action.busy === `remove:${item.asset_id}`)}
                  onClick={() => removeItem(item.asset_id)}
                >
                  {t('manage:demosaicPanel.remove')}
                </Button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {recent.length > 0 ? (
        <div className="flex min-w-0 flex-col gap-2">
          <h4 className="text-body-medium text-text-secondary">{t('manage:demosaicPanel.recentTitle')}</h4>
          <ul data-demosaic-recent="" className="flex min-w-0 flex-col gap-2">
            {recent.map((item, index) => (
              <li
                key={`${item.asset_id}-${index}`}
                data-demosaic-recent-item={item.asset_id}
                className={cardClass({
                  padding: 'none',
                  bordered: item.status === 'failed' ? 'error' : undefined,
                  className: 'flex min-w-0 flex-col gap-1 px-4 py-3',
                })}
              >
                <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
                  <span className="min-w-0 flex-1 truncate text-body-regular text-text-primary" title={item.output_name || item.name}>
                    {item.output_asset_id ? (
                      <NameLink href={`/assets/${item.output_asset_id}`} className="truncate">
                        {item.output_name || item.name}
                      </NameLink>
                    ) : (
                      item.output_name || item.name
                    )}
                  </span>
                  <Chip variant="caption" color={item.status === 'succeeded' ? 'lime' : 'rose'}>
                    {item.status === 'succeeded' ? t('manage:taskStatus.completed') : t('manage:shared.failed')}
                  </Chip>
                </div>
                {item.error ? (
                  <p className="text-caption-1-regular text-text-secondary wrap-anywhere">{item.error}</p>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
