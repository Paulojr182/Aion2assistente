"""Collection interaction shared by ground and aerial gathering."""
import time


class InteractionUnconfirmed(RuntimeError):
    pass


def gather_interaction(*, resource, frame, press, read_receipts, baseline, action_visible, target_prompt,
                       check_state=lambda image, started: image, check_notice=lambda image: None,
                       check_priority=lambda: None, pause=time.sleep, clock=time.monotonic,
                       end_exceptions=(), repeat=True, panel_active=lambda image: False):
    """Send input on fresh evidence and count only rewards attributed to the resource."""
    deadline = clock() + 45
    confirmed = False
    retried_without_progress = False
    sent = 0
    while sent < 12 and clock() < deadline:
        check_priority()
        press(0x09, duration=.16)
        sent += 1
        started = clock()
        progress_deadline = min(deadline, started + 10)
        absent = 0
        hidden = False
        receipt_this_press = False
        next_panel_check = started + .50
        panel = False
        while clock() < progress_deadline:
            image = frame()
            receipts = read_receipts(image)
            if receipts - baseline:
                confirmed = receipt_this_press = True
                retried_without_progress = False
            baseline = receipts
            check_notice(image)
            if confirmed and not repeat:
                return True
            try:
                image = check_state(image, started)
            except end_exceptions:
                if confirmed:
                    return True
                raise
            elapsed = clock() - started
            visible = action_visible(image) is True
            now = clock()
            if now >= next_panel_check and (not visible or elapsed >= 1.5 or panel):
                panel = panel_active(image) is True
                next_panel_check = now + .50
            if panel:
                absent = 0
                progress_deadline = min(deadline, now + 10)
            elif visible:
                absent = 0
                can_repeat = repeat and elapsed >= 1.5 and (receipt_this_press or hidden)
                retry = repeat and elapsed >= 3 and not retried_without_progress
                if (can_repeat or retry) and target_prompt(image) is True:
                    retried_without_progress = not can_repeat
                    break
            else:
                absent += 1
                hidden = hidden or absent >= 3
                if hidden and confirmed and elapsed >= 1.5:
                    return True
                if hidden and not confirmed and elapsed >= 7:
                    return False
            pause(.25)
        else:
            if confirmed:
                return True
            raise InteractionUnconfirmed(f'F enviado {sent} vez(es). O jogo não confirmou recompensa de {resource}.')
    if confirmed:
        return True
    raise InteractionUnconfirmed(f'Coleta de {resource} sem recompensa confirmada após {sent} interação(ões).')
