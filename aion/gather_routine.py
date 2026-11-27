"""Rotina de coleta como jogador.

Regras (pedidas pelo usuário):
1. Indo até o spot: assim que o botão "F Coleta" aparecer, para na hora (não precisa ficar em cima).
2. Coleta: aperta F uma vez e espera a coleta terminar; se o F aparecer de novo, repete.
   Continua até o F parar de aparecer; só então segue para o próximo spot.
3. Autodefesa: se um mob atacar (HP caiu), para tudo, mata SÓ esse mob
   com o ataque automático (macro) e volta para a coleta, sem procurar outros inimigos.
"""
import math
import sqlite3
import time

from .friendly_names import resolve_gather_name
from .gather_identity import format_gather_identity
from .route_nav import FLIGHT_MIN_STAMINA, AERIAL_HEIGHT
from .macro_loop import SnapshotUnavailable
from .native_player import PlayerObservationError
from .gather_policy import GatherPolicy
TRANSIENT = (SnapshotUnavailable, PlayerObservationError)

PROGRESS_IDLE = ('hud_absent', 'progress_absent', 'progress_hidden', 'player_absent')
GATHERED_NODE_REST_SECONDS = 300.0


def fight_with_gather_macro(transport, snapshot, *, stop, timeout, log, min_health_fraction=0):
    """Run the gathering counterattack against the single verified target."""
    scope, identity = snapshot.scope, snapshot.target.identity
    deadline = time.monotonic() + timeout
    missing_since = None
    try:
        while not stop() and time.monotonic() < deadline:
            if snapshot is None:
                try:
                    snapshot = transport.snapshot()
                except TRANSIENT:
                    time.sleep(.25)
                    continue
            if snapshot.scope != scope:
                return 'target_lost'
            if snapshot.player_health <= 0 or snapshot.player_health < snapshot.player_maximum * min_health_fraction:
                return 'low_hp'
            target = snapshot.target
            if identity in snapshot.defeated or (
                    target is not None and target.identity == identity and target.health <= 0):
                return 'defeated'
            if target is None or target.identity != identity or not target.eligible:
                if missing_since is None:
                    transport.stop_macro(force=True)
                    missing_since = time.monotonic()
                elif time.monotonic() - missing_since >= 2:
                    return 'target_lost'
            else:
                missing_since = None
                try:
                    transport.ensure_macro(snapshot)
                except (OSError, ValueError, RuntimeError) as exc:
                    log(f'Autodefesa: {exc}')
            snapshot = None
            time.sleep(.25)
        return 'stopped' if stop() else 'timeout'
    finally:
        transport.stop_macro(force=True)


class GatherRoutine:
    def __init__(self, nav, transport, reader, *, log=print, stop=lambda: False,
                 max_presses=12, press_timeout=15.0, fight_timeout=60.0):
        self.nav, self.transport, self.reader = nav, transport, reader
        self.log, self.stop = log, stop
        self.max_presses, self.press_timeout, self.fight_timeout = max_presses, press_timeout, fight_timeout
        self.last_health = None
        self.done = {}            # identidade do spot -> horário em que terminou
        self.gathered_nodes = {}  # localização do nó -> horário da coleta confirmada
        self.ground_approaches = {}  # localização do nó -> ponto no chão onde o F funcionou
        self.node_store = None
        self.catalog_markers = set()
        self.map_scope = None
        self._confirmed_scope = None
        self._confirmed_locations = {}
        self.expected_gather_key = None
        self.stats = {'spots': 0, 'presses': 0, 'fights': 0}
        self.needs_reapproach = False
        self.position_reset = False
        self.approach_failures = {}
        self.retry_at = {}
        self.waiting_for_retry = False
        self.debug = lambda kind, value: None
        self.radius = None        # raio maximo (horizontal) a partir de onde a rotina comecou; None = sem limite
        self.anchor = None
        self._low_stamina_logged = False
        self.names = None          # nomes amigaveis permitidos (painel); None = todos
        self.ground_only = False   # True: nunca voa, ignora spots no alto
        self.waypoints = []        # pontos de rota: sem spot no raio, vai para o proximo
        self.waypoint_map = None
        self._wp_index = -1
        self.min_stamina = FLIGHT_MIN_STAMINA
        self.policy = GatherPolicy()
        self.memory = None         # NodeMemory: pontos de recurso já vistos
        self.route = None          # rota importada ativa (ex.: 'Odyle'); None = pontos vistos
        self._visited = {}         # chave do ponto lembrado -> horário da última visita sem recurso

    # --- percepção ------------------------------------------------------------------------
    def prompt(self, strict=True):
        """Botão 'F Coleta' visível e válido agora (mesma leitura validada do despacho)."""
        try:
            c = self.reader.contextual()
        except Exception as exc:
            self.debug('prompt_erro', f'{type(exc).__name__}: {exc}'[:160])
            return False
        self.debug('prompt', {k: c.get(k) for k in ('prompt_verified', 'dispatch_eligible', 'resolved_action',
                                                     'selection_enabled', 'selected_key', 'stage', 'reason')})
        return bool(c.get('prompt_verified') and c.get('dispatch_eligible')
                    and c.get('resolved_action') in (197, 200) and c.get('selection_enabled')
                    and (not strict or self.expected_gather_key is None
                         or tuple(c.get('selected_key') or ()) == self.expected_gather_key))

    def attacked(self, snapshot):
        """Só é ataque quando o HP do personagem CAI. Um alvo apenas selecionado não conta."""
        dropped = self.last_health is not None and snapshot.player_health < self.last_health
        self.debug('ataque', {'hp': snapshot.player_health, 'antes': self.last_health,
                              'alvo': None if snapshot.target is None else [snapshot.target.label, snapshot.target.health, snapshot.target.eligible]})
        self.last_health = snapshot.player_health
        return dropped and self.policy.s['fight_back']

    def progress_stage(self):
        try:
            return self.reader.gather_progress().stage
        except Exception:
            return None

    # --- autodefesa -----------------------------------------------------------------------
    def defend(self):
        """Mata um único mob que está atacando, com o macro de combate; não procura outros."""
        self.stats['fights'] += 1
        try: self.nav.set_running(False)
        except Exception: pass
        snapshot = self.transport.snapshot()
        if snapshot.target is None or not snapshot.target.eligible or snapshot.target.health <= 0:
            try:
                self.transport.next_target(snapshot)   # Tab: pega quem está batendo
            except Exception as exc:
                self.log(f'Autodefesa: não consegui selecionar o atacante ({exc}).')
            time.sleep(0.3)
            snapshot = self.transport.snapshot()
        target = snapshot.target
        if target is None or not target.eligible or target.health <= 0:
            self.log('Autodefesa: nenhum mob hostil para combater; voltando à coleta.')
            self.last_health = snapshot.player_health
            return
        self.log(f'Autodefesa: combatendo {target.label} (HP {target.health}/{target.maximum}).')
        try:
            result = fight_with_gather_macro(self.transport, snapshot, stop=self.stop, timeout=self.fight_timeout,
                                             log=self.log)
        except (OSError, ValueError, RuntimeError) as exc:
            self.log(f'Falha na autodefesa: {exc}')
        else:
            if result == 'defeated':
                self.log('Autodefesa: mob eliminado.')
            elif result == 'low_hp':
                self.log('Personagem morreu.')
        time.sleep(0.5)
        self.last_health = self.transport.snapshot().player_health

    # --- coleta no spot -------------------------------------------------------------------
    def collect_here(self, goal=None):
        """Aperta F enquanto o botão aparecer, esperando cada coleta terminar."""
        presses = 0
        self.needs_reapproach = False
        precise = goal is not None and getattr(self.nav, 'flight', False)
        if precise and not self.nav.settle_for_collection(goal,reach=450.0) and not self.prompt():
            if math.dist(self.nav.position(),goal)>900.0:
                self.position_reset=True
                self.log('Retorno grande de posicao apos aproximacao; rotina encerrada.')
            self.log('F visivel, mas parada/alcance ainda nao confirmados; reaproximando antes de coletar.')
            self.needs_reapproach = True
            return 0
        while presses < self.max_presses and not self.stop():
            snapshot = self.transport.snapshot()
            if self.attacked(snapshot):
                self.defend(); continue
            if not self.prompt():
                time.sleep(0.4)
                if not self.prompt():
                    break                      # F não aparece mais: spot esgotado
            current_distance = math.dist(self.nav.position(),goal) if precise else 0.0
            if precise and current_distance>900.0:
                self.position_reset=True
                self.log('Retorno grande de posicao antes da coleta; nenhuma nova tentativa de voo.')
                return presses
            if precise and current_distance>450.0:
                self.needs_reapproach = True
                self.log('Saiu do alcance apos parar; reaproximando sem pressionar F.')
                return presses
            try:
                self.transport.collect(snapshot)
            except Exception as exc:
                self.log(f'F recusado: {exc}. Reavaliando a aproximação.')
                self.needs_reapproach = True
                return presses
            presses += 1; self.stats['presses'] += 1
            self.log(f'F pressionado ({presses}). Aguardando a coleta terminar...')
            if not self.wait_collection():
                if not self.stop():
                    self.needs_reapproach = True
                    self.log('Coleta nao iniciou/terminou pelo HUD; nova aproximacao antes de repetir F.')
                return presses
        return presses

    def wait_collection(self):
        """Espera a barra de coleta aparecer e sumir (ou o prazo)."""
        started = time.monotonic(); seen = False; idle_reads = 0
        while time.monotonic() - started < self.press_timeout and not self.stop():
            snapshot = self.transport.snapshot()
            if self.attacked(snapshot):
                self.log('Atacado durante a coleta.'); self.defend(); return False
            stage = self.progress_stage()
            if stage == 'progress_visible':
                seen = True; idle_reads = 0
            elif stage in PROGRESS_IDLE:
                idle_reads += 1
                if (seen and idle_reads >= 2) or (not seen and time.monotonic() - started > self.policy.s['click_again_s']):
                    time.sleep(0.6)
                    return seen
            time.sleep(0.25)
        return False

    @staticmethod
    def node_key(row):
        """Identifica o local do recurso mesmo quando o ator reaparece com outro ID."""
        position = row.get('position', {})
        world = position.get('world')
        source_id = row.get('source', {}).get('id')
        point = position.get('position')
        if not world or not source_id or not point:
            return None
        return (world['index'], world['serial'], source_id, *(round(axis, 1) for axis in point))

    # --- escolha de spots e laço ----------------------------------------------------------
    def next_spot(self, exclude_seconds=GATHERED_NODE_REST_SECONDS, *, waypoint=None):
        report = self.reader.gather_sources()
        self.map_scope = report.get('map_scope')
        if self.node_store is not None and self.map_scope != self._confirmed_scope:
            self._confirmed_locations.clear()
            if self.map_scope:
                try:
                    self._confirmed_locations = self.node_store.confirmed_locations(self.map_scope)
                except (OSError, sqlite3.Error) as exc:
                    self.debug('no_salvo_leitura', str(exc))
                else:
                    self._confirmed_scope = self.map_scope
            else:
                self._confirmed_scope = None
        pos = self.nav.position()
        now = time.monotonic()
        self.waiting_for_retry = False
        if self.waypoint_map is not None and self.map_scope != self.waypoint_map:
            self.last_skip = 'A rota ativa pertence a outro mapa.'
            return None
        route_points = set(self.waypoints) if self.waypoint_map is not None else None
        if waypoint is not None:
            route_points = {waypoint}
        self.retry_at = {ident: deadline for ident, deadline in self.retry_at.items() if deadline > now}
        self.done = {ident: finished for ident, finished in self.done.items()
                     if now - finished < exclude_seconds}
        self.gathered_nodes = {node: finished for node, finished in self.gathered_nodes.items()
                               if now - finished < exclude_seconds}
        rows = []
        player_world = report.get('player_position', {}).get('world')
        why = {}
        observed_names = set()
        def skip(reason, name):
            why.setdefault(reason, set()).add(name)
        for r in report.get('targets', ()):
            name = resolve_gather_name(r.get('source', {}).get('name', ''))
            observed_names.add(name)
            if self.names and name not in self.names:
                continue
            if not r.get('mastery_requirement_met'):
                skip('sem maestria', name); continue
            position = r.get('position', {})
            if not position.get('position_observed'):
                skip('sem posicao lida', name); continue
            if player_world is not None and position.get('world') != player_world:
                skip('posição fora do mundo atual', name); continue
            if self.memory is not None:
                self.memory.remember(self.map_scope, name, r['position']['position'])
            if self.radius and self.anchor is not None and math.dist(r['position']['position'][:2], self.anchor[:2]) > self.radius:
                skip('fora do raio', name); continue
            node = self.node_key(r)
            if route_points is not None:
                approach = self._confirmed_locations.get(node[2:]) if node is not None else None
                if approach not in route_points:
                    continue
            ident = format_gather_identity(r)
            if ident in self.retry_at:
                self.waiting_for_retry = True
                skip('aguardando nova tentativa', name); continue
            if ident in self.done or node in self.gathered_nodes:
                skip('coletado ha pouco', name); continue
            rows.append((math.dist(r['position']['position'], pos), ident, r))
        self.last_skip = '; '.join(f"{k}: {', '.join(sorted(v))}" for k, v in why.items())
        if self.names and not (self.names & observed_names):
            names = ', '.join(sorted(self.names))
            self.last_skip = f'A leitura do jogo não retornou: {names}'
        if not rows:
            try:
                import json
                from pathlib import Path
                dump = {'player': list(pos) if pos else None, 'anchor': list(self.anchor) if self.anchor else None,
                        'radius': self.radius, 'names': sorted(self.names) if self.names else None,
                        'skipped': self.last_skip,
                        'report_keys': {k: v for k, v in report.items() if k != 'targets' and isinstance(v, (str, int, float, bool, type(None)))},
                        'targets': [{'friendly': resolve_gather_name(r.get('source', {}).get('name', '')),
                                     'raw': r.get('source', {}).get('name'),
                                     'distance': r.get('distance_engine_units'),
                                     'mastery': r.get('mastery_requirement_met'),
                                     'observed': r.get('position', {}).get('position_observed'),
                                     'position': r.get('position', {}).get('position')} for r in report.get('targets', ())]}
                Path(__file__).resolve().parent.parent.joinpath('data', 'gather_debug.json').write_text(
                    json.dumps(dump, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
            except Exception:
                pass
            return None
        def route_rank(candidate):
            distance, _, row = candidate
            x, y, _ = row['position']['position']
            marker = (row.get('definition_id'), round(x, 1), round(y, 1))
            node = self.node_key(row)
            if node is not None and node[2:] in self._confirmed_locations:
                return (0, distance)
            return (1 if marker in self.catalog_markers else 2, distance)
        rows.sort(key=route_rank)
        visual_map = getattr(self.nav, 'visual_map', None)

        def on_ground(candidate):
            row = candidate[2]
            goal = row['position']['position']
            name = resolve_gather_name(row.get('source', {}).get('name', '')).casefold()
            if visual_map is not None and name in ('od', 'odyle') and visual_map.is_aerial_odyle(goal):
                return False
            return goal[2] - pos[2] <= AERIAL_HEIGHT

        ground = [candidate for candidate in rows if on_ground(candidate)]
        if self.ground_only:
            if not ground:
                self.last_skip = (self.last_skip + '; ' if self.last_skip else '') + 'spots no alto (modo so chao)'
                return None
            return ground[0]
        if getattr(self.nav, 'flight', False) and len(ground) < len(rows) and not self.can_fly():
            if not self._low_stamina_logged:
                self.log(f'Estamina de voo sem confirmação de {self.min_stamina:.0%}: procurando recursos no chão.')
                self._low_stamina_logged = True
            if not ground:
                self.last_skip = f'Recursos no alto. Voo exige estamina confirmada de {self.min_stamina:.0%}.'
                return None
            return ground[0]
        self._low_stamina_logged = False
        return rows[0]

    def can_fly(self):
        """Confirma o mínimo de estamina configurado para iniciar um voo."""
        try:
            ratio = self.reader.flight_stamina_ratio()
        except Exception:
            ratio = None
        if not isinstance(ratio, (int, float)) or not math.isfinite(ratio):
            return True        # estamina ilegível (sem calibração da barra): não impede o voo
        return ratio >= self.min_stamina

    def goto_next_waypoint(self):
        """Vai ao proximo ponto de rota; o raio passa a ser medido a partir dele."""
        self._wp_index = (self._wp_index + 1) % len(self.waypoints)
        goal = tuple(self.waypoints[self._wp_index])
        next_scan = time.monotonic()
        approach = {'reach': 1500.0}
        if self.waypoint_map is not None:
            approach = {'reach': 180.0, 'timeout': 60.0, 'max_retries': 1}
        self.log(f'Sem spot aqui; indo para o ponto {self._wp_index + 1} de {len(self.waypoints)}.')
        def interrupt():
            nonlocal next_scan
            if self.stop(): return 'cancelado'
            try:
                if self.attacked(self.transport.snapshot()): return 'atacado'
                now = time.monotonic()
                if now >= next_scan:
                    next_scan = now + 1.5
                    pick = self.next_spot(waypoint=goal) if self.waypoint_map else self.next_spot()
                    if self.waypoint_map is not None and self.map_scope != self.waypoint_map:
                        return 'mapa alterado'
                    if pick is not None:
                        return 'recurso encontrado'
            except TRANSIENT:
                pass
            return None
        arrived = False
        for _ in range(3):
            if self.stop(): return False
            try:
                result = self.nav.go(goal, interrupt=interrupt, allow_flight=False, **approach)
            except TRANSIENT:
                time.sleep(0.5); continue
            except RuntimeError as exc:
                self.log(f'Falha indo ao ponto ({exc}).')
                release = getattr(self.nav, 'release_all', None)
                if release: release()
                break
            if result == 'atacado':
                self.defend(); continue
            if result == 'recurso encontrado':
                if self.waypoint_map is None:
                    self._wp_index = (self._wp_index - 1) % len(self.waypoints)
                return True
            if result in ('cancelado', 'mapa alterado'):
                return False
            arrived = result is True
            break
        if arrived:
            self.anchor = goal
        time.sleep(1.5)        # deixa o jogo carregar os spots da regiao
        return True

    MAP_MIN_DISTANCE = 500.0    # 5 m: abaixo disso não vale abrir o mapa

    def map_approach(self, goal, interrupt):
        """Como o Gatherion: marca o destino no mapa (M) e deixa o jogo levar o personagem.

        Leva até a vertical do destino; a subida final (Od no alto) fica para o voo.
        Devolve o motivo da interrupção, 'chegou', 'parado' ou None (sem mapa).
        """
        marker = getattr(self.nav, 'visual_map', None)
        if marker is None or not hasattr(marker, 'mark'):
            self.log('Mapa desligado: indo sem marcar.')
            return None
        here = tuple(self.nav.position())
        flat = math.dist(here[:2], goal[:2])
        if flat < self.MAP_MIN_DISTANCE:
            self.log(f'Destino a {flat / 100:.0f} m na horizontal: perto demais para o mapa.')
            return None
        self.log(f'Abrindo o mapa para marcar o destino a {flat / 100:.0f} m.')
        for _ in range(4):           # destinos longos são marcados em etapas
            if self.stop(): return 'cancelado'
            try:
                marker.mark(goal)
            except RuntimeError as exc:
                self.log(f'Não consegui marcar no mapa ({exc}); seguindo sem o mapa.')
                return None
            best = math.dist(tuple(self.nav.position())[:2], goal[:2])
            improved_at = time.monotonic()
            while True:
                reason = interrupt()
                if reason: return reason
                time.sleep(0.3)
                try:
                    flat = math.dist(tuple(self.nav.position())[:2], goal[:2])
                except TRANSIENT:
                    continue
                if flat < self.MAP_MIN_DISTANCE * 0.6:
                    return 'chegou'
                if flat < best - 50:
                    best, improved_at = flat, time.monotonic()
                elif time.monotonic() - improved_at > 4.0:
                    break            # parou: chegou ao fim da etapa marcada ou travou
            if math.dist(tuple(self.nav.position())[:2], goal[:2]) >= best + 200:
                break
        return 'parado'

    def goto_known_node(self):
        """Vai ao ponto de recurso lembrado mais próximo cujo descanso acabou."""
        here = tuple(self.nav.position())
        now = time.monotonic()
        recent = {k for k, at in self._visited.items() if now - at < 60}
        pick = self.memory.nearest_ready(self.map_scope, here, names=self.names, route=self.route,
                                         anchor=self.anchor, radius=self.radius, exclude=recent)
        if pick is None:
            return False
        dist, key, entry = pick
        height_known = entry['pos'][2] is not None
        goal = (entry['pos'][0], entry['pos'][1], entry['pos'][2] if height_known else here[2])
        where = f"da rota {self.route}" if self.route else 'conhecido'
        self.log(f"Nada à vista; indo ao ponto {where} de {entry['name']} a {dist / 100:.0f} m.")
        next_scan = time.monotonic()
        travel_started = time.monotonic()

        def interrupt():
            nonlocal next_scan
            if self.stop(): return 'cancelado'
            if time.monotonic() - travel_started > self.policy.s['travel_max_s']: return 'tempo de viagem esgotado'
            try:
                if self.attacked(self.transport.snapshot()): return 'atacado'
                if time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + 1.5
                    if self.next_spot(self.policy.s['node_rest_s']) is not None:
                        return 'recurso encontrado'
            except TRANSIENT:
                pass
            return None

        result = None
        for _ in range(3):
            if self.stop(): return False
            try:
                result = self.map_approach(goal, interrupt)
                if result in ('cancelado', 'atacado', 'recurso encontrado', 'tempo de viagem esgotado'):
                    if result == 'atacado':
                        self.defend(); continue
                    break
                if not height_known:
                    break            # altura vem do jogo quando o recurso aparecer
                result = self.nav.go(goal, reach=400.0, interrupt=interrupt,
                                     allow_flight=not self.ground_only and self.can_fly())
            except TRANSIENT:
                time.sleep(0.5); continue
            except RuntimeError as exc:
                self.log(f'Falha indo ao ponto conhecido ({exc}).')
                release = getattr(self.nav, 'release_all', None)
                if release: release()
                break
            if result == 'atacado':
                self.defend(); continue
            break
        self._visited[key] = time.monotonic()
        if result == 'recurso encontrado':
            return True
        if result == 'cancelado':
            return False
        time.sleep(1.5)  # deixa o jogo carregar os recursos da região
        try:
            found = self.next_spot(self.policy.s['node_rest_s']) is not None
        except TRANSIENT:
            found = True
        if not found:
            # ainda não renasceu: descansa esse ponto e segue para outro
            self.memory.rest(self.map_scope, entry['name'], goal, self.policy.s['node_rest_s'])
            self.memory.save()
        return True

    def run(self, max_spots=None, radius=None, center=None):
        self.last_health = self.transport.snapshot().player_health
        self.radius = radius; self.anchor = tuple(center) if center else tuple(self.nav.position())
        self.nav.min_stamina = self.min_stamina
        if self.node_store is not None:
            try:
                self.catalog_markers = self.node_store.markers()
                self._confirmed_scope = None
                self._confirmed_locations.clear()
            except (OSError, sqlite3.Error) as exc:
                self.debug('catalogo_nos_leitura', str(exc))
        if radius: self.log(f'Farm no raio de {radius / 100:.0f} m; spot mais proximo (chao ou alto); voo com estamina >= {self.min_stamina:.0%}.')
        waiting = False
        settle_after_spot = False
        empty_scans = 0
        while not self.stop() and (max_spots is None or self.stats['spots'] < max_spots):
            self.expected_gather_key = None
            if self.policy.break_due():
                self.take_break()
                continue
            if self.policy.stalled():
                self.log('Nenhuma coleta ha muito tempo; reiniciando o ciclo de pontos.')
                self.policy.success()
                return self.stats
            land = getattr(self.nav, 'land', None)
            if settle_after_spot and land and land() is False:
                time.sleep(0.5)
                continue
            settle_after_spot = False
            refresh = getattr(self, 'refresh_names', None)
            if refresh is not None:
                try: self.names = refresh()
                except Exception: pass
            scoped_route = self.waypoint_map is not None and bool(self.waypoints)
            active_waypoint = tuple(self.waypoints[max(0, self._wp_index)]) if scoped_route else None
            try:
                rest = self.policy.s['node_rest_s']
                pick = self.next_spot(rest, waypoint=active_waypoint) if scoped_route else self.next_spot(rest)
            except TRANSIENT as exc:
                empty_scans = 0
                self.debug('leitura_transitoria', str(exc)[:120]); time.sleep(0.5); continue
            if pick is None:
                if self.waypoint_map is None and not self.names and self.prompt():                      # F na tela = tem spot aqui, mesmo fora da lista
                    self.log('F visivel aqui; coletando.')
                    presses = self.collect_here()
                    if presses: self.stats['spots'] += 1
                    continue
                route_matches_map = self.waypoint_map is None or self.map_scope == self.waypoint_map
                if self.waypoints and route_matches_map and not self.waiting_for_retry:
                    empty_scans += 1
                    if empty_scans < 2:
                        self.log(getattr(self, 'last_skip', '') or 'Confirmando se há recursos antes de mudar de ponto.')
                        time.sleep(0.75)
                        continue
                    empty_scans = 0
                    if land and land() is False:
                        time.sleep(0.5)
                        continue
                    if self.goto_next_waypoint():
                        waiting = False; continue
                if self.memory is not None and not self.waiting_for_retry and self.goto_known_node():
                    waiting = False; continue
                skip = getattr(self, 'last_skip', '')
                if not waiting or skip != getattr(self, '_shown_skip', None):
                    self._shown_skip = skip
                    if self.waiting_for_retry:
                        self.log('Recurso ainda visível. Aguardando para tentar de novo.')
                    else:
                        self.log('Nenhum spot no raio. Aguardando nascer...' + (f' (descartados: {skip})' if skip else ' (nenhum spot selecionado visivel)'))
                    land = getattr(self.nav, 'land', None)
                    if land and not waiting: land()
                waiting = True
                if self.attacked(self.transport.snapshot()): self.defend()
                time.sleep(3); continue
            waiting = False
            empty_scans = 0
            if scoped_route and self._wp_index < 0:
                self._wp_index = 0
            settle_after_spot = True
            dist, ident, row = pick
            self.expected_gather_key = tuple(row.get('object_key') or ()) or None
            goal = tuple(row['position']['position'])
            node = self.node_key(row)
            approach = self.ground_approaches.get(node, goal)
            storage_key = (self.map_scope, *node[2:]) if self.map_scope and node else None
            if self.node_store is not None and storage_key is not None and approach == goal:
                try:
                    saved = self.node_store.load(storage_key)
                    if saved and math.dist(saved, goal) <= 450.0:
                        approach = saved
                except (OSError, sqlite3.Error) as exc:
                    self.debug('no_salvo_leitura', str(exc))
            name = resolve_gather_name(row['source']['name'])
            x, y, z = goal
            self.log(f'Indo para {name} a {dist / 100:.1f} m. Destino no mapa ({x:.1f}, {y:.1f}, {z:.1f}).')

            travel_started = time.monotonic()

            def interrupt():
                if self.stop(): return 'cancelado'
                if time.monotonic() - travel_started > self.policy.s['travel_max_s']: return 'tempo de viagem esgotado'
                try:
                    snapshot = self.transport.snapshot()
                    if self.attacked(snapshot): return 'atacado'
                    prompt_reach = 450.0   # F visivel ja confirma o alcance (chao e voo)
                    if math.dist(self.nav.position(), goal) < prompt_reach and self.prompt(strict=False):
                        self.expected_gather_key = None   # o F perto do destino vale, mesmo com outra chave de seleção
                        return 'F apareceu'
                except TRANSIENT as exc:            # leitura pegou o jogo no meio de uma atualizacao
                    self.debug('leitura_transitoria', str(exc)[:120])
                return None

            transient = 0
            while not self.stop():
                try:
                    early = self.map_approach(approach, interrupt)
                    if early in ('cancelado', 'atacado', 'F apareceu', 'tempo de viagem esgotado'):
                        result = early
                    else:
                        result = self.nav.go(approach, reach=110.0, interrupt=interrupt,
                                         allow_flight=approach == goal)
                except TRANSIENT as exc:
                    transient += 1
                    self.debug('leitura_transitoria', str(exc)[:120])
                    if transient > 5:
                        self.log('Leituras falhando seguidamente; pulando esse spot.'); result = 'leitura instavel'; break
                    for fn in (getattr(self.nav, 'release_all', None), lambda: self.nav.set_running(False)):
                        try:
                            if fn: fn()
                        except Exception: pass
                    time.sleep(0.5); continue
                except RuntimeError as exc:
                    self.log(f'Falha na navegacao ({exc}); soltando comandos e pulando esse spot.')
                    release = getattr(self.nav, 'release_all', None)
                    if release: release()
                    result = 'falha navegacao'; break
                self.debug('nav_resultado', result)
                if result == 'atacado':
                    self.defend(); continue    # volta a ir para o mesmo spot
                if result == 'aguardando estamina':
                    self.log('Sem estamina para esse spot no alto; indo para outro.')
                    self.retry_at[ident] = time.monotonic() + self.policy.s['skip_retry_s']
                    break
                if result == 'sem montaria':
                    self.log('Aguardando poder montar no pet...'); time.sleep(3); continue
                if result == 'pouso pendente':
                    time.sleep(0.5)
                    continue
                break
            if self.stop(): break
            if result == 'aguardando estamina':
                continue                                   # ja marcado para rever em ~30 s
            if result in ('voo sem progresso', 'voo interrompido'):
                self.log('Voo nao chegou nesse spot; pulando para o proximo.')
                self.retry_at[ident] = time.monotonic() + self.policy.s['skip_retry_s']; continue
            if result not in ('F apareceu', True) and self.prompt(strict=False):
                self.log('F de coleta visível perto do destino; coletando.')
                self.expected_gather_key = None
                result = 'F apareceu'
            if result not in ('F apareceu', True):
                self.ground_approaches.pop(node, None)
                self.save_ground_approach(storage_key, None)
                self.log('Não consegui chegar a esse spot; tentando outro.')
                self.retry_at[ident] = time.monotonic() + self.policy.s['skip_retry_s']
                self.register_failure(); continue
            prepare = getattr(self.nav, 'prepare_collect', None)
            if prepare is not None and not prepare() and not self.prompt():
                self.retry_at[ident] = time.monotonic() + self.policy.s['skip_retry_s']
                continue
            ground_point = None
            read_movement = getattr(self.nav, '_flight_state', None)
            if node is not None and read_movement is not None:
                try:
                    state = read_movement()
                    if state['movement']['MovementMode'] == 1:
                        point = tuple(state['position']['position'])
                        if math.dist(point, goal) <= 450.0:
                            ground_point = point
                except TRANSIENT:
                    pass
            presses = self.collect_here(goal=goal)
            if self.position_reset:
                return self.stats
            if self.needs_reapproach or presses == 0:
                self.ground_approaches.pop(node, None)
                if self.waypoint_map is None:
                    self.save_ground_approach(storage_key, None)
                failures = self.approach_failures.get(ident,0)+1
                self.approach_failures[ident] = failures
                if failures >= self.policy.s['drop_after']:
                    self.log('Coleta nao confirmada apos varias aproximacoes; pulando esse spot.')
                    self.approach_failures.pop(ident, None)
                    self.retry_at[ident] = time.monotonic() + self.policy.s['skip_retry_s']
                self.register_failure()
                continue
            self.approach_failures.pop(ident,None)
            self.log(f'Spot concluído ({presses} coleta(s)).')
            finished = time.monotonic()
            self.done[ident] = finished
            if node is not None:
                self.gathered_nodes[node] = finished
                if ground_point is not None and self.waypoint_map is None:
                    self.ground_approaches[node] = ground_point
                    self.save_ground_approach(storage_key, ground_point)
            self.stats['spots'] += 1
            if self.memory is not None:
                self.memory.rest(self.map_scope, name, goal, self.policy.s['node_rest_s'], gathered=True)
                self.memory.save()
            self.policy.success()
            self.pause(self.policy.interval())
        if settle_after_spot and land:
            land()
        return self.stats

    def pause(self, seconds, *, defend=True):
        """Espera interrompivel; revida se for atacado durante a espera."""
        end = time.monotonic() + seconds
        while not self.stop() and time.monotonic() < end:
            if defend:
                try:
                    if self.attacked(self.transport.snapshot()): self.defend()
                except TRANSIENT:
                    pass
            time.sleep(min(1.0, max(0.0, end - time.monotonic())))

    def land_quietly(self):
        land = getattr(self.nav, 'land', None)
        for fn in (land, getattr(self.nav, 'release_all', None)):
            try:
                if fn: fn()
            except Exception:
                pass

    def take_break(self):
        duration = self.policy.break_duration()
        self.land_quietly()
        self.log(f'Pausa programada de {duration / 60:.0f} min (ritmo de jogador).')
        self.pause(duration)
        self.policy.break_finished()
        if not self.stop():
            self.log('Pausa terminada; voltando a coletar.')

    def register_failure(self):
        if self.policy.failure():
            wait = self.policy.s['fail_wait_s']
            self.land_quietly()
            self.log(f'{self.policy.s["fail_limit"]} falhas seguidas; aguardando {wait / 60:.0f} min antes de continuar.')
            self.pause(wait)

    def save_ground_approach(self, key, point):
        if self.node_store is not None and key is not None:
            try:
                self.node_store.save(key, point)
                if key[0] == self._confirmed_scope:
                    if point is None:
                        self._confirmed_locations.pop(key[1:], None)
                    else:
                        self._confirmed_locations[key[1:]] = tuple(point)
            except (OSError, sqlite3.Error) as exc:
                self.debug('no_salvo_gravacao', str(exc))
