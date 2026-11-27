"""Read the festival-related windows without sending input."""
from .native_player import ObjectRegistry, observe_player
from .native_target import dialog_roots
from .reflection_fields import ReflectionSchema
from .target_code import widget_visibility
from statistics import median
import time


DIALOGS = {
    'FieldEvent': 'FWindow_FieldEvent_C',
    'EventRank': 'Popup_FieldEvent_Rank_C',
    'MonsterCube_Reward': 'FWindow_MonsterCube_WorldEvent_Reward_C',
    'MsgBox': 'Popup_Message_Patch_C',
}


def festival_stage(visible):
    """Classify windows from the same frame, without interpreting generic confirmations."""
    visible = set(visible)
    if 'MsgBox' in visible:
        return 'unverified_confirmation'
    screens = visible & {'FieldEvent', 'EventRank', 'MonsterCube_Reward'}
    if len(screens) != 1:
        return 'ambiguous' if screens else 'closed'
    return {'FieldEvent': 'schedule', 'EventRank': 'event_result',
            'MonsterCube_Reward': 'reward_cards'}[screens.pop()]


def next_festival_task(state, *, entry_sent):
    """One armed cycle, never entering again after a teleport confirmation."""
    if entry_sent and not state.get('combat_running'):
        if state.get('stage') == 'event_result' and state.get('merchants_result') is True:
            return 'shugo_finish'
        if state.get('stage') == 'closed' and state.get('arena_panel') == 'active':
            return 'shugo_start_combat'
    elif not entry_sent and state.get('stage') == 'schedule' and (state.get('merchants_card') or {}).get('entry_available') is True:
        return 'shugo_enter'
    return None


def read_reward_cards(frame):
    """Locate five equally spaced card tops and read their cyan selection badges."""
    if frame.width < 1000 or frame.height < 650:
        return None
    grey = frame.convert('L')
    pixels = grey.load()
    for y in range(round(grey.height * 0.14), round(grey.height * 0.48)):
        runs = []
        for x in range(round(grey.width * 0.035), round(grey.width * 0.99)):
            value = pixels[x, y]
            if value <= 85 or value - pixels[x, y - 6] <= 35:
                continue
            if not runs or x - runs[-1][1] > 12:
                runs.append([x, x])
            else:
                runs[-1][1] = x
        spans = [(left, right) for left, right in runs if 140 <= right - left <= 310]
        if len(spans) != 5:
            continue
        widths = [right - left for left, right in spans]
        centers = [(left + right) // 2 for left, right in spans]
        pitch = [b - a for a, b in zip(centers, centers[1:])]
        if max(widths) - min(widths) > 12 or max(pitch) - min(pitch) > 12:
            continue
        width = median(widths)
        if not width < median(pitch) < width * 1.55:
            continue
        # The completed screen keeps the same card layout and adds a red status line above it.
        status = frame.crop((round(centers[2] - width * .62), max(0, round(y - width * .40)),
                             round(centers[2] + width * .62), round(y - width * .16))).convert('RGB')
        colors = getattr(status, 'get_flattened_data', status.getdata)()
        red = sum(r >= 180 and r - g >= 90 and r - b >= 90 for r, g, b in colors)
        if red >= status.width * status.height * .015:
            return None
        cards = []
        for center in centers:
            box = (round(center + width * .30), round(y + width * .09),
                   round(center + width * .44), round(y + width * .38))
            badge = frame.crop(box).convert('RGB')
            colors = getattr(badge, 'get_flattened_data', badge.getdata)()
            cyan = sum(b > 135 and b - r > 40 and g - r > 40 for r, g, b in colors)
            fraction = cyan / (badge.width * badge.height)
            if .006 < fraction < .017:
                return None
            cards.append({'center': (center, round(y + width)), 'selected': fraction >= .017})
        return cards if sum(card['selected'] for card in cards) <= 3 else None
    return None


def select_reward_cards(observe, click, *, sleep=time.sleep):
    """Complete three picks, verifying each click before continuing."""
    state = observe()
    for _ in range(3):
        cards = state.get('cards')
        if state.get('stage') != 'reward_cards' or not cards or len(cards) != 5:
            raise RuntimeError('A tela das cinco cartas não está confirmada.')
        selected = {i for i, card in enumerate(cards) if card['selected']}
        if len(selected) == 3:
            return tuple(i + 1 for i in sorted(selected))
        if len(selected) > 3:
            raise RuntimeError('A seleção das cartas está inconsistente.')
        index = next(i for i in (0, 2, 4, 1, 3) if i not in selected)
        if not click(*cards[index]['center']):
            raise RuntimeError('O clique na carta não foi enviado ao jogo.')
        expected = selected | {index}
        for _ in range(4):
            sleep(0.12)
            state = observe()
            if state.get('stage') != 'reward_cards':
                raise RuntimeError('A tela das cartas mudou durante a seleção.')
            updated = state.get('cards')
            if not updated or len(updated) != 5:
                continue
            found = {i for i, card in enumerate(updated) if card['selected']}
            if found == expected:
                if len(found) == 3:
                    return tuple(i + 1 for i in sorted(found))
                break
            if found != selected:
                raise RuntimeError('A carta marcada não corresponde ao clique.')
        else:
            raise RuntimeError('O jogo não confirmou a carta marcada.')
    raise RuntimeError('As três cartas não foram confirmadas.')


def confirm_reward_selection(observe, press, *, sleep=time.sleep):
    """Submit three verified picks, then confirm only the reward dialog."""
    state = observe()
    cards = state.get('cards')
    if (state.get('stage') != 'reward_cards' or not cards
            or len(cards) != 5 or sum(card['selected'] for card in cards) != 3):
        raise RuntimeError('O resgate exige três cartas marcadas e verificadas.')
    press()
    for _ in range(6):
        sleep(0.15)
        state = observe()
        if state.get('stage') == 'reward_cards':
            continue
        if state.get('confirmation') != 'confirm_rewards' or 'MonsterCube_Reward' not in state.get('visible', ()):
            raise RuntimeError('O jogo abriu uma confirmação diferente do resgate do Shugo.')
        press()
        break
    else:
        raise RuntimeError('A confirmação do resgate não apareceu.')

    for _ in range(6):
        sleep(0.15)
        state = observe()
        if state.get('stage') == 'reward_cards':
            return True
        if state.get('confirmation') != 'confirm_rewards':
            break
    raise RuntimeError('O jogo não voltou à tela de recompensas após confirmar.')


def confirm_shugo_exit(observe, press, *, sleep=time.sleep):
    state = observe()
    if state.get('stage') != 'unverified_confirmation' or state.get('confirmation') != 'confirm_exit':
        raise RuntimeError('A confirmação de saída do Shugo não está visível.')
    press()
    for _ in range(8):
        sleep(0.2)
        state = observe()
        if state.get('stage') in ('closed', 'player_absent'):
            return True
        if state.get('confirmation') != 'confirm_exit':
            break
    raise RuntimeError('O jogo não confirmou o fechamento da janela de saída.')


def await_shugo_exit(observe, press, *, sleep=time.sleep, clock=time.monotonic, timeout=30.0):
    """Follow the reward reveal until the game's exit popup appears."""
    deadline = clock() + timeout
    while clock() < deadline:
        state = observe()
        if state.get('stage') == 'unverified_confirmation':
            if state.get('confirmation') == 'confirm_exit':
                return confirm_shugo_exit(observe, press, sleep=sleep)
            if state.get('confirmation') is not None:
                raise RuntimeError('A janela após o resgate não é a confirmação de saída.')
        elif state.get('stage') not in ('reward_cards', 'closed'):
            raise RuntimeError('A tela mudou antes da confirmação de saída do Shugo.')
        sleep(.25)
    raise RuntimeError('A confirmação de saída do Shugo não apareceu após o resgate.')


def foreground_card_click(hwnd, x, y):
    from ctypes import byref, windll
    from ctypes.wintypes import HWND, POINT, RECT, UINT

    user32 = windll.user32
    user32.GetForegroundWindow.restype = HWND
    user32.WindowFromPoint.argtypes = [POINT]
    user32.WindowFromPoint.restype = HWND
    user32.GetAncestor.argtypes = [HWND, UINT]
    user32.GetAncestor.restype = HWND
    bounds, point = RECT(), POINT(x, y)
    if (not hwnd or user32.GetForegroundWindow() != hwnd
            or not user32.GetClientRect(hwnd, byref(bounds))
            or not (0 <= x < bounds.right and 0 <= y < bounds.bottom)
            or not user32.ClientToScreen(hwnd, byref(point))):
        return False
    hit = user32.WindowFromPoint(point)
    if not hit or user32.GetAncestor(hit, 2) != hwnd:
        return False
    if not user32.SetCursorPos(point.x, point.y) or user32.GetForegroundWindow() != hwnd:
        return False
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    return True


def observe_shugo(process, roots, visibility, definitions):
    player = observe_player(process, roots)
    if not player['player_present']:
        return {'stage': 'player_absent', 'visible': ()}
    registry = ObjectRegistry(process, roots)
    registry.allow_widgets(player['roles']['player']['class_address'])
    schema = ReflectionSchema(registry, max_bytes=4194304)
    game = registry.object(player['roles']['game_instance']['address'])
    visible = []
    for name, expected_class in DIALOGS.items():
        dialogs = dialog_roots(registry, schema, game, name)
        if dialogs:
            root = dialogs[0]
            state = widget_visibility(schema, root, visibility, definitions)
            if state['locally_visible']:
                if root['class_name'] != expected_class:
                    return {'stage': 'unknown_dialog', 'visible': ()}
                visible.append(name)
    schema.verify()
    registry.verify()
    return {'stage': festival_stage(visible), 'visible': tuple(visible)}
