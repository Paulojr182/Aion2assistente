"""Bounded visual validation of takeoff, ascent and landing."""
import math
import time

from PIL import Image

from .flight_gauge import WingRing
from .gather_interaction import InteractionUnconfirmed, gather_interaction
from .live_odyle_reader import ResourceReadInterrupted, coordinates
from .visual_map_navigation import RouteMarkerUnconfirmed


DEFAULT_TAKEOFF = .70
GROUND_MODES = (1, 2)
FALLING_MODE = 3
FLYING_MODE = 5


class RouteHold(RuntimeError):
    def __init__(self, reason, *, requires_operator=False):
        super().__init__(reason)
        self.requires_operator = requires_operator


class StaminaRecoveryNeeded(RuntimeError):
    def __init__(self, charge, *, already_grounded=False):
        super().__init__('Estamina ainda não confirmada.' if charge is None else f'Estamina estimada em {charge:.0%}.')
        self.safely_landed = already_grounded


class OdyleUnavailable(RuntimeError):
    safely_landed = False


class OdylePromptUnconfirmed(OdyleUnavailable):
    pass


class ResourceArrivalUnconfirmed(RuntimeError):
    pass


def load_wing_ring(directory):
    with Image.open(directory / 'visual_flight_hud.png') as ground, \
            Image.open(directory / 'visual_flight_air_hud.png') as air:
        return WingRing(ground, air)


def current_motion(read_movement, clock):
    sample = read_movement()
    if (isinstance(sample, (list, tuple)) and len(sample) == 2 and type(sample[0]) is int
            and type(sample[1]) in (int, float) and 0 <= clock() - sample[1] <= 1.25):
        return tuple(sample)
    return None, -float('inf')


def finish_collection_landing(capture, gauge, press, *, read_movement, read_height,
                              cancelled, sleep, clock, report, retract=True):
    started = clock()
    last_toggle = None
    retries = 0
    flying_sample = None
    reported = False
    for _ in range(120):
        if cancelled():
            return False
        frame, _ = capture()
        mode, stamp = current_motion(read_movement, clock)
        if mode != FALLING_MODE and stamp < (last_toggle if last_toggle is not None else started):
            mode = None
        if mode in GROUND_MODES:
            return True
        if mode not in (FALLING_MODE, FLYING_MODE) and gauge.ratio(frame) is not None:
            return True
        if mode != FLYING_MODE:
            flying_sample = None
        can_retry = False
        if mode == FLYING_MODE and last_toggle is not None and stamp >= last_toggle + 1.2:
            can_retry = flying_sample is not None and stamp > flying_sample
            flying_sample = stamp
        initial = last_toggle is None and (mode == FLYING_MODE or (
            mode != FALLING_MODE and (gauge.airborne_ratio(frame) is not None or read_height(frame) is not None)
        ))
        if retract and (initial or (can_retry and retries == 0)) and not cancelled():
            retries += int(last_toggle is not None)
            press(0x19)
            last_toggle = clock()
            flying_sample = None
        if not reported and clock() - started >= 3:
            report('Aguardando o pouso antes de continuar a coleta.')
            reported = True
        sleep(.20)
    return False


def check_flight_controls(capture, gauge, press, *, sleep=time.sleep, cancelled=lambda: False,
                          collect=None, read_height=lambda frame: None, before_takeoff=None,
                          min_takeoff=DEFAULT_TAKEOFF, airborne_charge=None,
                          read_movement=lambda: None, clock=time.monotonic, report=lambda message: None,
                          check_priority=lambda: None):
    def observe(reader, attempts):
        for _ in range(attempts):
            if cancelled():
                break
            frame, _ = capture()
            value = reader(frame)
            if value is not None:
                return value
            sleep(.15)
        return None

    starting_charge = air = airborne_charge
    if air is None:
        before = []
        for attempt in range(2):
            check_priority()
            if cancelled():
                raise RuntimeError('Teste de voo cancelado.')
            frame, _ = capture()
            before.append(gauge.ratio(frame))
            if attempt == 0:
                sleep(.12)
        if any(value is None for value in before):
            raise RuntimeError('HUD terrestre nao reconhecido. Decolagem cancelada.')
        starting_charge = min(before)
        if starting_charge < min_takeoff:
            raise StaminaRecoveryNeeded(starting_charge, already_grounded=True)
        if before_takeoff is not None:
            before_takeoff()
        if cancelled():
            raise RuntimeError('Teste de voo cancelado.')
        check_priority()
        press(0x19)
        def observe_takeoff(frame):
            check_priority()
            charge = gauge.airborne_ratio(frame)
            if charge is None and collect is not None and current_motion(read_movement, clock)[0] == FLYING_MODE:
                return 0.0
            return charge

        try:
            air = observe(observe_takeoff, 20)
        except RouteHold as exc:
            if not exc.requires_operator:
                finish_collection_landing(capture, gauge, press, read_movement=read_movement, read_height=read_height,
                                          cancelled=cancelled, sleep=sleep, clock=clock, report=report)
            raise
        if air is None:
            if collect is not None:
                finish_collection_landing(capture, gauge, press, read_movement=read_movement, read_height=read_height,
                                          cancelled=cancelled, sleep=sleep, clock=clock, report=report)
            raise RuntimeError('A decolagem nao foi confirmada no HUD.')
    collection_error = None
    if collect is not None:
        try:
            collect()
        except RuntimeError as exc:
            collection_error = exc
        finally:
            if isinstance(collection_error, RouteHold) and collection_error.requires_operator:
                raise collection_error
            already_grounded = (
                isinstance(collection_error, StaminaRecoveryNeeded) and collection_error.safely_landed
            )
            landed = finish_collection_landing(
                capture, gauge, press, read_movement=read_movement, read_height=read_height,
                cancelled=cancelled, sleep=sleep, clock=clock, report=report, retract=not already_grounded,
            )
    else:
        try:
            if air >= min_takeoff and not cancelled():
                press(0x15, modifiers=1, duration=.65)
        finally:
            near_ground = 0
            for _ in range(12):
                if cancelled():
                    break
                frame, _ = capture()
                if gauge.ratio(frame) is not None:
                    break
                height = read_height(frame)
                if height is not None and 0 <= height <= 2.5:
                    near_ground += 1
                    if near_ground >= 2 and not cancelled():
                        press(0x19)
                        break
                    sleep(.2)
                    continue
                near_ground = 0
                if height is not None or gauge.airborne_ratio(frame) is not None:
                    press(0x09, modifiers=1, duration=.75 if height is None or height > 8 else .30)
                sleep(.2)
        landed = observe(gauge.ratio, 20) is not None
    if cancelled():
        raise RuntimeError('Teste de voo interrompido. Confira o pouso no jogo.')
    if not landed:
        raise RuntimeError('O pouso não foi confirmado pelo HUD nem pelo movimento do jogo. Rota pausada.') from collection_error
    if collection_error is not None:
        outcome = 'Pouso confirmado.' if landed else 'Pouso nao confirmado pelo HUD.'
        if isinstance(collection_error, (OdyleUnavailable, StaminaRecoveryNeeded)):
            collection_error.safely_landed = landed
        collection_error.args = (f'{collection_error} {outcome}',)
        raise collection_error
    return starting_charge, air


def approach_resource(nav, gauge, hud, press, click, *, target, frame, cancelled, sleep, clock,
                      nearby_check=lambda image: False, on_nearby=lambda: None,
                      require_ground=True, poll_interval=.30, min_takeoff=DEFAULT_TAKEOFF,
                      read_movement=lambda: None, report=lambda message: None, read_location=lambda: None,
                      check_priority=lambda: None, wait_action=None, flight_policy=None):
    pause = sleep if wait_action is None else wait_action
    def at_target(current, point):
        return (point is not None and abs(point[0] - current.width / 2) <= 10
                and abs(point[1] - current.height / 2) <= 10
                and nav.route_glow(current, point) >= 55)

    last_ground = None
    last_ground_at = None
    confirmed_flight = False
    confirmed_flight_at = None

    def remember_ground(image):
        nonlocal last_ground, last_ground_at
        charge = gauge.ratio(image)
        if type(charge) in (int, float):
            last_ground, last_ground_at = charge, clock()
        return charge

    def route_dialog(image):
        return hud.route_flight_dialog(image) is True

    def gameplay_visible(image):
        return gauge.ratio(image) is not None or gauge.airborne_ratio(image) is not None

    def respond_to_dialog(image, *, map_was_open=False):
        nonlocal confirmed_flight, confirmed_flight_at
        if not route_dialog(image):
            return False
        if confirmed_flight:
            raise RuntimeError('O aviso de voo voltou após a confirmação. Confira a rota no jogo.')
        if cancelled():
            raise RuntimeError('Coleta interrompida.')
        charge = last_ground if last_ground_at is not None and clock() - last_ground_at <= 8 else None
        allowed = flight_policy is None or flight_policy.flight != 'ground'
        sufficient = allowed and charge is not None and charge >= min_takeoff
        if sufficient:
            check_priority()
            press(0x09, duration=.16)
            confirmed_flight_at = clock()
        else:
            press(0x29)
        for _ in range(10):
            pause(.16)
            current = frame()
            if not route_dialog(current):
                break
        else:
            raise RuntimeError('O aviso de voo não fechou. Confira o jogo.')
        if map_was_open and nav.project_visible(target, current) is not None:
            press(0x29)
        if not sufficient:
            for _ in range(10):
                sleep(.20)
                if remember_ground(frame()) is not None:
                    if not allowed:
                        raise ResourceArrivalUnconfirmed('O destino exige voo e a rota está em modo terrestre.')
                    raise StaminaRecoveryNeeded(charge, already_grounded=True)
            raise RuntimeError('HUD terrestre não confirmado após cancelar o voo.')
        confirmed_flight = True
        return True

    current = frame()
    nearby = nearby_check(current)
    if nearby:
        on_nearby()
        if hud.moving(current):
            press(0x1A, duration=.10)
            pause(.20)
    else:
        point = nav.project_visible(target, current)
        if point is None:
            if nav.destination_outside_view(target, current) is True:
                raise RuntimeError('Mapa reconhecido. Afaste o zoom para trazer o destino para a área visível.')
            blocker = hud.map_blocker(current)
            if isinstance(blocker, str):
                raise RuntimeError(blocker)
            map_open = hud.map_panel_visible(current) is True
            if not map_open:
                if remember_ground(current) is None and require_ground:
                    raise RuntimeError('Feche os menus e deixe o personagem no chão antes de iniciar a coleta.')
                check_priority()
                press(0x10)
            for attempt in range(2):
                for delay in (.40, .25, .40, .55, .50):
                    pause(delay)
                    current = frame()
                    point = nav.project_visible(target, current)
                    if point is not None:
                        break
                    if nav.destination_outside_view(target, current) is True:
                        raise RuntimeError('Mapa reconhecido. Afaste o zoom para trazer o destino para a área visível.')
                    map_open = map_open or hud.map_panel_visible(current) is True
                if point is not None or map_open or attempt or gauge.ratio(current) is None:
                    break
                blocker = hud.map_blocker(current)
                if isinstance(blocker, str):
                    raise RuntimeError(blocker)
                # Retry the toggle only if both recent frames still show gameplay.
                pause(.22)
                current = frame()
                point = nav.project_visible(target, current)
                if point is not None:
                    break
                map_open = hud.map_panel_visible(current) is True
                if map_open or gauge.ratio(current) is None:
                    break
                check_priority()
                press(0x10)
            if point is None:
                blocker = hud.map_blocker(current)
                if isinstance(blocker, str):
                    raise RuntimeError(blocker)
                if map_open:
                    raise RuntimeError('O mapa abriu, mas o terreno não bateu com a referência. Confira a região e o zoom do mapa.')
                raise RuntimeError('A abertura do mapa não foi confirmada. Confira se M abre o mapa no jogo ou deixe o mapa aberto antes de iniciar.')
        arrived = at_target(current, point)
        handled_dialog = False
        reuse_marker = flight_policy is not None and nav.route_marker(current, point) is True
        if not arrived and not reuse_marker:
            try:
                nav.mark_visible_odyle(click, target=target, cancelled=cancelled, route_dialog=route_dialog,
                                       check_priority=check_priority)
            except RouteMarkerUnconfirmed as exc:
                current = frame()
                handled_dialog = respond_to_dialog(current, map_was_open=True)
                if not handled_dialog:
                    if nav.project_visible(target, current) is not None and not cancelled():
                        press(0x29)
                    for _ in range(12):
                        if remember_ground(frame()) is not None:
                            raise
                        sleep(.18)
                    raise RuntimeError(f'{exc} O retorno ao chão não foi confirmado.') from exc
        if not handled_dialog and not respond_to_dialog(frame(), map_was_open=True):
            press(0x29)

        travel_started = last_progress = clock()
        deadline = travel_started + (flight_policy.travel_timeout if flight_policy else 60)
        remark_at = travel_started + (flight_policy.remark_interval if flight_policy else 0)
        next_map_check = travel_started + 3
        prior_location = None
        failed_checks = 0
        while not arrived and clock() < deadline:
            pause(poll_interval)
            current = frame()
            if respond_to_dialog(current):
                next_map_check = clock() + 3
                continue
            remember_ground(current)
            if nearby_check(current):
                on_nearby()
                press(0x1A, duration=.10)
                nearby = True
                break
            sample = read_location()
            if sample is not None:
                position, stamp = sample
                if (coordinates(position) and stamp >= travel_started and 0 <= clock() - stamp <= 1.25
                        and (prior_location is None or stamp > prior_location[1])):
                    xy = tuple(position[:2])
                    if prior_location is not None:
                        previous, previous_stamp = prior_location
                        displacement = math.dist(previous, xy)
                        if displacement >= 100:
                            last_progress = clock()
                        if (stamp - previous_stamp >= .20 and displacement <= 125
                                and math.dist(xy, target[:2]) <= 350 and math.dist(previous, target[:2]) <= 350):
                            arrived = True
                            break
                    prior_location = xy, stamp
            if prior_location is not None and clock() - prior_location[1] <= 1.25 and clock() - last_progress < 3.5:
                continue
            if clock() < next_map_check or hud.moving(current):
                continue
            before_map = current
            press(0x10)
            dialog_handled = False
            for delay in (.40, .30, .40):
                pause(delay)
                current = frame()
                if respond_to_dialog(current, map_was_open=True):
                    dialog_handled = True
                    break
                point = nav.project_visible(target, current)
                if point is not None:
                    break
            if dialog_handled:
                next_map_check = clock() + 3
                continue
            if point is None:
                failed_checks += 1
                report('A chegada não apareceu no mapa. Repetindo a verificação.')
                map_open = hud.map_panel_visible(current) is True
                if map_open or not gameplay_visible(current):
                    if not map_open and not gameplay_visible(before_map):
                        raise RuntimeError('Não foi possível confirmar se o mapa está aberto. Rota pausada.')
                    press(0x29)
                    for _ in range(8):
                        sleep(.20)
                        current = frame()
                        if (hud.map_panel_visible(current) is False if map_open else gameplay_visible(current)):
                            break
                    else:
                        raise RuntimeError('Não foi possível confirmar o fechamento do mapa. Rota pausada.')
                if failed_checks >= 2:
                    break
            else:
                failed_checks = 0
                arrived = at_target(current, point)
                if (not arrived and flight_policy and flight_policy.remark_interval
                        and clock() >= remark_at and clock() - last_progress >= flight_policy.remark_interval
                        and nav.route_glow(current, point) < 55):
                    remark_at = clock() + flight_policy.remark_interval
                    try:
                        nav.mark_visible_odyle(click, target=target, cancelled=cancelled, route_dialog=route_dialog,
                                               check_priority=check_priority)
                    except RouteMarkerUnconfirmed:
                        current = frame()
                        if respond_to_dialog(current, map_was_open=True):
                            continue
                    else:
                        if respond_to_dialog(frame(), map_was_open=True):
                            continue
                press(0x29)
            next_map_check = clock() + 3
        if not arrived and not nearby:
            mode, _ = current_motion(read_movement, clock)
            if (confirmed_flight or mode in (FALLING_MODE, FLYING_MODE)) and not finish_collection_landing(
                    nav.capture, gauge, press, read_movement=read_movement,
                    read_height=lambda image: hud.flight_height(image, offset=gauge.air_offset),
                    cancelled=cancelled, sleep=sleep, clock=clock, report=report):
                raise RuntimeError('Pouso não confirmado após interromper a aproximação.')
            raise ResourceArrivalUnconfirmed('O mapa não confirmou a chegada ao destino.')
    pause(.24)
    current = frame()
    if respond_to_dialog(current):
        current = frame()
    if confirmed_flight:
        for _ in range(12):
            mode, stamp = current_motion(read_movement, clock)
            if stamp < confirmed_flight_at:
                mode = None
            air = gauge.airborne_ratio(current)
            if mode == FLYING_MODE:
                return air if air is not None else 0.0
            if mode in GROUND_MODES:
                return None
            if mode != FALLING_MODE and air is not None:
                return air
            if mode != FALLING_MODE and gauge.ratio(current) is not None:
                return None
            pause(.16)
            current = frame()
        raise RuntimeError('Estado de voo não confirmado após o trajeto.')


def collect_odyle(nav, gauge, hud, press, click, *, cancelled, target=None, tilt=None, click_icon=None,
                  observe=None, require_visible=False, on_nearby=None, verify_live=None, min_takeoff=DEFAULT_TAKEOFF,
                  sleep=time.sleep, clock=time.monotonic, resource_name='Od', approach=True, airborne_charge=None,
                  read_movement=lambda: None, report=lambda message: None, read_location=lambda: None,
                  check_priority=lambda: None, wait_action=None, confirm_context=None, flight_policy=None,
                  check_notice=lambda image: None):
    pause = sleep if wait_action is None else wait_action
    read_position = hud.od_position
    read_prompt = hud.gather_prompt
    read_receipts = hud.odyle_receipts
    if resource_name != 'Od':
        def read_position(image):
            return hud.resource_position(image, resource_name)

        def read_prompt(image):
            return read_position(image) is not None and hud.gather_action(image)

        def read_receipts(image):
            return hud.resource_receipts(image, resource_name)

    def frame():
        if cancelled():
            raise RuntimeError('Coleta visual interrompida.')
        check_priority()
        image = nav.capture()[0]
        if observe is not None:
            observe(image)
        return image

    target = nav.odyle_destination() if target is None else target

    def visible_od(image):
        first = read_position(image)
        if first is None or abs(first[0] - image.width / 2) > image.width * .11:
            return False
        pause(.12)
        second = read_position(frame())
        return second is not None and max(abs(first[axis] - second[axis]) for axis in (0, 1)) <= 24

    def nearby_check(image):
        charge = gauge.ratio(image) if on_nearby is not None else None
        return charge is not None and charge >= min_takeoff and visible_od(image)

    if approach:
        airborne_charge = approach_resource(
            nav, gauge, hud, press, click, target=target, frame=frame,
            cancelled=cancelled, sleep=sleep, clock=clock, nearby_check=nearby_check,
            on_nearby=on_nearby, require_ground=verify_live is not None,
            poll_interval=.18 if observe is not None else 2.0, min_takeoff=min_takeoff,
            read_movement=read_movement, report=report,
            read_location=read_location, check_priority=check_priority, wait_action=wait_action,
            flight_policy=flight_policy,
        )

    def validate_target():
        if (flight_policy and flight_policy.minimap_confirm and resource_name == 'Od'
                and read_prompt(frame()) is not True):
            for _ in range(3):
                if hud.minimap_has_od(frame()):
                    break
                pause(.12)
            else:
                error = OdyleUnavailable('O perfil do minimapa não confirmou Od no destino.')
                error.safely_landed = airborne_charge is None and gauge.ratio(frame()) is not None
                raise error
        if verify_live is not None:
            if read_prompt(frame()) is True:
                return clock()
            read_error = None
            try:
                if verify_live(target):
                    return None
            except ResourceReadInterrupted as exc:
                read_error = exc
            for _ in range(5):
                if read_prompt(frame()) is True:
                    return clock()
                pause(.18)
            if confirm_context is not None and confirm_context():
                return clock()
            if read_error is not None:
                raise read_error
            unavailable = OdylePromptUnconfirmed(f'O leitor e o HUD não confirmaram {resource_name} neste ponto.')
            unavailable.safely_landed = gauge.ratio(frame()) is not None
            raise unavailable
        if require_visible and verify_live is None:
            for attempt in range(4):
                if visible_od(frame()):
                    return
                if tilt is not None and attempt < 3:
                    tilt(-70)
                    pause(.20)
            message = ('Nenhum Od visivel. Ponto pulado sem decolar.' if airborne_charge is None
                       else 'Nenhum Od visivel durante o voo.')
            unavailable = OdyleUnavailable(message)
            unavailable.safely_landed = gauge.ratio(frame()) is not None
            raise unavailable

    prompt_at_arrival = validate_target() if airborne_charge is None else None
    receipt_confirmed = False

    def confirm_still_flying(image, confirmed_at, prompt_at=None):
        for _ in range(100):
            mode, stamp = current_motion(read_movement, clock)
            if stamp < confirmed_at:
                mode = None
            if mode == FLYING_MODE or (mode not in (*GROUND_MODES, FALLING_MODE)
                                       and gauge.airborne_ratio(image) is not None):
                return image
            ground = gauge.ratio(image) if mode != FALLING_MODE else None
            if ground is not None or mode in GROUND_MODES:
                if (read_prompt(image) is True or (prompt_at is not None and clock() - prompt_at <= 1.5
                                                   and hud.gather_action(image) is True)):
                    return image
                if ground is None or ground < min_takeoff:
                    raise StaminaRecoveryNeeded(ground, already_grounded=True)
                raise OdyleUnavailable('Voo encerrou antes de confirmar a coleta.')
            pause(.24)
            image = frame()
        raise RuntimeError('HUD de voo ou pouso nao reconhecido.')

    def collect():
        nonlocal receipt_confirmed
        confirmed_at = clock()
        arrival_prompt = validate_target() if airborne_charge is not None else prompt_at_arrival
        receipts = read_receipts(frame())
        last_seen = -8
        camera_steps = 0
        selected_icon = False
        risen = 0.0
        action_seen_at = None
        sampled_action_at = -float("inf")
        waiting_for_target = 0
        target_seen_at = None
        context_checked_for_action = False
        context_checked_at_end = False
        prompt_streak = 0
        final_checks = 0
        climb_deadline = confirmed_at + flight_policy.climb_seconds if flight_policy and flight_policy.climb_seconds else None

        def stop_ascent():
            nonlocal action_seen_at, sampled_action_at, target_seen_at
            if cancelled():
                return True
            check_priority()
            now = clock()
            if now - sampled_action_at < .10:
                return False
            sampled_action_at = now
            current = frame()
            if hud.gather_action(current) is True:
                action_seen_at = clock()
                position = read_position(current)
                if position is not None and abs(position[0] - current.width / 2) <= current.width * .11:
                    target_seen_at = clock()
                return True
            return False

        for attempt in range(18):
            current = confirm_still_flying(frame(), confirmed_at, arrival_prompt)
            target_position = read_position(current)
            if target_position is not None:
                last_seen = attempt
                if abs(target_position[0] - current.width / 2) <= current.width * .11:
                    target_seen_at = clock()
            recent_od = target_seen_at is not None and clock() - target_seen_at <= 2
            scoped_prompt = read_prompt(current) is True
            action_visible = scoped_prompt or hud.gather_action(current) is True
            recent_action = action_seen_at is not None and clock() - action_seen_at <= .8
            recent_arrival_prompt = arrival_prompt is not None and clock() - arrival_prompt <= 1.5
            scoped_evidence = scoped_prompt or (recent_od and (action_visible or recent_action))
            prompt_streak = prompt_streak + 1 if scoped_evidence else 0
            prompt_confirmed = recent_arrival_prompt or prompt_streak >= (2 if flight_policy else 1)
            end_of_ascent = (final_checks > 0 or attempt >= 13 or (climb_deadline is not None and clock() >= climb_deadline)
                             or (risen >= 1.6 and attempt - last_seen > 2))
            if not prompt_confirmed and confirm_context is not None:
                if (action_visible or recent_action) and not context_checked_for_action:
                    context_checked_for_action = True
                    prompt_confirmed = confirm_context()
                if not prompt_confirmed and (final_checks >= 2 or waiting_for_target >= 6) and not context_checked_at_end:
                    context_checked_at_end = True
                    prompt_confirmed = confirm_context()
            if prompt_confirmed:
                if cancelled():
                    raise RuntimeError('Coleta visual interrompida.')
                check_priority()
                report(f'Aviso de {resource_name} confirmado. Interagindo com F.')
                try:
                    receipt_confirmed = gather_interaction(
                        resource=resource_name, frame=frame, press=press, read_receipts=read_receipts,
                        baseline=receipts, action_visible=hud.gather_action, target_prompt=read_prompt,
                        check_state=lambda image, started: confirm_still_flying(image, confirmed_at, started),
                        check_notice=check_notice, check_priority=check_priority, pause=pause, clock=clock,
                        end_exceptions=(OdyleUnavailable, StaminaRecoveryNeeded), panel_active=hud.collection_panel,
                    )
                except InteractionUnconfirmed as exc:
                    raise OdylePromptUnconfirmed(str(exc)) from exc
                return
            if recent_action or action_visible:
                action_seen_at = None
                waiting_for_target += 1
                if waiting_for_target > 8:
                    raise OdylePromptUnconfirmed(f'O aviso apareceu, mas o HUD não confirmou {resource_name}.')
                pause(.16)
                continue
            waiting_for_target = 0
            if end_of_ascent:
                final_checks += 1
                if final_checks >= 4:
                    break
                pause(.16)
                continue
            if target_position is None and tilt is not None and camera_steps < 3 and attempt in (0, 2, 4):
                tilt(-70)
                camera_steps += 1
                pause(.18)
                continue
            if target_position is not None:
                offset = target_position[0] - current.width / 2
                icon_x, icon_y = target_position[0], target_position[1] - 27
                if (click_icon is not None and not selected_icon and risen >= .65
                        and abs(offset) <= current.width * .11
                        and abs(icon_y - current.height / 2) <= current.height * .15):
                    clicked, bounds = nav.capture()
                    fresh = read_position(clicked)
                    if fresh and abs(fresh[0] - icon_x) <= 14 and abs(fresh[1] - target_position[1]) <= 14:
                        if cancelled():
                            raise RuntimeError('Coleta visual interrompida.')
                        selected_icon = True
                        try:
                            click_icon(bounds[0] + fresh[0], bounds[1] + fresh[1] - 27)
                        except RuntimeError:
                            if cancelled():
                                raise
                        pause(.40)
                        continue
            # The map route supplies horizontal positioning. A drifting screen
            # label during ascent is not enough evidence to strafe.
            pulse = .20 if target_position is not None else .28
            press(0x15, modifiers=1, duration=pulse,
                  stop_when=stop_ascent)
            risen += pulse
            pause(.08)
        raise OdylePromptUnconfirmed(f'O HUD não confirmou F Coletar de {resource_name} durante a subida.')

    def clear_for_takeoff():
        frame()

    check_flight_controls(nav.capture, gauge, press, sleep=sleep, cancelled=cancelled,
                          collect=collect, read_height=lambda image: hud.flight_height(image, offset=gauge.air_offset),
                          before_takeoff=clear_for_takeoff if observe is not None else None,
                          min_takeoff=min_takeoff, airborne_charge=airborne_charge, read_movement=read_movement,
                          clock=clock, report=report, check_priority=check_priority)
    return receipt_confirmed
