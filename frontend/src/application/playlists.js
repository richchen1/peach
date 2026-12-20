/* playlists 域控制器：本域状态与动作，启动由 Application 的生命周期统一安装。 */
import { pageOpens, playlistsRevision, state, writeShell } from './../shell/index';
import { buildBars, catalogState, homePath } from './catalog.js';
import { navigationState, openRoutedPage } from './navigation.js';
import { enterManagementSurface, showHomeSurfaces, showManagementBody } from './layout.js';
import { openEntity } from './entity.js';
import { $, api } from '../core';
import { openAddToPlaylistDialog, openSavePlaylistDialog } from '../react/playlists/playlist-dialogs';
import { refreshPlaylists } from '../react/playlists/playlists';
import { disposeStage, openPlaylist } from './media.js';
import { receiptsState } from './receipts.js';
import { releaseHoverPreviews } from './../card-art/hover';
import { managedEntry } from './../history/managed';
import { settingsPath } from '../history';
import { t } from '../i18n';
export const playlistsState = { playlistWrite: undefined };

export function openTasteSignal(kind,name){
  if(kind==='tag'){
    writeShell({state:{...state,tag:name,tag_match:'all',creator:'',studio:'',q:'',state:'',orient:''}});
    catalogState.clearSearchField();navigationState.route(homePath());showHomeSurfaces();buildBars();return
  }
  openEntity(kind,name);
}

export async function saveMixAsPlaylist({title,count,save}){
  const {confirmed,result}=await openSavePlaylistDialog({title,count,save});
  if(!confirmed)return;
  await openPlaylist(result.id,result.current_asset_id,true);
  receiptsState.actionReceipt(t('shell:playlistDialog.saved'),{undo:async()=>{
    await playlistsState.playlistWrite({action:'delete',id:result.id});openRoutedPage('/playlists');
  }});
}

const naturalCollator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

function sortIdsByNaturalName(ids) {
  const names = new Map();
  for (const id of ids) {
    const card = document.querySelector(`#grid [data-media-card][data-id="${id}"]`);
    const label = (card?.getAttribute('aria-label') || card?.querySelector('[data-card-title]')?.textContent || card?.textContent || '').trim();
    names.set(id, label);
  }
  return [...ids].sort((a, b) => naturalCollator.compare(names.get(a) || '', names.get(b) || '') || a - b);
}

export async function openAddItemsToPlaylist(ids, { onDone } = {}) {
  const uniqueIds = sortIdsByNaturalName([...new Set(ids)].filter(id => Number.isFinite(id)));
  if (!uniqueIds.length) return;
  const lists = (await api('/api/playlists')).items || [];
  const { confirmed, result } = await openAddToPlaylistDialog({
    lists,
    add: async ({ name, chosen }) => {
      const created = name
        ? (await playlistsState.playlistWrite({ action: 'create', name, asset_ids: uniqueIds })).playlist
        : null;
      const added = [];
      for (const id of chosen) {
        const before = new Set(((await api(`/api/playlist?id=${id}`)).items || []).map(row => row.id));
        await playlistsState.playlistWrite({ action: 'add', id, asset_ids: uniqueIds });
        added.push({ id, assetIds: uniqueIds.filter(assetId => !before.has(assetId)) });
      }
      return { created, added };
    },
  });
  if (!confirmed) return;
  await refreshPlaylists();
  if (onDone) await onDone();
  const total = (result.created ? 1 : 0) + result.added.length;
  receiptsState.actionReceipt(t('shell:playlistDialog.added', { count: total }), {
    undo: async () => {
      for (const entry of result.added) {
        for (const assetId of entry.assetIds) {
          await playlistsState.playlistWrite({ action: 'remove', id: entry.id, asset_id: assetId });
        }
      }
      if (result.created) await playlistsState.playlistWrite({ action: 'delete', id: result.created.id });
      await refreshPlaylists();
    },
  });
}

export async function openAddToPlaylist(item){
  return openAddItemsToPlaylist([item.id]);
}

export function rereadPlaylists(){
  releaseHoverPreviews();disposeStage(false);enterManagementSurface();
  const entry=managedEntry($('#stats'));
  if(entry?.path!=='/playlists'||!entry.host.isConnected){writeShell({pageOpens:pageOpens+1});return}
  showManagementBody({manage:false});
  writeShell({playlistsRevision:playlistsRevision+1});
}

export function routeReview(params){
  const query = new URLSearchParams(location.search);
  for(const key of ['category','queue']){
    if(params[key])query.set(key,params[key]);else query.delete(key);
  }
  navigationState.route('/review'+(query.size?'?'+query:''));
}

export function openConfigurationSection(section){
  writeShell({configurationRequestedSection:section});
  navigationState.navigatePath(settingsPath(section));
}

export function installPlaylists14() {
playlistsState.playlistWrite = body=>api('/api/playlist',{method:'POST',body:JSON.stringify(body)});
}
