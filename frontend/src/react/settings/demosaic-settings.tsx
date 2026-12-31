/* AI 视频去码引擎设置：CLI 路径、临时目录、默认预设、编码器、输出后缀与外挂字幕复制。 */
import { useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';

import { Button } from '@/components/base/buttons/button';
import { IconButton } from '@/components/base/buttons/icon-button';
import { Input } from '@/components/base/input/input';
import { Switch } from '@/components/base/switch/switch';
import { SettingsRow } from '@/components/application/settings/settings-rows';

import { ApiError, apiGet, apiSend, errorMessage } from '../../api';
import { PICK_FOLDER_URL } from '../../configuration-endpoints';
import { bodyFieldErrors } from '../../core/server-text';
import { t } from '../../i18n';
import { Note } from '../components/note';
import { Select, SelectItem } from '../components/select';
import { pickServerFolder, type FolderReply } from '../components/server-path-dialog';
import { TaskProgress } from '../components/task-progress';
import { queryClient } from '../query';
import type { TaskBytesMetric, TaskPercentMetric, TaskResourceMetric } from '../activity/tasks';
import { FolderSearchIcon } from './folder-rows';
import { ErrorText, Footer, Help, Rows, Section, Stack } from './section';
import { busyProps, useAction } from './use-action';

export type DemosaicPreset = 'standard' | 'fast';
export type DemosaicEncoder = 'amf' | 'auto' | 'nvenc' | 'qsv' | 'cpu';
export type DemosaicDetectionModel =
  | 'rfdetr-v6'
  | 'rfdetr-vr-v1'
  | 'lada-yolo-v4'
  | 'v4-accurate'
  | 'v4-fast'
  | 'v3.1-accurate';

export interface DemosaicSettingsData {
  cli_path: string;
  temp_dir: string;
  output_dir?: string;
  preset: DemosaicPreset;
  encoder: DemosaicEncoder;
  detection_model?: DemosaicDetectionModel;
  detection_threshold?: number;
  output_suffix: string;
  copy_subtitles: boolean;
}

export interface DemosaicEngineStatus {
  configured: boolean;
  engine_kind?: 'jasna' | 'lada' | '';
  cli_exists: boolean;
  weights_dir: string;
  weights_ready: boolean;
  available_detection_models?: DemosaicDetectionModel[];
  resolved_temp_dir: string;
  temp_free_bytes: number;
  output_free_bytes?: number;
  detected_cli_path: string;
}

export interface DemosaicSettingsResponse {
  ok: boolean;
  settings: DemosaicSettingsData;
  status: DemosaicEngineStatus;
}

export interface DemosaicJobCurrent {
  asset_id: number;
  name: string;
  code: string;
  preset: string;
  percent: number;
  processed_frames: number;
  speed_fps: number | null;
  remaining: string;
}

export interface DemosaicQueueItem {
  asset_id: number;
  name: string;
  code: string;
  preset: string;
  added_at: number;
}

export interface DemosaicRecentItem {
  asset_id: number;
  name: string;
  status: 'succeeded' | 'failed';
  output_name: string;
  output_asset_id: number | null;
  error: string;
}

export interface DemosaicTempDisk {
  path: string;
  used_bytes: number;
  free_bytes: number;
  total_bytes: number;
}

export interface DemosaicResources {
  cpu: TaskPercentMetric | null;
  gpu: TaskPercentMetric | null;
  vram: TaskBytesMetric | null;
  memory: TaskBytesMetric | null;
  network: (TaskResourceMetric & { bytes_per_second: number | null }) | null;
  temp_disk: DemosaicTempDisk;
  sampled_at: string;
}

export interface DemosaicJobsSnapshot {
  ok: boolean;
  status: 'idle' | 'running' | 'complete' | 'failed' | 'cancelled';
  job_id: string;
  run_id: number | null;
  stage: string;
  stage_code: string;
  current: DemosaicJobCurrent | null;
  queue: DemosaicQueueItem[];
  completed: number;
  failed: number;
  total: number;
  recent: DemosaicRecentItem[];
  resources?: DemosaicResources;
}

export type DemosaicJobsResponse = DemosaicJobsSnapshot;

export interface DemosaicEnqueueResponse extends DemosaicJobsSnapshot {
  added: number;
  skipped: number;
  already_queued: number;
}

export const DEMOSAIC_SETTINGS_KEY = ['demosaic-settings'] as const;
export const DEMOSAIC_SETTINGS_URL = '/api/demosaic/settings';
export const DEMOSAIC_JOBS_KEY = ['demosaic-jobs'] as const;
export const DEMOSAIC_JOBS_URL = '/api/demosaic/jobs';
export const DEMOSAIC_ENQUEUE_URL = '/api/demosaic/enqueue';
export const DEMOSAIC_QUEUE_URL = '/api/demosaic/queue';

const ENCODERS: readonly DemosaicEncoder[] = ['amf', 'auto', 'nvenc', 'qsv', 'cpu'];
const JASNA_DETECTION_MODEL_LIST: readonly DemosaicDetectionModel[] = ['rfdetr-v6', 'rfdetr-vr-v1', 'lada-yolo-v4'];
const LADA_DETECTION_MODEL_LIST: readonly DemosaicDetectionModel[] = ['v4-accurate', 'v4-fast', 'v3.1-accurate'];

type FieldErrors = Partial<Record<keyof DemosaicSettingsData, string>>;

const fieldErrorsOf = (cause: unknown): FieldErrors | null => {
  if (!(cause instanceof ApiError) || cause.status !== 400) return null;
  return bodyFieldErrors<FieldErrors>(cause.body) ?? null;
};

const formatFreeGb = (bytes: number) => (bytes / 1024 ** 3).toFixed(1);

export const fetchDemosaicSettings = (signal?: AbortSignal) =>
  apiGet<DemosaicSettingsResponse>(DEMOSAIC_SETTINGS_URL, signal);

export const fetchDemosaicJobs = (signal?: AbortSignal) =>
  apiGet<DemosaicJobsSnapshot>(DEMOSAIC_JOBS_URL, signal);

export function DemosaicSettings({ receipt }: { receipt(message: string): void }) {
  const query = useQuery({
    queryKey: DEMOSAIC_SETTINGS_KEY,
    queryFn: ({ signal }) => fetchDemosaicSettings(signal),
  });
  const [draft, setDraft] = useState<Partial<DemosaicSettingsData>>({});
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [pickingTemp, setPickingTemp] = useState(false);
  const [pickingOutput, setPickingOutput] = useState(false);
  const action = useAction();

  const saved = query.data?.settings;
  const status = query.data?.status;
  const value: DemosaicSettingsData = {
    cli_path: draft.cli_path ?? saved?.cli_path ?? '',
    temp_dir: draft.temp_dir ?? saved?.temp_dir ?? '',
    output_dir: draft.output_dir ?? saved?.output_dir ?? '',
    preset: draft.preset ?? saved?.preset ?? 'standard',
    encoder: draft.encoder ?? saved?.encoder ?? 'amf',
    detection_model: draft.detection_model ?? saved?.detection_model ?? 'rfdetr-v6',
    detection_threshold: draft.detection_threshold ?? saved?.detection_threshold ?? 0.35,
    output_suffix: draft.output_suffix ?? saved?.output_suffix ?? '',
    copy_subtitles: draft.copy_subtitles ?? saved?.copy_subtitles ?? true,
  };

  const edit = <K extends keyof DemosaicSettingsData>(field: K, next: DemosaicSettingsData[K]) => {
    setDraft((prev) => ({ ...prev, [field]: next }));
    if (fieldErrors[field]) {
      setFieldErrors((prev) => {
        const copy = { ...prev };
        delete copy[field];
        return copy;
      });
    }
  };

  const pickTempDir = async () => {
    if (pickingTemp) return;
    setPickingTemp(true);
    try {
      const picked = await pickServerFolder(
        value.temp_dir || status?.resolved_temp_dir || '',
        (body) => apiSend<FolderReply>(PICK_FOLDER_URL, body),
      );
      if (picked) edit('temp_dir', picked);
    } catch (cause) {
      action.setError(errorMessage(cause));
    } finally {
      setPickingTemp(false);
    }
  };

  const pickOutputDir = async () => {
    if (pickingOutput) return;
    setPickingOutput(true);
    try {
      const picked = await pickServerFolder(
        value.output_dir || '',
        (body) => apiSend<FolderReply>(PICK_FOLDER_URL, body),
      );
      if (picked) edit('output_dir', picked);
    } catch (cause) {
      action.setError(errorMessage(cause));
    } finally {
      setPickingOutput(false);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!saved || action.busy) return;
    setFieldErrors({});
    void action.run(
      'save',
      (signal) => apiSend<DemosaicSettingsResponse>(DEMOSAIC_SETTINGS_URL, value, 'POST', signal),
      (result) => {
        queryClient.setQueryData(DEMOSAIC_SETTINGS_KEY, result);
        setDraft({});
        setFieldErrors({});
        receipt(t('settings:demosaic.saved'));
      },
      (cause) => {
        const fields = fieldErrorsOf(cause);
        if (fields && Object.keys(fields).length) {
          setFieldErrors(fields);
          action.setError('');
        } else {
          action.setError(errorMessage(cause));
        }
      },
    );
  };

  const blocked = !saved || query.isFetching || Boolean(action.busy);
  const error = action.error || (query.error ? errorMessage(query.error) : '');
  const detectedPath = status?.detected_cli_path || '';
  const showDetectedFill = Boolean(detectedPath && !value.cli_path.trim());

  const statusTone = !status
    ? 'neutral'
    : status.configured && status.cli_exists && status.weights_ready
      ? 'success'
      : status.cli_exists && !status.weights_ready
        ? 'warning'
        : saved?.cli_path && !status.cli_exists
          ? 'warning'
          : 'neutral';

  const statusTitle = !status
    ? t('settings:demosaic.status.notConfigured')
    : status.configured && status.cli_exists && status.weights_ready
      ? t('settings:demosaic.status.ready')
      : status.cli_exists && !status.weights_ready
        ? t('settings:demosaic.status.missingWeights')
        : t('settings:demosaic.status.notConfigured');

  const statusBody = !status
    ? t('settings:demosaic.status.notConfiguredHelp')
    : status.configured && status.cli_exists && status.weights_ready
      ? t('settings:demosaic.status.readyHelp')
      : status.cli_exists && !status.weights_ready
        ? t('settings:demosaic.status.missingWeightsHelp', { dir: status.weights_dir || '-' })
        : saved?.cli_path && !status.cli_exists
          ? t('settings:demosaic.status.cliMissingHelp')
          : showDetectedFill
            ? t('settings:demosaic.status.detectedHint', { path: detectedPath })
            : t('settings:demosaic.status.notConfiguredHelp');

  const tempSummary = status?.resolved_temp_dir
    ? status.temp_free_bytes > 0
      ? t('settings:demosaic.tempFreeSpace', {
          path: status.resolved_temp_dir,
          gb: formatFreeGb(status.temp_free_bytes),
        })
      : t('settings:demosaic.tempResolved', { path: status.resolved_temp_dir })
    : '';

  return (
    <Section guide="demosaic" title={t('settings:demosaic.title')} onSubmit={submit}>
      <Stack>
        <Note
          tone={statusTone}
          title={statusTitle}
          action={showDetectedFill ? (
            <Button
              type="button"
              variant="secondary"
              size="small"
              disabled={blocked}
              onClick={() => edit('cli_path', detectedPath)}
            >
              {t('settings:demosaic.status.useDetected')}
            </Button>
          ) : undefined}
        >
          {statusBody}
        </Note>
      </Stack>
      <Rows>
        <SettingsRow label={t('settings:demosaic.cliPath')} description={t('settings:demosaic.cliPathHelp')}>
          <div className="w-full max-w-md min-w-0">
            <Input
              aria-label={t('settings:demosaic.cliPath')}
              placeholder={t('settings:demosaic.cliPathPlaceholder')}
              value={value.cli_path}
              isDisabled={blocked}
              isInvalid={Boolean(fieldErrors.cli_path)}
              hint={fieldErrors.cli_path || undefined}
              onChange={(next) => edit('cli_path', next)}
            />
          </div>
        </SettingsRow>
        <SettingsRow label={t('settings:demosaic.tempDir')} description={t('settings:demosaic.tempDirHelp')}>
          <div className="flex w-full max-w-md min-w-0 flex-col gap-1">
            <div className="flex items-start gap-2">
              <Input
                className="min-w-0 flex-1"
                aria-label={t('settings:demosaic.tempDir')}
                placeholder={t('settings:demosaic.tempDirPlaceholder')}
                value={value.temp_dir}
                isDisabled={blocked}
                isInvalid={Boolean(fieldErrors.temp_dir)}
                hint={fieldErrors.temp_dir || undefined}
                onChange={(next) => edit('temp_dir', next)}
              />
              <IconButton
                type="button"
                icon={FolderSearchIcon}
                aria-label={t('settings:demosaic.pickTempDir')}
                disabled={blocked}
                onClick={() => void pickTempDir()}
                {...busyProps(pickingTemp)}
              />
            </div>
            {tempSummary ? <Help>{tempSummary}</Help> : null}
          </div>
        </SettingsRow>
        <SettingsRow label={t('settings:demosaic.outputDir')} description={t('settings:demosaic.outputDirHelp')}>
          <div className="flex w-full max-w-md min-w-0 flex-col gap-1">
            <div className="flex items-start gap-2">
              <Input
                className="min-w-0 flex-1"
                aria-label={t('settings:demosaic.outputDir')}
                placeholder={t('settings:demosaic.outputDirPlaceholder')}
                value={value.output_dir ?? ''}
                isDisabled={blocked}
                isInvalid={Boolean(fieldErrors.output_dir)}
                hint={fieldErrors.output_dir || undefined}
                onChange={(next) => edit('output_dir', next)}
              />
              <IconButton
                type="button"
                icon={FolderSearchIcon}
                aria-label={t('settings:demosaic.pickOutputDir')}
                disabled={blocked}
                onClick={() => void pickOutputDir()}
                {...busyProps(pickingOutput)}
              />
            </div>
            {(value.output_dir && status?.output_free_bytes) ? (
              <Help>{t('settings:demosaic.outputDirFreeSpace', { gb: formatFreeGb(status.output_free_bytes) })}</Help>
            ) : null}
          </div>
        </SettingsRow>
        <SettingsRow label={t('settings:demosaic.detectionModel')} description={t('settings:demosaic.detectionModelHelp')}>
          {(() => {
            const isJasna = value.cli_path.toLowerCase().includes('jasna') || status?.engine_kind === 'jasna';
            const models = isJasna ? JASNA_DETECTION_MODEL_LIST : LADA_DETECTION_MODEL_LIST;
            const currentModel = models.includes(value.detection_model as DemosaicDetectionModel)
              ? (value.detection_model as DemosaicDetectionModel)
              : models[0];
            return (
              <Select
                aria-label={t('settings:demosaic.detectionModel')}
                selectedKey={currentModel}
                isDisabled={blocked}
                onSelectionChange={(key) => {
                  if (key !== null && models.includes(String(key) as DemosaicDetectionModel)) {
                    edit('detection_model', String(key) as DemosaicDetectionModel);
                  }
                }}
              >
                {models.map((model) => (
                  <SelectItem key={model} id={model}>
                    {t(`settings:demosaic.detectionModelOptions.${model}`)}
                  </SelectItem>
                ))}
              </Select>
            );
          })()}
        </SettingsRow>
        {(value.cli_path.toLowerCase().includes('jasna') || status?.engine_kind === 'jasna') ? (
          <SettingsRow label={t('settings:demosaic.detectionThreshold')} description={t('settings:demosaic.detectionThresholdHelp')}>
            <div className="w-full max-w-xs min-w-0">
              <Input
                type="number"
                aria-label={t('settings:demosaic.detectionThreshold')}
                value={String(value.detection_threshold ?? 0.35)}
                isDisabled={blocked}
                isInvalid={Boolean(fieldErrors.detection_threshold)}
                hint={fieldErrors.detection_threshold || undefined}
                onChange={(next) => {
                  const parsed = Number(next);
                  if (Number.isFinite(parsed)) edit('detection_threshold', parsed);
                }}
              />
            </div>
          </SettingsRow>
        ) : null}
        <SettingsRow label={t('settings:demosaic.preset')} description={t('settings:demosaic.presetHelp')}>
          <Select
            aria-label={t('settings:demosaic.preset')}
            selectedKey={value.preset}
            isDisabled={blocked}
            onSelectionChange={(key) => {
              if (key === 'standard' || key === 'fast') edit('preset', key);
            }}
          >
            <SelectItem id="standard">{t('settings:demosaic.presetStandard')}</SelectItem>
            <SelectItem id="fast">{t('settings:demosaic.presetFast')}</SelectItem>
          </Select>
        </SettingsRow>
        <SettingsRow label={t('settings:demosaic.encoder')} description={t('settings:demosaic.encoderHelp')}>
          <Select
            aria-label={t('settings:demosaic.encoder')}
            selectedKey={value.encoder}
            isDisabled={blocked}
            onSelectionChange={(key) => {
              if (key !== null && ENCODERS.includes(String(key) as DemosaicEncoder)) {
                edit('encoder', String(key) as DemosaicEncoder);
              }
            }}
          >
            {ENCODERS.map((encoder) => (
              <SelectItem key={encoder} id={encoder}>
                {t(`settings:demosaic.encoderOptions.${encoder}`)}
              </SelectItem>
            ))}
          </Select>
        </SettingsRow>
        <SettingsRow label={t('settings:demosaic.outputSuffix')} description={t('settings:demosaic.outputSuffixHelp')}>
          <div className="w-full max-w-xs min-w-0">
            <Input
              aria-label={t('settings:demosaic.outputSuffix')}
              placeholder={t('settings:demosaic.outputSuffixPlaceholder')}
              value={value.output_suffix}
              isDisabled={blocked}
              isInvalid={Boolean(fieldErrors.output_suffix)}
              hint={fieldErrors.output_suffix || undefined}
              onChange={(next) => edit('output_suffix', next)}
            />
          </div>
        </SettingsRow>
        <SettingsRow label={t('settings:demosaic.copySubtitles')} description={t('settings:demosaic.copySubtitlesHelp')}>
          <Switch
            aria-label={t('settings:demosaic.copySubtitles')}
            isSelected={value.copy_subtitles}
            isDisabled={blocked}
            onChange={(next) => edit('copy_subtitles', next)}
          />
        </SettingsRow>
      </Rows>
      {action.busy === 'save' ? <Stack divided><TaskProgress embedded kind="gather" label={t('settings:shared.saving')} /></Stack> : null}
      {error ? <Stack divided><ErrorText>{error}</ErrorText></Stack> : null}
      <Footer>
        <Button type="submit" disabled={blocked} {...busyProps(action.busy === 'save')}>
          {t('settings:shared.saveSettings')}
        </Button>
      </Footer>
    </Section>
  );
}
