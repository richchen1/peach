import { cx } from '@/utils/cx';
import { useState, type ReactNode } from 'react';
import { Button } from '@/components/base/buttons/button';
import { errorMessage } from '../../api';
import { ModalFrame, ModalHeader } from './modal-frame';
import { NavigationOrderRows } from './navigation-order';
import { Note } from './note';
import { busyProps } from '../settings/use-action';
import { t } from '../../i18n';

const naturalCollator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

function sortIdsByNaturalName(items: readonly { id: string; name: string }[]): string[] {
  return [...items]
    .sort((a, b) => naturalCollator.compare(a.name, b.name) || naturalCollator.compare(a.id, b.id))
    .map(item => item.id);
}

/** 对象顺序先在弹层内调整，保存时由对象自己的端点一次写入。 */
export function ObjectOrderDialog({ title, items, save, close, dropOnRow, pending, loadFailure, sortByNameLabel }: {
  title: string; items: { id: string; name: string }[];
  save(keys: string[], sortedByName?: boolean): Promise<void>; close(): void; dropOnRow?: boolean; pending?: boolean; loadFailure?: ReactNode;
  sortByNameLabel?: string;
}) {
  const [editedKeys, setKeys] = useState<string[]>();
  const [sortedByName, setSortedByName] = useState(false);
  const keys = editedKeys ?? items.map(row => row.id);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState('');
  const submit = async () => {
    setSaving(true);
    setProblem('');
    try { await (sortedByName ? save(keys, true) : save(keys)); close() }
    catch (cause) { setProblem(errorMessage(cause)); setSaving(false) }
  };
  return <ModalFrame isOpen onOpenChange={open => { if (!open && !saving) close() }} width="form" label={title}>
    <div className="flex min-h-0 flex-col">
      <ModalHeader title={title} onClose={close} closeDisabled={saving} />
      <div data-modal-body="footer" data-modal-content="" className="overflow-y-auto" inert={saving}>
        {pending ? <div data-skeleton="object-order" role="status" aria-label={t('shell:spinner.loading')} className="flex flex-col gap-2">
          {['w-36', 'w-44', 'w-28', 'w-40'].map(width => <div key={width} className="flex h-10 items-center gap-3 px-3" aria-hidden="true">
            <span className="skeleton-sheen size-4 rounded-sm" /><span className={cx('skeleton-sheen h-3.5 rounded-sm', width)} />
          </div>)}
        </div> : loadFailure || <>
          {sortByNameLabel ? (
            <div className="mb-3 flex justify-end">
              <Button variant="secondary" size="small" disabled={items.length < 2}
                data-order-sort-name="" onClick={() => { setKeys(sortIdsByNaturalName(items)); setSortedByName(true); }}>
                {sortByNameLabel}
              </Button>
            </div>
          ) : null}
          <NavigationOrderRows reset={false} dropOnRow={dropOnRow} order={{ label: title, keys, defaults: [], commit: next => { setKeys(next); setSortedByName(false); } }}
            labels={Object.fromEntries(items.map(row => [row.id, row.name]))} />
        </>}
      {problem ? <Note tone="error">{problem}</Note> : null}
      </div>
      <footer data-modal-footer="actions">
        <Button variant="secondary" disabled={saving} onClick={close}>{t('shell:shared.cancel')}</Button>
        <Button disabled={pending || Boolean(loadFailure)} {...busyProps(saving)} onClick={() => void submit()}>{t('shell:objectOrder.save')}</Button>
      </footer>
    </div>
  </ModalFrame>;
}
