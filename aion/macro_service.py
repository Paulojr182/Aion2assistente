"""Background worker for the focused macro feature; UI remains responsive."""
import threading,time
from collections import deque
from .macro_loop import MacroLoop,SnapshotUnavailable
from .activities import ActivityPolicy
from .activity_adapter import ActivityAdapter,LiveActivityDispatcher,LiveActivityObserver
from .native_player import RegistryChanged
from .name_pool import NamePoolChanged
from pathlib import Path
import json
import re
import unicodedata
from difflib import SequenceMatcher


DEFAULT_COMBO = ((1, 1.0), (2, 1.0), (3, 1.0))


def parse_combo(text):
    """'1:0.8, 3:1.2, 2' -> ((1,0.8),(3,1.2),(2,1.0)). Slots 1..8; espera em segundos (padrao 1.0)."""
    combo = []
    for part in str(text or '').replace(';', ',').split(','):
        part = part.strip()
        if not part: continue
        slot, _, wait = part.partition(':')
        try:
            s = int(slot.strip()); w = float(wait.strip()) if wait.strip() else 1.0
        except ValueError:
            continue
        if 1 <= s <= 8: combo.append((s, max(0.1, min(30.0, w))))
    return tuple(combo)


def _parse_options():
    try:
        p = Path(__file__).resolve().parent.parent / 'data' / 'profile.json'
        if p.is_file():
            opts = json.loads(p.read_text(encoding='utf-8')).get('options', {})
            center = None
            if opts.get('combat_positions'):
                try:
                    center = tuple(float(x.strip()) for x in opts['combat_positions'].split(','))
                except Exception:
                    center = None
            radius = None
            if opts.get('circle_radius_m'):
                try:
                    radius = float(opts['circle_radius_m']) * 100.0
                except Exception:
                    radius = None
            combat_names = [x.strip() for x in opts.get('combat_targets', '').split(',') if x.strip()]
            combo = parse_combo(opts.get('combat_combo', '')) if opts.get('combat_style') == 'combo' else ()
            gather_names = [x.strip() for x in opts.get('gather_targets', '').split(',') if x.strip()]
            waypoints = []
            for part in opts.get('gather_waypoints', '').split(';'):
                try:
                    pt = tuple(float(v) for v in part.split(','))
                    if len(pt) == 3: waypoints.append(pt)
                except ValueError:
                    pass
            try:
                stamina = max(0.0, min(1.0, float(opts.get('flight_min_stamina_pct', 70)) / 100.0))
            except Exception:
                stamina = 0.70
            return {'raw_options': opts, 'center': center, 'radius': radius, 'flight_min_stamina': stamina, 'combo': combo,
                    'combat_names': combat_names, 'gather_names': gather_names, 'waypoints': waypoints,
                    'waypoint_map': opts.get('gather_waypoint_map') or None,
                    'ground_only': bool(opts.get('gather_ground_only')),
                    'visual_map': bool(opts.get('gather_visual_map')),
                    'map_click': bool(opts.get('gather_map_click', True)),
                    'quest_slots': sorted(int(slot) for slot in opts.get('quest_titles', {})
                                          if slot in ('1', '2', '3', '4', '5'))
                                   if isinstance(opts.get('quest_titles'), dict)
                                   else [int(x) for x in str(opts.get('quest_slots', '')).split(',') if x.strip().isdigit()],
                    'quest_titles': opts.get('quest_titles') or {},
                    'combat_exclude': bool(opts.get('combat_exclude_targets')),
                    'gather_exclude': bool(opts.get('gather_exclude_targets'))}
    except Exception:
        pass
    return {'center': None, 'radius': None, 'flight_min_stamina': 0.70, 'combo': (), 'combat_names': [], 'gather_names': [],
            'combat_exclude': False, 'gather_exclude': False}


class MacroService:
    def __init__(self,factory,*,interval=0.12,foreground=lambda: True):
        self.factory=factory;self.interval=interval
        self.foreground = foreground
        self.desired=threading.Event();self.closing=threading.Event()
        self.lock=threading.Lock();self.thread=None;self.mode='combat';self.request_generation=0
        self.backend=None
        self._shugo_entry_deadline = 0.0
        self._shugo_combat_until = 0.0
        self.scan_lock = threading.Lock()
        self.scans = {}
        self.defense_attacker = ''
        self.defense_expected_target = None
        self.defense_visual = False
        self.defense_identity = None
        self.defense_deadline = 0.0
        self.defense_missing_since = None
        self.defense_select_attempts = 0
        self.defense_next_select = 0.0
        self.defense_watch_until = 0.0
        self.defense_sample = None
        self.status={'connected':False,'running':False,'routine':'combat','state':'initializing',
                     'defense_supported':True,'defense_watch_supported':7,
                     'message':'Validando a conexão com o jogo…'}

    def update(self,**values):
        with self.lock:self.status.update(values)

    def get_status(self):
        with self.lock:
            status = {**self.status, 'requested_running': self.desired.is_set(), 'requested_routine': self.mode}
        status['window_foreground'] = bool(self.foreground()) if status.get('connected') else None
        return status

    def read_quest_marker(self, backend, snapshot):
        target = snapshot.target
        result = {'mob': target.label, 'identity': target.identity, 'marked': None}
        try:
            result['marked'] = backend.reader.quest_target_marker(snapshot)
        except (AttributeError, OSError, ValueError, RuntimeError) as exc:
            result['error'] = str(exc)
        self.update(quest_target_check=result)
        return result['marked']

    def poll_scan(self, scope):
        with self.scan_lock:
            if scope in self.scans:
                result = self.scans[scope]
                if result is None:
                    return {'pending': True}
                del self.scans[scope]
                return result
            self.scans[scope] = None

        def run():
            try:
                result = self.scan_targets(scope)
            except Exception as exc:
                result = {'scan_error': str(exc)}
            with self.scan_lock:
                self.scans[scope] = result

        threading.Thread(target=run, name='AionTargetScan', daemon=True).start()
        return {'pending': True}

    def scan_targets(self, scope=None):
        backend = self.backend
        if backend is None or not hasattr(backend, 'reader'):
            return {'monsters': [], 'gatherables': []}
        reader = backend.reader
        radius = _parse_options().get('radius') or 10000.0
        return {
            'monsters': self._scan_monsters(reader, radius) if scope != 'gathering' else [],
            'gatherables': self._scan_gatherables(reader, radius) if scope != 'combat' else [],
        }

    def _scan_gatherables(self, reader, radius):
        gather_radius = max(radius, 20000.0)
        gatherables = []
        from .friendly_names import resolve_gather_name
        report = reader.gather_sources()
        for t in report.get('targets', ()):
            raw_name = t.get('source', {}).get('name')
            dist = t.get('distance_engine_units', 0.0)
            if raw_name and dist <= gather_radius:
                disp_name = resolve_gather_name(raw_name)
                if disp_name not in gatherables:
                    gatherables.append(disp_name)

        return gatherables

    def _scan_monsters(self, reader, radius):
        monsters = []
        from .friendly_names import resolve_monster_name
        with reader.process(33554432) as process:
            from .native_player import observe_player, ObjectRegistry
            from .reflection_fields import ReflectionSchema
            from .native_positions import actor_position
            from .native_scene import observe_scene
            from .native_npc import read_cached_npc
            import math
            player = observe_player(process, reader.roots)
            if player.get('player_present'):
                registry = ObjectRegistry(process, reader.roots)
                pawn = registry.object(player['roles']['player']['address'])
                schema = ReflectionSchema(registry, max_bytes=524288)
                pos_info = actor_position(registry, schema, pawn)
                p_pos = pos_info.get('position')
                scene = observe_scene(process, reader.roots, report_limit=512, known_keys_only=True, class_filter='BPCh_NpcBase_C')
                seen = set()
                mob_radius = max(radius, 15000.0)
                for collection in scene.get('collections', ()):
                    for entry in collection.get('entries', ()):
                        identity = (entry['index'], entry['serial'])
                        if identity in seen:
                            continue
                        seen.add(identity)
                        try:
                            actor = registry.resolve_pair(*identity)
                            if actor is None:
                                continue
                            actor_pos = actor_position(registry, schema, actor)
                            a_pos = actor_pos.get('position')
                            if p_pos and a_pos:
                                d = math.hypot(p_pos[0] - a_pos[0], p_pos[1] - a_pos[1])
                                if d > mob_radius:
                                    continue
                            defn = read_cached_npc(registry, schema, actor, reader.npc_layout, reader.npc_enums)
                            if defn.get('base_definition_attackable'):
                                internal = defn.get('internal_name', {}).get('base', '')
                                res = defn.get('resource_name', {}).get('base', '')
                                lvl = defn.get('level')
                                m_label = resolve_monster_name(internal, res, lvl)
                                if m_label and m_label not in monsters:
                                    monsters.append(m_label)
                        except Exception:
                            pass
        return monsters


    # --- farm de coleta (chao + alto) usado pelo painel -------------------------------------
    def _farm_alive(self):
        t = getattr(self, '_farm_thread', None)
        return t is not None and t.is_alive()

    def _farm_tick(self, backend, active, position):
        with self.lock: generation = self.request_generation
        if active and not self._farm_alive():
            self._farm_start(backend, generation)
        message = getattr(self, '_farm_message', '') or 'Iniciando a coleta…'
        running = active and self._farm_alive()
        stats = getattr(getattr(self, '_farm_routine', None), 'stats', {}) or {}
        if not active and not self._farm_alive():
            message = 'Coleta parada.'
        self.update(connected=True, running=running, routine='gathering',
                    state='gathering' if running else ('stopping' if self._farm_alive() else 'stopped'),
                    message=message, player_position=position, macro_active=False, farm_stats=dict(stats))

    def shugo_status(self):
        backend = self.backend
        if backend is None:
            return {'stage': 'disconnected', 'visible': ()}
        include_arena = time.monotonic() < getattr(self, '_shugo_entry_deadline', 0)
        try:
            state = backend.reader.shugo_state(include_arena=include_arena)
        except Exception:
            with self.lock:
                if self.mode == 'shugo':
                    self.desired.clear()
            raise
        with self.lock:
            if self.mode == 'shugo' and self.desired.is_set():
                now = time.monotonic()
                if (now < self._shugo_entry_deadline and now < self._shugo_combat_until
                        and state.get('arena_panel') == 'active' and state.get('stage') == 'closed'):
                    self._shugo_combat_until = now + 3
                else:
                    self.desired.clear()
            state['combat_running'] = self.mode == 'shugo' and (
                self.desired.is_set() or self.status.get('running', False))
        return state

    def shugo_start_combat(self):
        state = self.shugo_status()
        if state.get('stage') != 'closed' or state.get('arena_panel') != 'active':
            return {'combat_started': False}
        with self.lock:
            if (time.monotonic() >= getattr(self, '_shugo_entry_deadline', 0)
                    or self.desired.is_set() or self.status.get('running')
                    or self.status.get('state') == 'error'):
                return {'combat_started': False}
            self.mode = 'shugo'
            self.request_generation += 1
            self._shugo_combat_until = time.monotonic() + 3
            self.desired.set()
        return {'combat_started': True}

    def shugo_enter(self):
        from .shugo_schedule import enter_merchants_event
        from .shugo_state import foreground_card_click

        backend = self.backend
        if backend is None or self.desired.is_set() or self.get_status().get('running'):
            raise RuntimeError('Conecte ao jogo e pause a rotina antes de entrar no Shugo.')
        reader = backend.reader
        confirmed = enter_merchants_event(
            reader.shugo_state, lambda x, y: foreground_card_click(reader.window, x, y),
            lambda: backend.collect(backend.snapshot()),
        )
        if confirmed:
            self._shugo_entry_deadline = time.monotonic() + 900
        return {'entry_confirmation_sent': confirmed}

    def shugo_select_cards(self, *, redeem=False):
        from .shugo_result import open_merchants_rewards
        from .shugo_state import confirm_reward_selection, foreground_card_click, select_reward_cards

        backend = self.backend
        if backend is None or self.desired.is_set() or self.get_status().get('running'):
            raise RuntimeError('Conecte ao jogo e pause a rotina antes de selecionar as cartas.')
        reader = backend.reader
        if redeem and reader.shugo_state()['stage'] == 'event_result':
            open_merchants_rewards(reader.shugo_state, lambda: backend.collect(backend.snapshot()))
        cards = select_reward_cards(reader.shugo_state, lambda x, y: foreground_card_click(reader.window, x, y))
        confirmed = False
        if redeem:
            confirmed = confirm_reward_selection(reader.shugo_state, lambda: backend.collect(backend.snapshot()))
        return {'selected_cards': cards, 'reward_confirmation_closed': confirmed}

    def shugo_exit(self):
        from .shugo_state import confirm_shugo_exit

        backend = self.backend
        if backend is None or self.desired.is_set() or self.get_status().get('running'):
            raise RuntimeError('Conecte ao jogo e pause a rotina antes de sair do Shugo.')
        return {'exit_confirmation_closed': confirm_shugo_exit(
            backend.reader.shugo_state, lambda: backend.collect(backend.snapshot()),
        )}

    def shugo_finish(self):
        from .shugo_state import await_shugo_exit

        backend = self.backend
        if backend is None or self.desired.is_set() or self.get_status().get('running'):
            raise RuntimeError('Conecte ao jogo e pause a rotina antes de finalizar o Shugo.')
        state = backend.reader.shugo_state()
        if state['stage'] != 'event_result' or not state.get('merchants_result'):
            raise RuntimeError('Abra o resultado dos Comerciantes Shugo para finalizar o evento.')
        result = self.shugo_select_cards(redeem=True)
        result['exit_confirmation_closed'] = await_shugo_exit(
            backend.reader.shugo_state, lambda: backend.collect(backend.snapshot()),
        )
        return result

    def _farm_start(self, backend, generation):
        from .route_nav import RouteNavigator
        from .gather_routine import GatherRoutine
        from .gather_nodes import GatherNodes
        opts = _parse_options()
        log_path = Path(__file__).resolve().parent.parent / 'data' / 'gather_log.txt'
        try:
            if log_path.is_file() and log_path.stat().st_size > 2_000_000:
                log_path.replace(log_path.with_suffix('.old.txt'))
        except OSError:
            pass
        def log(msg):
            self._farm_message = msg
            try:
                with open(log_path, 'a', encoding='utf-8') as fh:
                    fh.write(time.strftime('%H:%M:%S ') + str(msg) + chr(10))
            except OSError:
                pass
        def stop():
            return (self.closing.is_set() or not self.desired.is_set()
                    or self.mode != 'gathering' or self.request_generation != generation)
        self._farm_routine = None
        def run():
            nav = None
            try:
                ground_only = bool(opts.get('ground_only'))
                nav = RouteNavigator(backend, backend.reader, log=log, flight=not ground_only)
                calibration = Path(__file__).resolve().parent.parent / 'data' / 'gather_map.json'
                if opts.get('map_click', True):
                    # Como o Gatherion: abre o mapa (M), marca o destino e o jogo leva o personagem.
                    from .map_marker import CenteredMapMarker
                    nav.visual_map = CenteredMapMarker(backend.reader.window, nav.position, log=log)
                elif opts.get('visual_map'):
                    from .visual_map_navigation import VisualMapNavigation
                    nav.visual_map = VisualMapNavigation.load(calibration, backend.reader.window)
                routine = GatherRoutine(nav, backend, backend.reader, log=log, stop=stop)
                routine.node_store = GatherNodes(Path(__file__).resolve().parent.parent / 'data' / 'gather_nodes.sqlite3')
                routine.min_stamina = opts.get('flight_min_stamina', 0.70)
                from .gather_policy import GatherPolicy, load_policy
                routine.policy = GatherPolicy(load_policy(opts.get('raw_options') or {}))
                routine.names = set(opts['gather_names']) if opts['gather_names'] and not opts['gather_exclude'] else None
                def refresh_names():
                    o = _parse_options()
                    return set(o['gather_names']) if o['gather_names'] and not o['gather_exclude'] else None
                routine.refresh_names = refresh_names
                # Sem rota fixa: a coleta acha os recursos sozinha e lembra onde eles nascem.
                routine.waypoints = []
                routine.waypoint_map = None
                from .gather_memory import NodeMemory
                routine.memory = NodeMemory(Path(__file__).resolve().parent.parent / 'data' / 'gather_known_nodes.json')
                raw = opts.get('raw_options') or {}
                routine.route = raw.get('gather_route') or None
                try:
                    gather_radius = float(raw.get('gather_radius_m', 300)) * 100.0
                except (TypeError, ValueError):
                    gather_radius = 30000.0
                routine.ground_only = ground_only
                self._farm_routine = routine
                last_debug = {}
                def debug(kind, value):
                    # registra a leitura do botão F (e erros dela) no máximo a cada 2 s
                    if kind not in ('prompt', 'prompt_erro', 'nav_resultado'):
                        return
                    now_d = time.monotonic()
                    if kind != 'nav_resultado' and now_d - last_debug.get(kind, 0) < 2.0:
                        return
                    last_debug[kind] = now_d
                    log(f'[{kind}] {value}')
                routine.debug = debug
                try:
                    start_center = tuple(nav.position())
                except Exception:
                    start_center = None
                # So termina quando o usuario parar: qualquer encerramento interno recomeca o ciclo.
                while not stop():
                    try:
                        routine.position_reset = False
                        routine.run(radius=gather_radius or None, center=start_center)  # centro = onde a coleta comecou
                        if stop(): break
                        log('Rotina reiniciada; continuando o ciclo de pontos.')
                    except Exception as exc:
                        if stop(): break
                        log(f'Erro na coleta ({exc}); recomeçando em 3 s.')
                    for fn in (nav.release_all, lambda: nav.set_running(False)):
                        try: fn()
                        except Exception: pass
                    time.sleep(3)
            except Exception as exc:
                log(f'Coleta interrompida: {exc}')
            finally:
                routine_done = getattr(self, '_farm_routine', None)
                if routine_done is not None and getattr(routine_done, 'policy', None) is not None:
                    try: log(routine_done.policy.summary(routine_done.stats))
                    except Exception: pass
                    if getattr(routine_done, 'memory', None) is not None:
                        routine_done.memory.save(force=True)
                if nav is not None:
                    for fn in (nav.release_all, lambda: nav.set_running(False)):
                        try: fn()
                        except Exception: pass
                try: backend.stop_macro(force=True)
                except Exception: pass
                if not stop():
                    with self.lock:
                        if self.request_generation == generation: self.desired.clear()
        self._farm_message = 'Iniciando a coleta…'
        self._farm_thread = threading.Thread(target=run, name='AionGatherFarm', daemon=True)
        self._farm_thread.start()

    def launch(self):
        if self.thread is not None:raise RuntimeError('Controlador já iniciado.')
        self.thread=threading.Thread(target=self._run,name='AionAutoMacro',daemon=True);self.thread.start()

    def start(self,mode='combat'):
        if mode not in ('combat','gathering','quests'):
            raise ValueError('Rotina desconhecida.')
        if self.get_status()['state']=='error':raise RuntimeError('Reconecte o jogo antes de iniciar.')
        with self.lock:
            self.mode=mode;self.request_generation+=1
            self.desired.set()

    def watch_defense(self):
        with self.lock:
            now = time.monotonic()
            if now >= self.defense_watch_until:
                self.defense_sample = None
                self.status['defense_candidate'] = None
                self.status['defense_health'] = None
            self.defense_watch_until = now + 3

    def observe_defense_damage(self, snapshot, movement_mode):
        with self.lock:
            target = snapshot.target
            current = (snapshot.scope, snapshot.player_maximum, snapshot.player_health, movement_mode)
            previous = self.defense_sample
            self.defense_sample = current
            self.status['defense_health'] = (snapshot.player_health, snapshot.player_maximum,
                                              snapshot.captured_at) if snapshot.player_maximum > 0 else None
            if (previous is not None and previous[:2] == current[:2]
                    and ((previous[3] in (1, 2) and movement_mode in (1, 2))
                         or previous[3] == movement_mode == 5)
                    and 0 < snapshot.player_health < previous[2]
                    and target is not None and target.eligible and target.health > 0 and target.maximum > 0):
                self.status['defense_candidate'] = {
                    'attacker': target.label,
                    'target': list(target.identity),
                    'observed_at': snapshot.captured_at,
                }

    def start_defense(self, attacker, target=None, *, visual=False):
        from .combat_protocol import valid_attacker, valid_target

        if not valid_attacker(attacker) or (target is not None and not valid_target(target)):
            raise ValueError('Agressor inválido para autodefesa.')
        with self.lock:
            if not self.status['connected'] or self.status['state'] == 'error':
                raise RuntimeError('Conecte o Ataque automático antes de iniciar a defesa.')
            if self.desired.is_set() or self.status['running']:
                raise RuntimeError('Já há uma rotina de combate em andamento.')
            self.mode = 'defense'
            self.request_generation += 1
            self.defense_attacker = attacker
            self.defense_expected_target = tuple(target) if target is not None else None
            self.defense_visual = visual
            self.defense_identity = None
            self.defense_deadline = time.monotonic() + 90
            self.defense_missing_since = None
            self.defense_select_attempts = 0
            self.defense_next_select = 0.0
            self.defense_sample = None
            self.status.update(defense_result='pending', defense_candidate=None, defense_selection_error=None,
                               message=f'Confirmando o agressor {attacker}.')
            self.desired.set()

    def _defense_step(self, backend, loop, snapshot, generation, active, movement_mode=None):
        from .macro_loop import TargetChanged

        now = time.monotonic()
        target = snapshot.target

        def normalized_label(value):
            value = re.sub(r'\s+(?:\(\s*nv\.?|nível|nivel|nv\.?)\s*\d+\)?\s*$', '', value.casefold())
            return ''.join(c for c in unicodedata.normalize('NFKD', value) if not unicodedata.combining(c)).strip()

        with self.lock:
            if self.request_generation != generation or self.mode != 'defense':
                return
            if not active and self.status.get('defense_result') != 'pending':
                return
            attacker = self.defense_attacker
            expected_target = self.defense_expected_target
            visual = self.defense_visual
            locked = self.defense_identity
            deadline = self.defense_deadline
            missing_since = self.defense_missing_since
            attempts = self.defense_select_attempts
            next_select = self.defense_next_select

        valid_selection = target is not None and target.eligible and 0 < target.health <= target.maximum
        target_label = target.label if target is not None else ''

        def matches_label():
            expected, observed = normalized_label(target_label), normalized_label(attacker)
            if expected == observed:
                return True
            if not visual:
                return False
            expected = ''.join(char for char in expected if char.isalpha())
            observed = ''.join(char for char in observed if char.isalpha())
            return (min(len(expected), len(observed)) >= 10 and expected[:4] == observed[:4]
                    and expected[-3:] == observed[-3:]
                    and SequenceMatcher(None, expected, observed, autojunk=False).ratio() >= .60)

        same_target = (target is not None and target.eligible and target.maximum > 0
                       and (locked == (snapshot.scope, target.identity) if locked is not None
                            else target.identity == expected_target if expected_target is not None
                            else matches_label()))
        result = None
        if not active or not self.foreground():
            result = 'stopped'
        elif snapshot.player_maximum <= 0 or snapshot.player_health < snapshot.player_maximum * .20:
            result = 'low_hp'
        elif locked is not None and locked[0] == snapshot.scope and (
                locked[1] in snapshot.defeated or (same_target and target.health <= 0)):
            result = 'defeated'
        elif now >= deadline:
            result = 'timeout'
        elif same_target and target.health > 0 and movement_mode not in (3, 5):
            with self.lock:
                if self.request_generation != generation or not self.desired.is_set():
                    return
                self.defense_identity = snapshot.scope, target.identity
                self.defense_missing_since = None
            if locked is None:
                loop.combo = _parse_options()['combo']
                loop.combo_index = 0
                loop.next_combo_at = -float('inf')
                loop.names = frozenset()
                loop.radius = None
            if loop.combo:
                state = loop.step(snapshot, running=True, now=now)
                self.update(**state, running=True, routine='defense', macro_active=snapshot.macro_active,
                            target_label=target_label, selected_target_eligible=valid_selection,
                            player_health=snapshot.player_health, player_maximum=snapshot.player_maximum)
                return

            from .gather_routine import fight_with_gather_macro

            def interrupted():
                with self.lock:
                    cancelled = self.request_generation != generation or not self.desired.is_set()
                return cancelled or self.closing.is_set() or not self.foreground()

            self.update(state='attacking', running=True, routine='defense', macro_active=snapshot.macro_active,
                        target_label=target_label, selected_target_eligible=True,
                        message=f'Contra-atacando {target_label}.')
            result = fight_with_gather_macro(backend, snapshot, stop=interrupted, timeout=deadline - now,
                                             min_health_fraction=.20,
                                             log=lambda message: self.update(message=message))
        elif missing_since is None or now - missing_since < (5 if locked is None else 2):
            if loop.was_running or snapshot.macro_active:
                backend.stop_macro(force=True)
            with self.lock:
                if self.request_generation != generation or not self.desired.is_set():
                    return
                if self.defense_missing_since is None:
                    self.defense_missing_since = now
                self.status.update(state='waiting', running=True, routine='defense', macro_active=False,
                                   target_label=target_label, selected_target_eligible=valid_selection,
                                   message=f'Aguardando o alvo {attacker} ser confirmado.')
                select = (locked is None and not valid_selection and movement_mode not in (3, 5)
                          and attempts < 3 and now >= next_select)
                if select:
                    self.defense_select_attempts += 1
                    self.defense_next_select = now + .6
            if select and self.foreground() and self.desired.is_set():
                try:
                    backend.next_target(snapshot)
                except TargetChanged:
                    pass
                except (OSError, ValueError, RuntimeError) as exc:
                    self.update(defense_selection_error=str(exc))
            return
        else:
            result = 'target_lost'

        if loop.was_running or snapshot.macro_active:
            backend.stop_macro(force=True)
            loop.was_running = False
            loop.target = None
        with self.lock:
            if self.request_generation == generation and self.mode == 'defense':
                self.desired.clear()
                if self.status.get('defense_result') == 'pending':
                    self.status['defense_result'] = result
                self.status.update(state='stopped', running=False, routine='defense', macro_active=False,
                                   target_label=target_label, selected_target_eligible=valid_selection,
                                   message='Autodefesa encerrada.')

    def stop(self):
        with self.lock:
            self.desired.clear();self.request_generation+=1
            if self.status['state']!='error':
                self.status['message']='Encerrando a rotina…'

    def _run(self):
        backend=None;loop=None
        try:
            for attempt in range(5):
                if self.closing.is_set():
                    return
                try:
                    backend=self.factory(lambda text:self.update(message=text))
                    self.backend=backend
                    try:
                        import aion.map_nav_probe
                        aion.map_nav_probe.probe_nav(backend.reader)
                    except Exception:
                        pass
                    break
                except (RegistryChanged,NamePoolChanged):
                    if attempt==4:
                        raise
                    self.update(message='O jogo está atualizando os objetos. Tentando conectar novamente…')
                    if self.closing.wait(0.25):
                        return
            opts=_parse_options()
            loop=MacroLoop(backend,names=opts['combat_names'],center=None,radius=opts['radius'])  # centro = onde deu play
            activity_adapter=None;activity_mode=None;activity_generation=None;activity_message=None;last_preview=-1.0;unstable=0;defeated=deque(maxlen=32);defeated_total=0;attacked={};damage_events=0;last_scope=None;reported_deaths=set();collect_at=None;pending_collections=0
            autodefending=False;quest_driver=None;quest_generation=None;last_gather_health=None;current_position=None;last_pos_poll=-1.0;observed_monsters=set()
            movement_mode = None
            movement_player = None
            movement_at = None
            movement_position = None
            quest_rejected_targets = set()
            quest_scan_resume = 0.0
            quest_candidate = None
            quest_candidate_since = 0.0
            quest_negative_reads = 0
            quest_marker_preview_at = 0.0
            quest_label_key = None
            quest_good_labels = set()   # tipos de monstro confirmados com a marca da missão atual
            quest_bad_labels = {}       # tipo -> momento em que a marca faltou
            self.update(connected=True,state='stopped',message='Pronto para iniciar.')
            while not self.closing.is_set():
                now_mono = time.monotonic()
                with self.lock:
                    current_mode = self.mode
                    if current_mode == 'shugo' and now_mono >= self._shugo_combat_until:
                        self.desired.clear()
                    active = self.desired.is_set()
                    watching_defense = now_mono < self.defense_watch_until
                if now_mono - last_pos_poll >= 0.5 and hasattr(backend, 'reader'):
                    last_pos_poll = now_mono
                    movement_mode = movement_player = None
                    movement_at = None
                    movement_position = None
                    try:
                        st = backend.reader.flight_state()
                        pos = st.get('position', {}).get('position')
                        movement_mode = st.get('movement', {}).get('MovementMode')
                        movement_player = tuple(st.get('player_identity', ()))
                        movement_at = time.monotonic()
                        if pos:
                            movement_position = current_position = [round(pos[0], 1), round(pos[1], 1), round(pos[2], 1)]
                    except Exception:
                        pass
                if current_mode == 'gathering' and hasattr(backend, 'reader') and (active or self._farm_alive()):
                    self._farm_tick(backend, active, current_position)
                    self.closing.wait(0.25)
                    continue
                if active or loop.was_running or activity_adapter is not None or now_mono-last_preview >= (
                        .20 if watching_defense else 1):
                    try:
                        snapshot=backend.snapshot();unstable=0
                    except SnapshotUnavailable as snap_exc:
                        backend.stop_macro(force=False);unstable+=1
                        try:
                            import traceback as _tb
                            _c=snap_exc.__cause__ or snap_exc
                            (Path(__file__).resolve().parent.parent/'data'/'snapshot_error.log').write_text(
                                ''.join(_tb.format_exception(type(_c),_c,_c.__traceback__)),'utf-8')
                        except Exception:pass
                        self.update(state='waiting',running=self.desired.is_set(),message='Aguardando a atualização do alvo.',macro_active=None)
                        self.closing.wait(min(1.0,0.15*unstable));continue
                    last_preview=time.monotonic()
                    if watching_defense and not active and self.foreground():
                        ground_mode = movement_mode if (
                            snapshot.player_identity == movement_player and movement_at is not None
                            and last_preview - movement_at <= 1
                        ) else None
                        position_sample = ((movement_position, movement_at)
                                           if ground_mode is not None and movement_position is not None else None)
                        self.update(flight_motion=(ground_mode, movement_at) if ground_mode is not None else None,
                                    route_position=position_sample)
                        self.observe_defense_damage(snapshot, ground_mode)
                    if snapshot.target and snapshot.target.label:
                        clean = snapshot.target.label.split(' nível')[0].strip()
                        if clean and clean not in ('Inimigo', 'alvo', 'boss'):
                            observed_monsters.add(clean)
                    # Stop requested during a read must win over the old value.
                    with self.lock:
                        current_mode = self.mode
                        current_generation = self.request_generation
                        if current_mode == 'shugo' and time.monotonic() >= self._shugo_combat_until:
                            self.desired.clear()
                        active = self.desired.is_set() and not self.closing.is_set()
                    if current_mode == 'defense':
                        self._defense_step(backend, loop, snapshot, current_generation, active, movement_mode)
                        self.closing.wait(self.interval)
                        continue
                    if (not active and current_mode == 'quests' and time.monotonic() >= quest_marker_preview_at
                            and snapshot.target is not None and snapshot.target.eligible and snapshot.target.health > 0):
                        quest_marker_preview_at = time.monotonic() + 1.0
                        self.read_quest_marker(backend, snapshot)
                    if active and current_mode=='gathering':
                        if last_gather_health is not None and snapshot.player_health < last_gather_health:
                            if snapshot.target is None or not snapshot.target.eligible:
                                try:
                                    backend.next_target(snapshot)
                                except Exception:
                                    pass
                        last_gather_health = snapshot.player_health
                        has_mob = (snapshot.target is not None and snapshot.target.eligible and snapshot.target.health > 0)
                        if has_mob:
                            autodefending = True
                            if not snapshot.macro_active:
                                try:
                                    backend.ensure_macro(snapshot)
                                except Exception:
                                    pass
                            state = {'state': 'autodefense',
                                     'message': f'Autodefesa: combatendo {snapshot.target.label} — HP {snapshot.target.health:,}/{snapshot.target.maximum:,}'.replace(',','.'),
                                     'target_label': snapshot.target.label, 'macro_active': True}
                            self.update(**state, connected=True, running=True, routine=current_mode,
                                        player_health=snapshot.player_health, player_maximum=snapshot.player_maximum,
                                        player_position=current_position, nearby_monsters=sorted(observed_monsters),
                                        telemetry=getattr(backend,'telemetry',lambda:{})())
                            self.closing.wait(self.interval)
                            continue
                        elif autodefending:
                            backend.stop_macro(force=True)
                            autodefending = False
                            collect_fn = getattr(backend, 'collect', None)
                            if collect_fn is not None:
                                try:
                                    collect_fn(snapshot)
                                except Exception:
                                    pass
                        backend.stop_macro(force=True)
                        loop.was_running=False;loop.target=None;collect_at=None;pending_collections=0
                        if (activity_adapter is None or activity_mode!=current_mode
                                or activity_generation!=current_generation):
                            if activity_adapter is not None:activity_adapter.policy.stop()
                            activity_message=None
                            curr_opts = _parse_options()
                            policy=ActivityPolicy(current_mode, max_age=5.0, timeout=180.0, min_navigation_progress=1.0,
                                                  names=curr_opts['gather_names'],
                                                  exclude=curr_opts['gather_exclude'],
                                                  center=curr_opts['center'], radius=curr_opts['radius'])
                            policy.start()
                            confirmation='hud' if current_mode=='gathering' else 'inventory'
                            observer=LiveActivityObserver(backend.reader,confirmation=confirmation,flight_enabled=current_mode=='gathering',allow_passive_target=True) if hasattr(backend,'reader') else (lambda now:None)
                            dispatcher=LiveActivityDispatcher(backend,flight_enabled=True,duration_ms=1200,chain_pulses=1,max_age=60.0,allow_passive_target=True,
                                cancelled=lambda: not self.desired.is_set() or self.closing.is_set()
                                    or self.mode!=activity_mode or self.request_generation!=activity_generation)
                            activity_adapter=ActivityAdapter(policy,observer,dispatcher,combat_active=lambda:False,
                                cancelled=lambda: not self.desired.is_set() or self.closing.is_set()
                                    or self.mode!=activity_mode or self.request_generation!=activity_generation,
                                clock=time.monotonic,confirmation=confirmation)
                            activity_mode=current_mode
                            activity_generation=current_generation
                        act_cmd = None
                        try:
                            act_cmd = activity_adapter.tick(time.monotonic())
                            state={'state':current_mode,'message':activity_adapter.policy.status,
                                   'collection_confirmation':activity_adapter.confirmation,
                                   'last_collection_result':activity_adapter.last_collection_result,
                                   'item_receipt_confirmed':False if activity_adapter.confirmation=='hud' else None}
                        except Exception as exc:
                            activity_adapter.policy.stop()
                            state={'state':'stopped','message':f'Rotina interrompida: {exc}'}
                        if not activity_adapter.policy.running:
                            with self.lock:
                                if self.request_generation==current_generation:
                                    self.desired.clear();active=False
                                    state['state']='stopped';activity_message=state['message']
                                else:
                                    active=self.desired.is_set() and not self.closing.is_set()
                                    state={'state':'waiting' if active else 'stopped',
                                        'message':'Revalidando nova solicitação.' if active else 'Rotina parada.'}
                        self.update(**state,connected=True,running=active,routine=current_mode,macro_active=False,
                            player_health=snapshot.player_health,player_maximum=snapshot.player_maximum,
                            player_position=current_position, nearby_monsters=sorted(observed_monsters),
                            target_label=snapshot.target.label if snapshot.target else '',
                            telemetry=getattr(backend,'telemetry',lambda:{})())
                        step_wait = 0.01 if (act_cmd and getattr(act_cmd, 'operation', None) == 'navigate') else self.interval
                        self.closing.wait(step_wait)
                        continue
                    if not active and current_mode=='gathering':
                        if activity_adapter is not None:
                            activity_adapter.policy.stop()
                            activity_adapter=None;activity_mode=None
                        self.update(connected=True,running=False,state='stopped',routine=current_mode,
                            message=activity_message or 'Rotina parada.',macro_active=snapshot.macro_active,
                            player_health=snapshot.player_health,player_maximum=snapshot.player_maximum,
                            target_label=snapshot.target.label if snapshot.target else '')
                        self.closing.wait(0.2)
                        continue
                    if activity_adapter is not None:
                        activity_adapter.policy.stop()
                        activity_adapter=None;activity_mode=None
                    if last_scope!=snapshot.scope:
                        last_scope=snapshot.scope
                        attacked.clear()
                        reported_deaths.clear()
                        collect_at=None
                        pending_collections=0
                    previously_running=loop.was_running
                    now=time.monotonic()
                    if active and snapshot.player_health>0:
                        deaths=set(snapshot.defeated)
                        if snapshot.target is not None and snapshot.target.eligible and snapshot.target.health<=0:
                            deaths.add(snapshot.target.identity)
                        for identity in deaths.intersection(attacked):
                            damage_events+=1
                            attacked.pop(identity)
                            defeated.append(identity)
                            defeated_total+=1
                            reported_deaths.add(identity)
                            if current_mode != 'shugo':
                                pending_collections+=1
                                if collect_at is None:
                                    collect_at=now if current_mode=='quests' else now+0.35
                    else:
                        collect_at=None
                        pending_collections=0
                        if previously_running:
                            attacked.clear()
                    if collect_at is not None and current_mode != 'shugo':
                        backend.stop_macro(force=True)
                        if now>=collect_at and self.desired.is_set() and not self.closing.is_set():
                            collect=getattr(backend,'collect',None)
                            if collect is not None:
                                try:
                                    collect(snapshot)
                                except (RegistryChanged,NamePoolChanged):
                                    self.closing.wait(0.15)
                                    continue
                                except OSError:
                                    state={'state':'collecting','message':'O jogo recusou o envio de F.'}
                                else:
                                    state={'state':'collecting','message':'Comando de coleta enviado ao jogo.'}
                            else:
                                state={'state':'collecting','message':'Alvo derrotado.'}
                            pending_collections-=1
                            collect_at=(now if current_mode=='quests' else now+0.35) if pending_collections else None
                        else:
                            state={'state':'collecting','message':'Aguardando os itens do inimigo.'}
                    else:
                        try:
                            c_opts = _parse_options()
                            loop.names = frozenset() if current_mode == 'shugo' else frozenset(c_opts['combat_names'])
                            loop.radius = None if current_mode == 'shugo' else c_opts['radius']
                            if loop.combo != c_opts['combo']:
                                loop.combo = c_opts['combo']; loop.combo_index = 0
                            quest_phase=None
                            quest_defense=None
                            marked=None
                            if current_mode=='quests' and active:
                                loop.names=frozenset();loop.radius=None
                                if quest_driver is None or quest_generation!=current_generation:
                                    from .quest_driver import QuestDriver,click_quest
                                    from .quest_tracker import read_quest_tracker
                                    window=getattr(backend.reader,'window',None)
                                    titles=c_opts.get('quest_titles', {})
                                    quest_driver=QuestDriver(c_opts.get('quest_slots') or [1],
                                        press=lambda d,key=None,w=window:click_quest(w,d,key),
                                        titles=titles,
                                        read_tracker=(lambda w=window:read_quest_tracker(
                                            w, include_objectives=True)) if titles else None)
                                    quest_generation=current_generation
                                tgt=snapshot.target
                                engaged=bool(tgt is not None and tgt.eligible and tgt.health>0 and tgt.maximum>0)
                                label_key=(current_generation,quest_driver.index)
                                if label_key!=quest_label_key:
                                    quest_label_key=label_key;quest_good_labels=set();quest_bad_labels={}
                                if engaged and quest_driver.phase=='fight':
                                    kind=tgt.label
                                    rejected_at=quest_bad_labels.get(kind)
                                    if rejected_at is not None and now-rejected_at<20.0:
                                        marked=False   # tipo já recusado nesta missão: pula sem reler
                                    else:
                                        marked = self.read_quest_marker(backend, snapshot)
                                        if marked is True:
                                            quest_good_labels.add(kind);quest_bad_labels.pop(kind,None)
                                        elif marked is None and kind in quest_good_labels:
                                            marked=True    # leitura incerta, mas o tipo já foi confirmado
                                        elif marked is False:
                                            quest_good_labels.discard(kind)
                                            # segunda leitura negativa seguida: lembra o tipo como fora da missão
                                            if (quest_negative_reads>=1 and quest_candidate is not None
                                                    and quest_candidate[3]==tgt.identity):
                                                quest_bad_labels[kind]=now
                                candidate = (snapshot.scope, current_generation, quest_driver.index, tgt.identity) if engaged else None
                                if candidate != quest_candidate:
                                    quest_candidate, quest_candidate_since = candidate, now
                                    quest_negative_reads = 0
                                quest_negative_reads = quest_negative_reads + 1 if marked is False else 0
                                if marked is False and engaged and tgt.label in quest_bad_labels:
                                    quest_negative_reads = max(quest_negative_reads, 2)
                                quest_defense=quest_driver.defend(snapshot,now)
                                if quest_defense is None:
                                    quest_position = None
                                    if (movement_position is not None and movement_at is not None
                                            and snapshot.player_identity == movement_player
                                            and 0 <= now - movement_at <= 1.25):
                                        quest_position = tuple(movement_position)
                                    quest_phase, quest_msg = quest_driver.tick(quest_position, marked is True, now)
                                self.update(quest_click=quest_driver.last_click)
                            elif (current_mode=='quests' and quest_driver is not None
                                  and quest_driver.phase=='done' and quest_generation==current_generation):
                                quest_phase,quest_msg=quest_driver.tick(None,False,now)
                            elif not active:
                                quest_driver=None
                            if quest_defense in ('start', 'attack'):
                                if (quest_defense=='start' and quest_driver.phase=='travel'
                                        and getattr(backend,'supports_auto_move',False)):
                                    try:
                                        backend.auto_move(snapshot, (0.0, 0.0, 0.0), map_stop=True)
                                    except (OSError, ValueError, RuntimeError):
                                        pass
                                state=loop.step(snapshot,running=True,now=now)
                                if state['state']=='attacking':
                                    state['message']=f'Autodefesa: {tgt.label}.'
                            elif quest_defense in ('hold', 'resume'):
                                loop.step(snapshot,running=False,now=now)
                                state={'state':'waiting','message':(
                                    'Confirmando o alvo da autodefesa.' if quest_defense=='hold'
                                    else 'Retomando os alvos da missão.' if quest_driver.phase=='fight'
                                    else 'Retomando o objetivo da missão.')}
                            elif quest_phase in ('travel', 'waiting', 'done'):
                                quest_rejected_targets.clear()
                                quest_scan_resume = 0.0
                                loop.step(snapshot,running=False,now=now)
                                state={'state':{'travel':'searching','waiting':'waiting','done':'stopped'}[quest_phase],
                                       'message':quest_msg}
                                if quest_phase=='done' and active:
                                    with self.lock:
                                        if self.request_generation==current_generation:
                                            self.desired.clear()
                                    active=False
                            elif quest_phase=='fight' and engaged:
                                if marked is True:
                                    quest_rejected_targets.clear()
                                    quest_scan_resume = 0.0
                                    state=loop.step(snapshot,running=True,now=now)
                                else:
                                    loop.step(snapshot,running=False,now=now)
                                    if quest_negative_reads < 2 and now - quest_candidate_since < 0.35:
                                        state={'state':'waiting','message':f'Relendo a marca de missão em {tgt.label}.'}
                                    elif now < quest_scan_resume:
                                        state={'state':'waiting','message':'Aguardando antes de procurar outros alvos de missão.'}
                                    elif now < loop.next_search:
                                        state={'state':'searching','message':'Confirmando a troca de alvo.'}
                                    elif tgt.identity in quest_rejected_targets or len(quest_rejected_targets) >= 16:
                                        quest_rejected_targets.clear()
                                        quest_scan_resume = now + 0.4
                                        state={'state':'waiting','message':'Nenhum alvo marcado confirmado.'}
                                    else:
                                        loop.next_search = now + 0.1
                                        try:
                                            backend.next_target(snapshot,skip_current=True)
                                        except TargetChanged:
                                            pass
                                        else:
                                            quest_rejected_targets.add(tgt.identity)
                                        state={'state':'searching','message':f'Pulando {tgt.label}: marca de missão não confirmada.'}
                            else:
                                state=loop.step(snapshot,running=active,now=now)
                        except (SnapshotUnavailable,RegistryChanged,NamePoolChanged):
                            backend.stop_macro(force=False)
                            self.update(state='waiting',running=active,macro_active=None,
                                        message='Aguardando uma leitura atualizada do jogo.')
                            self.closing.wait(0.15)
                            continue
                        if active and state['state']=='attacking' and snapshot.target is not None:
                            identity=snapshot.target.identity
                            if identity not in reported_deaths:
                                previous_health=attacked.get(identity)
                                if previous_health is not None and snapshot.target.health<previous_health:
                                    damage_events+=1
                                attacked[identity]=snapshot.target.health
                                while len(attacked)>128:
                                    attacked.pop(next(iter(attacked)))
                    self.update(**state,connected=True,running=active,routine=current_mode,
                        macro_active=state['state']=='attacking' if active else (False if previously_running else snapshot.macro_active),
                        player_health=snapshot.player_health,player_maximum=snapshot.player_maximum,
                        player_position=current_position,nearby_monsters=sorted(observed_monsters),
                        target_label=snapshot.target.label if snapshot.target else '',
                        selected_target=list(snapshot.target.identity) if snapshot.target else None,
                        selected_target_health=snapshot.target.health if snapshot.target else None,
                        selected_target_maximum=snapshot.target.maximum if snapshot.target else None,
                        selected_target_eligible=snapshot.target.eligible if snapshot.target else False,
                        defeated_targets=[list(identity) for identity in defeated],defeated_total=defeated_total,
                        damage_events=damage_events,
                        telemetry=getattr(backend,'telemetry',lambda:{})())
                if active:
                    elapsed = time.monotonic() - now_mono
                    self.closing.wait(max(0.0, self.interval - elapsed))
                else:
                    self.closing.wait(0.2)
        except Exception as exc:
            self.desired.clear()
            try:
                import traceback
                (Path(__file__).resolve().parent.parent/'data'/'connection_error.log').write_text(traceback.format_exc(),encoding='utf-8')
            except OSError:
                pass
            self.update(connected=False,running=False,state='error',macro_active=None,message='A conexão foi interrompida. Reconecte ao jogo.',detail=str(exc))
        finally:
            stop_error=None
            try:
                if loop is not None:loop.close()
            except Exception as exc:
                stop_error=exc
            try:
                if backend is not None:backend.close()
            except Exception as exc:stop_error=stop_error or exc
            if stop_error is not None:
                self.update(state='error',running=False,macro_active=None,message='Não foi possível confirmar a parada. Verifique o jogo.',detail=str(stop_error))
            elif self.closing.is_set() and self.get_status()['state']!='error':
                self.update(running=False,state='stopped',macro_active=False,message='Ataque automático parado.')

    def shutdown(self,timeout=4):
        self.desired.clear();self.closing.set()
        if self.thread is not None:self.thread.join(timeout)
        return self.thread is None or not self.thread.is_alive()
