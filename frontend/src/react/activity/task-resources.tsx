/* 每轮任务的实测读数。高占用仅改变 Chip 强调程度，不调整任务资源使用。 */
import { fmtSize } from '@peach/legacy/core';
import { AnimatedNumber } from '../components/animated-number';
import { ResourceChip } from './resource-chip';

import { isActive, type TaskBytesMetric, type TaskResourceMetric, type TaskRunPayload } from './tasks';
import { codedText } from '../../core/server-text';
import { interfaceLanguage, t } from '../../i18n';

const METRICS = {
  cpu: { name: 'CPU', color: 'blue' },
  gpu: { name: 'GPU', color: 'purple' },
  vram: { name: 'VRAM', color: 'yellow' },
  memory: { name: 'RAM', color: 'lime' },
  network: { name: t('manage:taskResources.network'), color: 'cyan' },
} as const;

type MetricKey = keyof typeof METRICS;

function unavailable(metric: TaskResourceMetric) {
  if (metric.state === 'sampling') return t('manage:taskResources.sampling');
  return metric.via === 'cloud' ? t('manage:taskResources.viaCloudDrive') : t('manage:taskResources.unavailable');
}

/* 读数为 0 说的是这一轮没占用这项资源，直接写「未使用」，不让人去读一个 0。 */
function reading(key: MetricKey, value: number) {
  if (value === 0) return t('manage:taskResources.idle');
  if (key === 'network') return `${fmtSize(value)}/s`;
  if (key === 'vram' || key === 'memory') return fmtSize(value);
  return `${value.toLocaleString(interfaceLanguage, { maximumFractionDigits: 1 })}%`;
}

function shouldShowBytes(taskKey: string, metric: TaskBytesMetric | undefined): metric is TaskBytesMetric {
  if (!metric) return false;
  if (taskKey === 'video-demosaic') return true;
  return metric.state === 'ready' && (metric.bytes ?? 0) > 0;
}

function MetricChip({ metricKey, metric, value }: {
  metricKey: MetricKey; metric: TaskResourceMetric; value: number | null;
}) {
  const appearance = METRICS[metricKey];
  const ready = metric.state === 'ready' && value !== null;
  const high = ready && metric.high;
  const label = ready ? reading(metricKey, value) : unavailable(metric);
  const explanation = [metric.reason ? codedText(metric, 'reason') : '', high ? t('manage:taskResources.highUsage') : ''].filter(Boolean).join('\n');
  return <ResourceChip color={appearance.color} high={high}
    tabIndex={explanation ? 0 : undefined} title={explanation || undefined}
    data-task-resource={metricKey} data-resource-state={metric.state} data-resource-via={metric.via} data-resource-high={high || undefined}
    data-resource-idle={ready && value === 0 || undefined} data-copy-ignore="">
    <span className="inline-flex items-baseline gap-1">
      <span>{appearance.name}</span>{' '}
      {ready && value !== 0 ? <AnimatedNumber value={label} /> : <span>{label}</span>}
    </span>
  </ResourceChip>;
}

export function TaskResources({ run, active = isActive(run) || Boolean(run.control) }: {
  run: TaskRunPayload; active?: boolean;
}) {
  if (!active || !run.resources) return null;
  const resources = run.resources;
  const showVram = shouldShowBytes(run.task_key, resources.vram);
  const showMemory = shouldShowBytes(run.task_key, resources.memory);
  return <div data-task-resources={run.id} className="flex min-w-0 flex-wrap items-center gap-2">
    <MetricChip metricKey="cpu" metric={resources.cpu} value={resources.cpu.percent} />
    <MetricChip metricKey="gpu" metric={resources.gpu} value={resources.gpu.percent} />
    {showVram ? <MetricChip metricKey="vram" metric={resources.vram!} value={resources.vram!.bytes} /> : null}
    {showMemory ? <MetricChip metricKey="memory" metric={resources.memory!} value={resources.memory!.bytes} /> : null}
    <MetricChip metricKey="network" metric={resources.network} value={resources.network.bytes_per_second} />
  </div>;
}
