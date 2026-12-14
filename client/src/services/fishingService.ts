import { create } from 'zustand';
import { toast } from 'sonner';
import { useAppStore } from '@/stores/appStore';
import { normalizeAgentConfigs, type SelectedTask } from '@/types/interface';
import {
  connectPreferredController,
  requiresUnlockedWorkstation,
  resolvePreferredController,
} from '@/utils/controller';
import { computeResourcePaths } from '@/utils/resourcePath';
import { generateTaskPipelineOverride } from '@/utils/pipelineOverride';
import { buildPiEnvVars } from '@/utils/piEnv';
import i18n, { getInterfaceLangKey } from '@/i18n';
import { isTauri } from '@/utils/paths';
import { focusWindow } from '@/utils/windowUtils';
import { startGlobalCallbackListener, waitForCtrlResult, waitForResResult, waitForTaskResult } from '@/components/connection/callbackCache';
import { maaService } from './maaService';
import { dailyWindowReserved, reserveDailyWindow } from './explorationService';
import { stopInstanceTasks } from './taskStopService';

const INSTANCE_ID = 'maapetit-fishing';
type Status = 'idle' | 'starting' | 'fishing' | 'stopping';
export const useFishingStore = create<{ status: Status }>(() => ({ status: 'idle' }));

let pending: Promise<void> | null = null;
let cancellation: AbortController | null = null;

export function fishingBusy() {
  return pending !== null;
}

export function stopFishing() {
  if (!pending) return;
  useFishingStore.setState({ status: 'stopping' });
  cancellation?.abort();
}

/**
 * One fishing session at the current spot. It takes the window like a daily run,
 * so the assist features pause and resume by themselves afterwards.
 */
export function startFishing(): Promise<void> {
  if (pending) return pending;
  const abort = new AbortController();
  cancellation = abort;
  useFishingStore.setState({ status: 'starting' });
  pending = run(abort.signal).finally(() => {
    pending = null;
    cancellation = null;
    useFishingStore.setState({ status: 'idle' });
  });
  return pending;
}

async function run(signal: AbortSignal) {
  let release: (() => void) | undefined;
  let created = false;
  let submitted = false;
  const label = i18n.t('studioService.labelFishing');
  const taskLabel = i18n.t('studioService.labelFishingTask');
  const check = () => { if (signal.aborted) throw new Error(i18n.t('studioService.stopped', { label })); };
  try {
    if (!isTauri()) throw new Error(i18n.t('studioService.desktopOnly', { label }));
    const state = useAppStore.getState();
    const busy = i18n.t('studioService.busy', { label });
    if (dailyWindowReserved() || state.instances.some((instance) => instance.isRunning)) throw new Error(busy);
    const pi = state.projectInterface;
    const activeInstance = state.instances.find((item) => item.id === state.activeInstanceId);
    const preferredName = state.activeInstanceId
      ? state.selectedController[state.activeInstanceId]
      : undefined;
    const controller = resolvePreferredController(
      pi?.controller ?? [],
      preferredName || activeInstance?.controllerName,
    );
    const resource = pi?.resource[0];
    if (!pi || !controller || !resource) throw new Error(i18n.t('studioService.noResources'));
    if (requiresUnlockedWorkstation(controller.type) && await maaService.isWorkstationLocked()) {
      throw new Error(i18n.t('studioService.unlockDesktop', { label }));
    }
    check();
    release = await reserveDailyWindow();
    check();
    const backend = await maaService.getAllStates();
    if (!backend) throw new Error(i18n.t('studioService.noState'));
    if (Object.values(backend.instances).some((item) => item.isRunning)) throw new Error(busy);
    if (!state.maaInitialized) await maaService.init();
    await startGlobalCallbackListener();
    check();
    await maaService.createInstance(INSTANCE_ID);
    created = true;
    const connection = await connectPreferredController(controller, activeInstance?.savedDevice, {
      mode: state.hdrCaptureMode,
      brightness: state.hdrBrightness,
    });
    if (!connection) throw new Error(i18n.t('studioService.openGameFirst'));
    const ctrlId = await maaService.connectController(INSTANCE_ID, connection.config);
    state.registerCtrlIdName(INSTANCE_ID, ctrlId, connection.deviceName, connection.targetType);
    if (await waitForCtrlResult(ctrlId) !== 'succeeded') throw new Error(i18n.t('studioService.connectFailed'));
    check();
    const resources = await maaService.loadResource(INSTANCE_ID, computeResourcePaths(resource, controller, state.basePath));
    const loaded = await Promise.all(resources.map((value) => waitForResResult(value, 60000)));
    if (!resources.length || loaded.some((result) => result !== 'succeeded')) throw new Error(i18n.t('studioService.resourceFailed', { label }));
    check();
    const task: SelectedTask = { id: INSTANCE_ID, taskName: 'current_fishing', enabled: true, expanded: false, optionValues: {} };
    const definition = { ...pi, task: [...pi.task, { name: 'current_fishing', label: taskLabel, entry: 'MaaPetit_Fishing' }] };
    const envs = buildPiEnvVars({ projectInterface: pi, controllerName: controller.name, resourceName: resource.name,
      language: state.language, maaVersion: state.maaVersion,
      translations: state.interfaceTranslations[getInterfaceLangKey(state.language)] });
    state.registerEntryTaskName('MaaPetit_Fishing', taskLabel);
    submitted = true;
    const ids = await maaService.startTasks(INSTANCE_ID, [{ entry: 'MaaPetit_Fishing', task_name: 'current_fishing', selected_task_id: INSTANCE_ID,
      pipeline_override: generateTaskPipelineOverride(task, definition, controller.name, resource.name, state.globalOptionValues) }],
    normalizeAgentConfigs(pi.agent), state.basePath, state.tcpCompatMode, envs, { name: controller.name, type: controller.type });
    ids.forEach((value) => state.registerTaskIdName(value, taskLabel));
    if (ids.length !== 1) throw new Error(i18n.t('studioService.submitFailed', { label }));
    useFishingStore.setState({ status: 'fishing' });
    const outcome = await waitForTaskResult(ids[0], { signal });
    check();
    if (outcome !== 'succeeded') throw new Error(i18n.t('studioService.incomplete', { label }));
    toast.success(i18n.t('studioService.done', { label }));
  } catch (error) {
    if (!signal.aborted) toast.error(String(error instanceof Error ? error.message : error));
  } finally {
    try {
      if (submitted && !await stopInstanceTasks(INSTANCE_ID)) toast.error(i18n.t('studioService.notStopped', { label }));
      if (created) await maaService.destroyInstance(INSTANCE_ID);
    } catch (error) {
      toast.error(String(error instanceof Error ? error.message : error));
    }
    release?.();
    if (submitted) await focusWindow().catch(() => {});
  }
}
