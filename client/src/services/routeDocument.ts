import i18n from '@/i18n';

/** Route documents for the editor: the same declarative JSON the navigator reads. */

export interface Checkpoint { name: string; province: string; region: string; x: number; y: number }

export interface RoutePoint {
  x: number;
  y: number;
  radius: number;
  jump: boolean;
  action?: string;
  params?: Record<string, unknown>;
}

export interface RouteDocument {
  schema_version: 3;
  id: string;
  title: string;
  map: string;
  start_radius: number;
  timeout: number;
  teleport?: Checkpoint;
  points: RoutePoint[];
}

export interface RecordingEvent { kind: string; index: number; heading?: number; key?: string; hold?: number }

export interface Recording {
  map: string;
  state: 'starting' | 'recording' | 'paused' | 'lost' | 'waiting_focus' | 'finished' | 'failed';
  message: string;
  started_at: string;
  pose: { x: number; y: number; heading: number | null } | null;
  samples: [number, number][];
  events: RecordingEvent[];
}

// Label and hint resolve at access time so a language switch reaches the editor without a reload.
const actionDef = (id: string, name: string, color: string) => ({
  id,
  color,
  get label() { return i18n.t(`routeEditor.action.${name}.label`); },
  get hint() { return i18n.t(`routeEditor.action.${name}.hint`); },
});

export const ACTIONS = [
  actionDef('', 'pass', ''),
  actionDef('teleport', 'teleport', '#7c6cf0'),
  actionDef('wait', 'wait', '#c28a2c'),
  actionDef('collect', 'collect', '#3f9d6a'),
  actionDef('insect', 'insect', '#7aa23a'),
  actionDef('fishing', 'fishing', '#2f8fc4'),
  actionDef('bottle', 'bottle', '#4aa8a8'),
  actionDef('macro', 'macro', '#d0567a'),
  actionDef('key', 'key', '#8a7f73'),
];

/** Actions the agent accepts for user routes; keep in step with USER_ACTIONS in route_test.py. */
export const SUPPORTED_ACTIONS: ReadonlySet<string> = new Set(ACTIONS.map((action) => action.id));

export const macroOptions = (): [string, string][] =>
  ['starsea_fall', 'zhaoxi_attack'].map((id) => [id, i18n.t(`routeEditor.macroName.${id}`)]);

export const routeKeys = (): [string, string][] => [
  ...['interact', 'jump', 'falling', 'attack', 'capture', 'bell', 'ability_use', 'sub_ability']
    .map((id): [string, string] => [id, i18n.t(`routeEditor.keyName.${id}`)]),
  ...Array.from({ length: 8 }, (_, index): [string, string] => [`ability_${index+1}`, i18n.t('routeEditor.keyName.quickAbility', { n: index+1 })]),
];

// Daily-task actions that appear in built-in routes but need setup from their task.
const TASK_ACTIONS = new Set(['fishing_star', 'photo', 'place', 'music', 'chat', 'delivery', 'animal', 'minigame']);

export function actionMeta(id = '') {
  return ACTIONS.find((item) => item.id === id)
    ?? { id, label: TASK_ACTIONS.has(id) ? i18n.t(`routeEditor.taskAction.${id}`) : id, color: '#8a7f73', hint: i18n.t('routeEditor.action.builtinOnly') };
}

const DEFAULT_PARAMS: Record<string, Record<string, unknown>> = {
  wait: { seconds: 3 },
  insect: { count: 1 },
  fishing: { cast_count: 3 },
  macro: { id: 'starsea_fall' },
  key: { key: 'interact', hold: 0.1, times: 1 },
};

/** Switch a point's action, keeping nothing from the old one that no longer applies. */
export function withAction(point: RoutePoint, action: string): RoutePoint {
  const next: RoutePoint = { x: point.x, y: point.y, radius: point.radius, jump: point.jump };
  if (!action) return next;
  next.action = action;
  next.params = { ...DEFAULT_PARAMS[action] };
  // Stopping to act needs a tighter arrival than passing through.
  next.radius = Math.min(point.radius, 0.5);
  return next;
}

export function newRouteId() {
  return `route_${Date.now().toString(36)}`;
}

export function newRoute(map: string, title: string): RouteDocument {
  return { schema_version: 3, id: newRouteId(), title, map, start_radius: 6, timeout: 900, points: [] };
}

function perpendicular(point: [number, number], start: [number, number], end: [number, number]) {
  const dx = end[0]-start[0];
  const dy = end[1]-start[1];
  const length = Math.hypot(dx, dy);
  if (!length) return Math.hypot(point[0]-start[0], point[1]-start[1]);
  return Math.abs(dy*point[0]-dx*point[1]+end[0]*start[1]-end[1]*start[0])/length;
}

/** Douglas–Peucker over indices; the ends of each stretch always stay. */
function keepIndices(samples: [number, number][], from: number, to: number, tolerance: number, kept: Set<number>) {
  const stack: [number, number][] = [[from, to]];
  while (stack.length) {
    const [start, end] = stack.pop()!;
    let farthest = -1;
    let distance = tolerance;
    for (let index = start+1; index < end; index++) {
      const current = perpendicular(samples[index], samples[start], samples[end]);
      if (current > distance) {
        distance = current;
        farthest = index;
      }
    }
    if (farthest >= 0) {
      kept.add(farthest);
      stack.push([start, farthest], [farthest, end]);
    }
  }
}

// Same bound the route key action accepts.
const MAX_KEY_TIMES = 50;

function eventPoint(event: RecordingEvent): Partial<RoutePoint> {
  switch (event.kind) {
    case 'jump': return { jump: true };
    case 'interact':
    case 'collect': return { action: 'collect', params: {}, radius: 0.5 };
    case 'wait': return { action: 'wait', params: { seconds: 3 }, radius: 0.5 };
    case 'fall': return { action: 'macro', params: { id: 'starsea_fall' }, radius: 0.5 };
    case 'fishing': return { action: 'fishing', radius: 0.5, params: {
      cast_count: 3, ...(event.heading === undefined ? {} : { facing_heading: event.heading }) } };
    case 'teleport': return { action: 'teleport', params: {}, radius: 1 };
    case 'key': return { action: 'key', params: { key: event.key, hold: event.hold ?? 0.1, times: 1 }, radius: 0.5 };
    default: return { radius: 0.6 };
  }
}

/** Turn a raw recording into editable points. Pressed keys always keep their position. */
export function pointsFromRecording(recording: Pick<Recording, 'samples' | 'events'>, tolerance: number): RoutePoint[] {
  const { samples, events } = recording;
  if (!samples.length) return [];
  const anchors = [...new Set([0, samples.length-1, ...events.map((event) => event.index)])]
    .filter((index) => index >= 0 && index < samples.length).sort((a, b) => a-b);
  const kept = new Set(anchors);
  for (let index = 0; index+1 < anchors.length; index++) keepIndices(samples, anchors[index], anchors[index+1], tolerance, kept);
  const byIndex = new Map<number, RecordingEvent[]>();
  for (const event of events) byIndex.set(event.index, [...byIndex.get(event.index) ?? [], event]);
  const points: RoutePoint[] = [];
  for (const index of [...kept].sort((a, b) => a-b)) {
    const [x, y] = samples[index];
    const base: RoutePoint = { x, y, radius: 1, jump: false };
    const marks = byIndex.get(index) ?? [];
    const jump = marks.some((mark) => mark.kind === 'jump');
    const actions = marks.filter((mark) => mark.kind !== 'jump');
    if (!actions.length) {
      points.push({ ...base, jump });
      continue;
    }
    // Several marks at one sample still run in the order they were pressed.
    actions.forEach((mark, position) => points.push({ ...base, ...eventPoint(mark), jump: jump && position === 0 }));
  }
  // Repeats at one spot become one point: interact presses are one collect,
  // which loops itself, and equal taps of a key (attacks, say) one key press
  // counted several times.
  const merged: RoutePoint[] = [];
  for (const point of points) {
    const previous = merged[merged.length-1];
    const near = previous && Math.hypot(point.x-previous.x, point.y-previous.y) < 1;
    if (near && point.action === 'collect' && previous.action === 'collect') continue;
    if (near && point.action === 'key' && previous.action === 'key' && !point.jump
      && point.params?.key === previous.params?.key && point.params?.hold === previous.params?.hold
      && Number(previous.params?.times) < MAX_KEY_TIMES) {
      previous.params = { ...previous.params, times: Number(previous.params?.times)+1 };
      continue;
    }
    merged.push(point);
  }
  return merged;
}

export function routeLength(points: RoutePoint[]) {
  let total = 0;
  for (let index = 1; index < points.length; index++) {
    if (points[index].action === 'teleport') continue;
    total += Math.hypot(points[index].x-points[index-1].x, points[index].y-points[index-1].y);
  }
  return total;
}

export interface RouteIssue { level: 'error' | 'warn'; text: string; index?: number }

// Beyond this a straight walk between two points is almost certainly a missing teleport.
const LONG_LEG = 120;

/** What would stop the route, in terms the user can fix from the editor. */
export function routeIssues(route: RouteDocument, bounds?: { width: number; height: number }): RouteIssue[] {
  const issues: RouteIssue[] = [];
  if (!route.points.length) return [{ level: 'error', text: i18n.t('routeEditor.issue.noPoints') }];
  if (route.points.length > 1000) issues.push({ level: 'error', text: i18n.t('routeEditor.issue.tooMany') });
  if (!route.teleport) issues.push({ level: 'warn', text: i18n.t('routeEditor.issue.noTeleport') });
  route.points.forEach((point, index) => {
    if (bounds && (point.x < 0 || point.y < 0 || point.x > bounds.width || point.y > bounds.height)) {
      issues.push({ level: 'error', index, text: i18n.t('routeEditor.issue.outOfMap', { n: index+1 }) });
    }
    const action = point.action ?? '';
    if (!SUPPORTED_ACTIONS.has(action)) {
      issues.push({ level: 'error', index, text: i18n.t('routeEditor.issue.builtinAction', { n: index+1, action: actionMeta(action).label }) });
    }
    if (action === 'teleport' && !point.params?.checkpoint) {
      issues.push({ level: 'error', index, text: i18n.t('routeEditor.issue.teleportNeeded', { n: index+1 }) });
    }
    const previous = route.points[index-1];
    if (previous && action !== 'teleport' && Math.hypot(point.x-previous.x, point.y-previous.y) > LONG_LEG) {
      issues.push({ level: 'warn', index, text: i18n.t('routeEditor.issue.farLeg', { from: index, to: index+1 }) });
    }
  });
  return issues;
}

/** Checks an imported file before it enters the editor. */
export function parseRouteFile(text: string): RouteDocument {
  const value = JSON.parse(text.replace(/^﻿/, ''));
  if (!value || !Array.isArray(value.points) || typeof value.map !== 'string') throw new Error(i18n.t('routeEditor.parse.notRouteFile'));
  const points = value.points.map((point: RoutePoint) => {
    if (!Number.isFinite(point?.x) || !Number.isFinite(point?.y)) throw new Error(i18n.t('routeEditor.parse.badPoint'));
    return { ...point, radius: Number.isFinite(point.radius) ? point.radius : 1, jump: point.jump === true };
  });
  return { schema_version: 3, start_radius: 6, timeout: 900, ...value, id: newRouteId(),
    title: typeof value.title === 'string' && value.title ? value.title : i18n.t('routeEditor.parse.importedTitle'), points };
}
