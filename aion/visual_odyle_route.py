"""Continuous foreground gathering with visual combat interruption."""
import math
import time

from .combat_protocol import valid_attacker, valid_target
from .live_odyle_reader import ResourceReadInterrupted
from .gather_interaction import InteractionUnconfirmed, gather_interaction
from .macro_service import DEFAULT_COMBO
from .visual_map_navigation import RouteMarkerUnconfirmed
from .visual_flight import (DEFAULT_TAKEOFF, OdylePromptUnconfirmed, OdyleUnavailable, ResourceArrivalUnconfirmed, StaminaRecoveryNeeded,
                            FALLING_MODE, FLYING_MODE, RouteHold, approach_resource, collect_odyle, current_motion,
                            finish_collection_landing)


class GatherUnderAttack(RuntimeError):
    def __init__(self, attacker, target=None, *, visual=False):
        super().__init__(f'Ataque de {attacker} confirmado.')
        self.attacker = attacker
        self.target = target
        self.visual = visual


class UnidentifiedGatherDamage(RuntimeError):
    def __init__(self, health):
        super().__init__('Queda de HP confirmada em duas leituras.')
        self.health = health


class GatherDamageMonitor:
    def __init__(self, hud, *, on_ground=lambda image: False, native_attack=lambda: None, clock=time.monotonic):
        self.hud = hud
        self.on_ground = on_ground
        self.native_attack = native_attack
        self.clock = clock
        self.last = None
        self.lower_reads = 0
        self.next_read = 0.0
        self.prior_attack_messages = None

    def observe(self, image):
        native = self.native_attack()
        if native is not None:
            raise native
        now = self.clock()
        if now < self.next_read:
            return
        self.next_read = now + .22
        health = self.hud.player_health(image)
        if health is None:
            self.lower_reads = 0
            return
        if self.prior_attack_messages is None:
            self.prior_attack_messages = self.hud.incoming_attackers(image)
        previous = self.last
        if previous is None or health[1] != previous[1]:
            self.last = health
            self.lower_reads = 0
            return
        loss = previous[0] - health[0]
        if loss > 0 and health[0] > 0:
            messages = self.hud.incoming_attackers(image)
            attackers = {name for name, _ in messages - self.prior_attack_messages}
            if len(attackers) == 1:
                raise GatherUnderAttack(next(iter(attackers)))
            if (not attackers and self.hud.damage_numbers_visible(image) is True
                    and self.on_ground(image)):
                attacker = self.hud.selected_hostile(image)
                if attacker:
                    raise GatherUnderAttack(attacker, visual=True)
        if loss < max(100, health[1] * .01):
            self.last = health
            self.lower_reads = 0
            return
        self.lower_reads += 1
        if self.lower_reads >= 2:
            if health[0] == 0:
                raise RuntimeError('HP zerado em duas leituras. Rota interrompida.')
            raise UnidentifiedGatherDamage(health)


def wait_after_damage(nav, gauge, hud, previous_messages, *, cancelled, report, native_attack=lambda: None,
                      damaged_health=None, native_health=lambda: None, sleep=time.sleep):
    report('Queda de HP detectada. Verificando se o alvo selecionado continua atacando.')
    baseline = None
    previous = damaged_health
    previous_native = False
    hit_reads_remaining = 0
    stable_reads = 0
    critical_reads = 0
    for _ in range(16):
        if cancelled():
            return None
        attack = native_attack()
        if attack is not None:
            return attack
        image, _ = nav.capture()
        grounded = gauge.ratio(image) is not None
        combat_view = grounded or gauge.airborne_ratio(image) is None
        live_health = native_health() if combat_view else None
        health = (live_health or hud.player_health(image)) if combat_view else None
        using_native = live_health is not None
        if not combat_view or using_native != previous_native:
            previous = None
            hit_reads_remaining = 0
        previous_native = using_native
        if combat_view and health is None and hud.damage_numbers_visible(image) is True:
            attacker = hud.selected_hostile(image)
            if isinstance(attacker, str) and attacker:
                return GatherUnderAttack(attacker, visual=True)
        if health is None:
            baseline = None
            stable_reads = critical_reads = 0
        elif health[0] / health[1] < .20:
            baseline = None
            stable_reads = 0
            critical_reads += 1
            if critical_reads >= 2:
                raise RuntimeError('HP crítico confirmado. Rota pausada.')
        else:
            critical_reads = 0
            if previous is not None and health[1] == previous[1] and health[0] < previous[0]:
                hit_reads_remaining = 3
            previous = health
            attackers = {name for name, _ in hud.incoming_attackers(image) - previous_messages}
            if len(attackers) == 1:
                return next(iter(attackers))
            if not attackers and (hit_reads_remaining > 0 or hud.damage_numbers_visible(image) is True):
                attacker = hud.selected_hostile(image)
                if isinstance(attacker, str) and attacker:
                    return GatherUnderAttack(attacker, visual=True)
            if not grounded:
                baseline = None
                stable_reads = 0
                hit_reads_remaining = max(0, hit_reads_remaining - 1)
                sleep(.45)
                continue
            if (baseline is None or health[1] != baseline[1]
                    or baseline[0] - health[0] >= max(100, health[1] * .01)):
                baseline = health
                stable_reads = 0
            elif health[0] > baseline[0]:
                baseline = health
            stable_reads += 1
            if stable_reads >= 5:
                report('HP estabilizado no chão. Retomando a coleta.')
                return None
        hit_reads_remaining = max(0, hit_reads_remaining - 1)
        sleep(.45)
    if not cancelled():
        raise RuntimeError('O HP no chão não estabilizou. Rota pausada.')
    return None


def defend_with_automatic_attack(attacker, command, *, target=None, visual=False, cancelled, report, sleep=time.sleep,
                                 clock=time.monotonic):
    if cancelled():
        return
    report(f'Acionando o Ataque automático contra {attacker}.')
    options = {'attacker': attacker}
    if target is not None:
        options['target'] = target
    if visual:
        options['visual'] = True
    status = command('defend', **options)
    try:
        deadline = clock() + 93
        while not cancelled() and clock() < deadline:
            if status.get('state') == 'error':
                raise RuntimeError(status.get('message') or 'Falha no Ataque automático.')
            result = status.get('defense_result')
            if result == 'defeated':
                return
            if result == 'target_lost':
                selected = status.get('target_label') or 'nenhum alvo'
                raise RuntimeError(f'O Ataque automático perdeu o alvo {attacker}. Seleção do jogo: {selected}.')
            if result != 'pending':
                raise RuntimeError(f'O Ataque automático encerrou sem confirmar a derrota de {attacker}.')
            sleep(.30)
            status = command('status')
        if not cancelled():
            raise RuntimeError(f'O Ataque automático não confirmou a derrota de {attacker}.')
    finally:
        status = command('stop')
        deadline = clock() + 3
        while status.get('running') or status.get('macro_active') is True:
            if clock() >= deadline:
                raise RuntimeError('O desligamento do Ataque automático ainda não foi confirmado.')
            sleep(.2)
            status = command('status')


def defend_against(attacker, nav, gauge, hud, press, *, cancelled, report,
                   combo=DEFAULT_COMBO, sleep=time.sleep, clock=time.monotonic):
    combo = combo or DEFAULT_COMBO
    report(f'Pausando a coleta para defender de {attacker}.')
    deadline = clock() + 90
    next_skill_at = 0
    target_attempts = 0
    attacks = 0
    baseline = None
    while not cancelled() and clock() < deadline:
        image, _ = nav.capture()
        hp = hud.player_health(image)
        if hp is None or gauge.ratio(image) is None:
            sleep(.22)
            continue
        if hp[0] == 0 or hp[0] / hp[1] < .20:
            raise RuntimeError('HP baixo durante a autodefesa. Rota pausada.')
        if baseline is None:
            baseline = hud.defeat_messages(image, attacker)
        elif attacks and hud.defeat_messages(image, attacker) - baseline:
            return
        if hud.moving(image):
            if cancelled():
                return
            press(0x1A, duration=.1)
            sleep(.25)
            continue
        if not hud.selected_aggressive(image, attacker):
            if not attacks and target_attempts < 3 and not cancelled():
                press(0x2B)
                target_attempts += 1
            sleep(.4)
            continue
        if cancelled():
            return
        target_attempts = 0
        if clock() < next_skill_at:
            sleep(.22)
            continue
        slot, delay = combo[attacks % len(combo)]
        press(0x1D + slot)
        attacks += 1
        next_skill_at = clock() + delay
        sleep(.22)
    if not cancelled():
        raise RuntimeError(f'Derrota de {attacker} nao confirmada. Rota pausada.')


def wait_for_focus(foreground, cancelled, report_seconds, *, seconds=12, clock=time.monotonic, sleep=time.sleep):
    deadline = clock() + seconds
    displayed = None
    while not cancelled():
        if foreground():
            return True
        remaining = math.ceil(deadline - clock())
        if remaining <= 0:
            break
        if remaining != displayed:
            report_seconds(remaining)
            displayed = remaining
        sleep(.12)
    return False


def collect_resource(nav, gauge, hud, press, click, node, read_nodes, *, cancelled, observe,
                     min_takeoff, tilt=None, sleep=time.sleep, clock=time.monotonic,
                     read_movement=lambda: None, report=lambda message: None, read_location=lambda: None,
                     check_priority=lambda: None, wait_action=None, flight_policy=None, force_flight=False, check_notice=lambda image: None):
    pause = sleep if wait_action is None else wait_action

    def frame():
        if cancelled():
            raise RuntimeError('Coleta interrompida.')
        check_priority()
        image, _ = nav.capture()
        observe(image)
        return image

    def current_target(nodes):
        return next((candidate for candidate in nodes
                     if candidate.available and candidate.name == node.name and candidate.position == node.position),
                    None)

    def skip(message):
        exc = OdyleUnavailable(message)
        exc.safely_landed = gauge.ratio(frame()) is not None
        raise exc

    def named_prompt(image):
        if not hud.gather_action(image):
            return False
        position = hud.resource_position(image, node.name)
        return position is not None and abs(position[0] - image.width / 2) <= image.width * .11

    airborne_charge = None
    if node.distance > node.reach:
        airborne_charge = approach_resource(
            nav, gauge, hud, press, click, target=node.point, frame=frame, cancelled=cancelled,
            sleep=sleep, clock=clock, nearby_check=named_prompt, min_takeoff=min_takeoff,
            read_movement=read_movement, report=report,
            read_location=read_location, check_priority=check_priority, wait_action=wait_action,
            flight_policy=flight_policy,
        )
    if airborne_charge is not None or force_flight:
        return collect_odyle(
            nav, gauge, hud, press, click, cancelled=cancelled, target=node.point, tilt=tilt,
            observe=observe, verify_live=lambda point: current_target(read_nodes()) is not None,
            min_takeoff=min_takeoff, approach=False, resource_name=node.name,
            sleep=sleep, clock=clock, airborne_charge=airborne_charge,
            read_movement=read_movement, report=report,
            read_location=read_location, check_priority=check_priority, wait_action=wait_action,
            flight_policy=flight_policy, check_notice=check_notice,
        )
    nodes = read_nodes()
    target = current_target(nodes)
    if target is None:
        skip(f'{node.name} ficou indisponível.')
    if target.distance > target.reach:
        if ((flight_policy is None or flight_policy.flight != 'ground')
                and target.rise > max(300, target.reach) and hud.resource_position(frame(), node.name) is not None):
            return collect_odyle(
                nav, gauge, hud, press, click, cancelled=cancelled, target=node.point, tilt=tilt,
                observe=observe, verify_live=lambda point: current_target(read_nodes()) is not None,
                min_takeoff=min_takeoff, approach=False, resource_name=node.name, sleep=sleep, clock=clock,
                read_movement=read_movement, report=report,
                read_location=read_location, check_priority=check_priority, wait_action=wait_action,
                flight_policy=flight_policy, check_notice=check_notice,
            )
        skip(f'{node.name} ficou fora do alcance após a aproximação.')

    contenders = [other for other in nodes if other.distance <= other.reach and other != target]
    image = frame()
    receipts = hud.resource_receipts(image, node.name)
    for _ in range(8):
        image = frame()
        if (gauge.ratio(image) is not None and hud.gather_action(image)
                and (not contenders or named_prompt(image))):
            break
        pause(.20)
    else:
        skip(f'Aviso de coleta de {node.name} não confirmado.')

    try:
        return gather_interaction(
            resource=node.name, frame=frame, press=press,
            read_receipts=lambda current: hud.resource_receipts(current, node.name), baseline=receipts,
            action_visible=hud.gather_action, target_prompt=named_prompt, check_notice=check_notice,
            check_priority=check_priority, pause=pause, clock=clock, repeat=False,
            panel_active=hud.collection_panel,
        )
    except InteractionUnconfirmed as exc:
        if current_target(read_nodes()) is None:
            return False
        error = OdylePromptUnconfirmed(str(exc))
        error.safely_landed = gauge.ratio(frame()) is not None
        raise error from exc


def reenter_after_inactivity(nav, hud, press, *, cancelled, paused, valid_player, report,
                             clock=time.monotonic, sleep=time.sleep):
    """Confirm each actual login screen before sending its input."""
    for expected, next_stage, wait in (('inatividade', 'servidor', 15), ('servidor', 'personagem', 28),
                                       ('personagem', None, 45)):
        if cancelled() or paused() or hud.reentry_stage(nav.capture()[0]) != expected:
            return False
        press(0x09, duration=.16)
        report(f'Reentrada por inatividade. Aguardando {next_stage or "o personagem"}.')
        deadline = clock() + wait
        while clock() < deadline and not cancelled() and not paused():
            if next_stage is None:
                if valid_player():
                    break
            elif hud.reentry_stage(nav.capture()[0]) == next_stage:
                break
            sleep(.50)
        else:
            return False
    return not cancelled() and not paused()


def run_odyle_route(nav, gauge, hud, visits, press, click, *, cancelled, report,
                    tilt=None, live_reader=None, min_takeoff=DEFAULT_TAKEOFF, selected=None,
                    defense_combo=DEFAULT_COMBO, combat_command=None, defense_status=lambda: {},
                    sleep=time.sleep, session=None):
    if not 0 < min_takeoff <= 1:
        raise ValueError('O minimo para decolar precisa estar entre 1% e 100%.')
    attempted_nearby_for = None
    recovering = False
    aerial_spots = session.aerial_spots if session is not None else set()
    retry_after = session.retry_after if session is not None else {}
    policy = session.policy if session is not None else None
    wait_for_stamina_only = (selected is None or set(selected) == {'Od'}
                             or (policy is not None and policy.flight == 'always'))
    if policy is not None and policy.flight == 'ground':
        wait_for_stamina_only = False

    def read_nodes():
        def check_interrupted():
            if cancelled():
                return True
            check_priority()
            return False

        return live_reader.resources(cancelled=check_interrupted, sleep=wait_action)[0]

    def eligible(point):
        return nav.calibration.click_point(point, nav.reference.size) is not None

    def read_movement():
        return defense_status().get('flight_motion')

    def read_location():
        return defense_status().get('route_position')

    def on_ground(image):
        return gauge.ratio(image) is not None

    last_attack_at = time.monotonic()
    last_notice_at = -float("inf")

    def native_attack():
        nonlocal last_attack_at
        candidate = defense_status().get('defense_candidate')
        if not candidate:
            return None
        stamp = candidate.get('observed_at')
        target = candidate.get('target')
        if (type(stamp) not in (int, float) or not last_attack_at < stamp
                or not 0 <= time.monotonic() - stamp < 3 or not valid_target(target)):
            return None
        last_attack_at = stamp
        name = candidate.get('attacker', '').partition(' (')[0]
        return GatherUnderAttack(name if valid_attacker(name) else 'agressor selecionado', target)

    def monitor_damage():
        return GatherDamageMonitor(hud, on_ground=on_ground, native_attack=native_attack)

    def check_notice(image):
        nonlocal last_notice_at
        if session is None or time.monotonic() - last_notice_at < 1.2:
            return
        last_notice_at = time.monotonic()
        reason = hud.route_notice(image)
        if reason:
            session.pause_reason = reason
            session.pause.set()
            raise RouteHold(reason, requires_operator=True)

    def check_priority():
        if cancelled():
            raise RuntimeError('Coleta interrompida.')
        attack = native_attack()
        if attack is not None:
            raise attack
        if session is not None:
            if session.pause.is_set():
                raise RouteHold('Rota pausada pelo operador.')
            health = native_health()
            if health is not None and health[0] == 0:
                raise RouteHold('Personagem derrotado. Aguardando retorno ao mundo.', requires_operator=True)
            if health is not None and health[0] < health[1] * .20:
                raise RouteHold('HP crítico. Aguardando recuperação.')

    def wait_action(seconds):
        if combat_command is None and session is None:
            sleep(seconds)
            return
        intervals = math.ceil(seconds / .08)
        for _ in range(intervals):
            check_priority()
            sleep(seconds / intervals)
        check_priority()

    def native_health():
        sample = defense_status().get('defense_health')
        if sample is not None:
            hp, maximum, sampled_at = sample
            if 0 <= time.monotonic() - sampled_at < 2:
                return hp, maximum
        return None

    damage = monitor_damage()

    def respond_to_damage(exc, map_target=None):
        nonlocal damage, last_attack_at
        if isinstance(exc, GatherUnderAttack):
            attack = exc
        else:
            attacker = wait_after_damage(nav, gauge, hud, damage.prior_attack_messages,
                                         cancelled=cancelled, report=report, native_attack=native_attack,
                                         damaged_health=exc.health, native_health=native_health, sleep=sleep)
            attack = GatherUnderAttack(attacker) if isinstance(attacker, str) else attacker
        if attack is not None:
            if combat_command is not None:
                if cancelled():
                    return
                image, _ = nav.capture()
                if (hud.route_flight_dialog(image) is True or hud.map_panel_visible(image) is True
                        or (map_target is not None and isinstance(nav.verify_point(map_target, image), tuple))):
                    press(0x29)
                    sleep(.20)
                    image, _ = nav.capture()
                mode, _ = current_motion(read_movement, time.monotonic)
                if mode in (FALLING_MODE, FLYING_MODE) or type(gauge.airborne_ratio(image)) in (int, float):
                    report('Interrompendo o voo para responder ao ataque.')
                    if not finish_collection_landing(
                            nav.capture, gauge, press, read_movement=read_movement,
                            read_height=lambda image: hud.flight_height(image, offset=gauge.air_offset),
                            cancelled=cancelled, sleep=sleep, clock=time.monotonic, report=report):
                        if cancelled():
                            return
                        raise RuntimeError('Pouso não confirmado para iniciar a autodefesa.')
                    image, _ = nav.capture()
                if not cancelled() and hud.moving(image) is True:
                    press(0x1A, duration=.10)
                    sleep(.15)
                if session is not None:
                    session.log('defesa', attack.attacker)
                defend_with_automatic_attack(attack.attacker, combat_command, target=attack.target,
                                             visual=attack.visual,
                                             cancelled=cancelled, report=report, sleep=sleep)
            else:
                defend_against(attack.attacker, nav, gauge, hud, press, combo=defense_combo,
                               cancelled=cancelled, report=report, sleep=sleep)
            if session is not None and not cancelled():
                for _ in range(3):
                    image, _ = nav.capture()
                    if hud.loot_prompt(image) and gauge.ratio(image) is not None:
                        if not cancelled():
                            press(0x09, duration=.16)
                            session.log('saque', attack.attacker)
                        break
                    sleep(.14)
            report(f'{attack.attacker} derrotado. Retomando a coleta.' if not cancelled() else 'Coleta interrompida.')
            last_attack_at = time.monotonic()
        damage = monitor_damage()

    def wait_for_route_retry(seconds):
        if combat_command is None:
            sleep(seconds)
            return
        for _ in range(math.ceil(seconds / .15)):
            if cancelled():
                return
            attack = native_attack()
            if attack is not None:
                respond_to_damage(attack)
                return
            sleep(.15)

    def finish(node, outcome):
        if session is not None and node is not None:
            session.finish(node, outcome, aerial=node.visit_key in aerial_spots)
            if outcome != 'coletado' and policy.capture_failures and not cancelled():
                try:
                    session.capture_failure(nav.capture()[0])
                except OSError as exc:
                    session.log('diagnóstico', str(exc))

    def hold(reason, *, stop_movement=False, record=True):
        if session is not None and record:
            session.log('pausa', reason)
        if stop_movement and not cancelled():
            image, _ = nav.capture()
            if hud.route_flight_dialog(image) is True or hud.map_panel_visible(image) is True:
                press(0x29)
            mode, _ = current_motion(read_movement, time.monotonic)
            if mode in (FALLING_MODE, FLYING_MODE) or gauge.airborne_ratio(image) is not None:
                if not finish_collection_landing(
                        nav.capture, gauge, press, read_movement=read_movement,
                        read_height=lambda current: hud.flight_height(current, offset=gauge.air_offset),
                        cancelled=cancelled, sleep=sleep, clock=time.monotonic, report=report):
                    raise RuntimeError('Confira o pouso no jogo antes de retomar a rota.')
            elif session is not None and session.resume_target is not None and hud.moving(image) is True:
                press(0x1A, duration=.10)
        report(reason)

    held = False
    while not cancelled():
        if session is not None:
            now = session.clock()
            health = native_health()
            if health is not None:
                session.defeated = health[0] == 0
            if session.defeated:
                hold('Personagem derrotado. Aguardando retorno ao mundo.')
                held = True
                sleep(.4)
                continue
            if session.pause.is_set():
                hold(session.pause_reason or 'Rota pausada. Clique em Retomar para continuar.',
                     stop_movement=not held and session.pause_reason is None)
                held = True
                sleep(.30)
                continue
            if policy.break_interval and now >= session.break_at:
                session.wait_until = max(session.wait_until, now + policy.break_duration)
                session.break_at = session.wait_until + policy.break_interval
            if now < session.wait_until:
                if not held:
                    session.log('pausa', 'Descanso programado ou após sequência de falhas.')
                hold(f'Rota em descanso. Retomada em {math.ceil(session.wait_until - now)} s.', record=False)
                held = True
                wait_for_route_retry(.40)
                continue
            if held:
                session.last_progress = now
                held = False
            if health is not None and health[0] < health[1] * .20:
                hold('HP crítico. Aguardando recuperação.')
                held = True
                sleep(.4)
                continue
            if policy.watchdog and now - session.last_progress >= policy.watchdog:
                session.pause_reason = 'Tempo sem coleta excedido. Confira o jogo e clique em Retomar.'
                session.pause.set()
                hold(session.pause_reason)
                held = True
                continue
        image, _ = nav.capture()
        try:
            damage.observe(image)
        except (GatherUnderAttack, UnidentifiedGatherDamage) as exc:
            respond_to_damage(exc)
            continue
        if session is not None and session.focus_lost:
            hold('Confirmando posição e pouso após a volta ao jogo.', stop_movement=True)
            session.focus_lost = False
            continue
        stamina = gauge.ratio(image)
        if session is not None and stamina is None and gauge.airborne_ratio(image) is None:
            if policy.reenter_inactive and hud.reentry_stage(image) == 'inatividade':
                session.log('reentrada', 'Aviso de inatividade reconhecido.')
                if reenter_after_inactivity(
                        nav, hud, press, cancelled=cancelled, paused=session.pause.is_set,
                        valid_player=lambda: on_ground(nav.capture()[0]) and native_health() is not None,
                        report=report, sleep=sleep):
                    session.last_progress = session.clock()
                    continue
                session.pause_reason = 'Reentrada sem confirmação. Confira o Aion 2 e clique em Retomar.'
                session.pause.set()
                hold(session.pause_reason)
                held = True
                continue
            try:
                check_notice(image)
            except RouteHold as exc:
                hold(str(exc))
                held = True
                continue
        if stamina is not None and stamina < min_takeoff:
            recovering = True
        if wait_for_stamina_only and recovering and (stamina is None or stamina < min_takeoff):
            current = 'sem leitura' if stamina is None else f'{stamina:.0%}'
            report(f'Recarregando estamina no chao ({current}). Meta para decolar: {min_takeoff:.0%}.')
            wait_for_route_retry(.65)
            continue
        recovering = False
        now = time.monotonic()
        for key, expiry in tuple(retry_after.items()):
            if expiry <= now:
                del retry_after[key]
        resting = visits.resting() | retry_after.keys()
        node = None
        if selected is not None:
            try:
                nodes = read_nodes()
            except GatherUnderAttack as exc:
                respond_to_damage(exc)
                continue
            except RouteHold:
                continue
            except ResourceReadInterrupted as exc:
                report(f'{exc} Tentando ler os recursos novamente.')
                wait_for_route_retry(2)
                continue
            available = [candidate for candidate in nodes
                         if candidate.available and candidate.name in selected
                         and candidate.visit_key not in resting and eligible(candidate.point)]
            if session is not None:
                location = read_location()
                origin = location[0] if location is not None and 0 <= now - location[1] <= 1.25 else None
                available = session.candidates(available, origin)
            node = next((candidate for candidate in available
                         if (session is not None and not session.needs_flight(candidate)
                             and candidate.visit_key not in aerial_spots)
                         or (session is None and candidate.name != 'Od' and candidate.visit_key not in aerial_spots)
                         or (stamina is not None and stamina >= min_takeoff)), None)
            if node is None:
                if available:
                    report(f'Aguardando estamina para decolar ({min_takeoff:.0%}).')
                elif retry_after:
                    report('Aguardando para tentar novamente os destinos sem confirmação no mapa.')
                else:
                    report('Nenhum recurso selecionado está ativo na área calibrada. Aguardando.')
                wait_for_route_retry(3 if session is not None else 5)
                continue
            target = node.point
        elif live_reader is not None:
            try:
                target = live_reader.nearest(resting, eligible)
            except ResourceReadInterrupted as exc:
                report(f'{exc} Tentando ler os recursos novamente.')
                wait_for_route_retry(2)
                continue
            if target is None:
                report('Nenhum Od ativo confirmado dentro da area calibrada. Aguardando.')
                wait_for_route_retry(8)
                continue
        else:
            try:
                target = nav.odyle_destination(resting)
            except RuntimeError:
                if not resting:
                    raise
                report('Aguardando os pontos de Odyle sairem do descanso.')
                wait_for_route_retry(2)
                continue

        name = node.name if node is not None else 'Odyle'
        visit = node.visit_key if node is not None else target
        selected_at = time.monotonic()
        intercepted = False

        def prioritize_nearby():
            nonlocal intercepted, attempted_nearby_for
            intercepted = True
            attempted_nearby_for = target
            report('Od visivel perto do personagem. Pausando o trajeto para verificar a coleta.')

        if session is not None and node is not None:
            session.begin(node)
            session.log('trajeto', name)
        try:
            report(f'Indo para {name} ({target[0]:.0f}, {target[1]:.0f}).')
            if node is not None and name != 'Od':
                confirmed = collect_resource(
                    nav, gauge, hud, press, click, node, read_nodes, cancelled=cancelled,
                    observe=damage.observe, min_takeoff=min_takeoff, tilt=tilt, sleep=sleep,
                    read_movement=read_movement, report=report,
                    read_location=read_location, check_priority=check_priority, wait_action=wait_action,
                    flight_policy=policy, force_flight=policy is not None and session.needs_flight(node),
                    check_notice=check_notice,
                )
            else:
                verify = live_reader.still_present if live_reader is not None else None
                confirm_context = None
                if node is not None:
                    def verify(point):
                        if time.monotonic() - selected_at <= 2.5:
                            return True
                        return any(current.available and current.name == 'Od' and current.point == point
                                   for current in read_nodes())
                    if node.key is not None:
                        def confirm_context():
                            return live_reader.confirm_prompt(node.key, check=check_priority)
                confirmed = collect_odyle(
                    nav, gauge, hud, press, click, target=target, cancelled=cancelled,
                    tilt=tilt, require_visible=True, observe=damage.observe,
                    on_nearby=prioritize_nearby if live_reader is None and attempted_nearby_for != target else None,
                    verify_live=verify, min_takeoff=min_takeoff,
                    read_movement=read_movement, report=report,
                    read_location=read_location, check_priority=check_priority, wait_action=wait_action,
                    confirm_context=confirm_context, flight_policy=policy, check_notice=check_notice,
                )
        except RouteHold as exc:
            health = native_health()
            if health is not None and health[0] == 0:
                session.defeated = True
            hold(str(exc), stop_movement=not exc.requires_operator and (health is None or health[0] > 0))
            held = True
            continue
        except StaminaRecoveryNeeded as exc:
            if not exc.safely_landed:
                raise
            recovering = True
            if not wait_for_stamina_only and name != 'Od':
                aerial_spots.add(visit)
            report(f'No chao. Aguardando estamina chegar a {min_takeoff:.0%}.')
            wait_for_route_retry(.65)
            continue
        except ResourceReadInterrupted as exc:
            report(f'{exc} Tentando ler os recursos novamente.')
            wait_for_route_retry(2)
            continue
        except (RouteMarkerUnconfirmed, ResourceArrivalUnconfirmed) as exc:
            retry_after[visit] = time.monotonic() + (policy.retry if policy else 25)
            finish(node, 'falha')
            report(f'{exc} Buscando outro ponto de coleta.')
            wait_for_route_retry(.2)
            continue
        except (GatherUnderAttack, UnidentifiedGatherDamage) as exc:
            respond_to_damage(exc, target)
            continue
        except OdylePromptUnconfirmed as exc:
            if not exc.safely_landed:
                raise
            retry_after[visit] = time.monotonic() + (policy.retry if policy else 25)
            finish(node, 'falha')
            report(f'{exc} Buscando outro ponto de coleta.')
            continue
        except OdyleUnavailable as exc:
            if not exc.safely_landed:
                raise
            if not intercepted:
                if session is None:
                    visits.defer(visit)
                else:
                    retry_after[visit] = time.monotonic() + policy.retry
                    finish(node, 'vazio')
            report('Od visivel saiu do alcance. Retomando o trajeto.' if intercepted
                   else f'{exc} Indo para o próximo ponto.')
            continue
        if cancelled():
            break
        if not intercepted:
            if confirmed or selected is None:
                if session is None or (session.route is None and policy.cooldown == 300):
                    visits.defer(visit)
                finish(node, 'coletado')
            else:
                retry_after[visit] = time.monotonic() + (policy.retry if policy else 25)
                finish(node, 'incerto')
        damage = monitor_damage()
        if session is not None and confirmed:
            report(f'Coleta de {name} confirmada em {time.monotonic() - selected_at:.1f}s. Buscando o próximo ponto.')
            continue
        report(f'Coleta de {name} confirmada. Buscando o próximo ponto.' if confirmed
               else f'Interação com {name} encerrada sem confirmação de recompensa. Buscando outro ponto.')
    return 'Rota de coleta parada.' if selected is not None else 'Rota de Odyle parada.'
