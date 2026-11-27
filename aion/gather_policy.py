"""Regras de comportamento da coleta (pausas, limites, travamento e resumo).

Tudo é configurável em data/profile.json -> options.gather_policy. Os padrões
seguem um ritmo de jogador: pausas aleatórias entre pontos, descanso periódico,
limite de falhas seguidas e detecção de travamento.
"""
import random
import time

DEFAULTS = {
    'interval_min_s': 1.5,     # pausa aleatória entre um ponto e o próximo (mín.)
    'interval_max_s': 3.0,     # (máx.)
    'node_rest_s': 300,        # não volta a um ponto coletado antes disso
    'drop_after': 3,           # aproximações sem coleta antes de largar o ponto
    'skip_retry_s': 15,        # espera para tentar de novo um ponto largado
    'fail_limit': 10,          # falhas seguidas antes de uma pausa longa
    'fail_wait_s': 300,        # duração dessa pausa
    'click_again_s': 10,       # sem barra de coleta após F: espera isso antes de desistir
    'travel_max_s': 60,        # tempo máximo de viagem até um ponto
    'stall_after_s': 900,      # sem nenhuma coleta por esse tempo: reinicia o ciclo
    'break_enabled': True,
    'break_every_s': 3600,     # pausa programada a cada...
    'break_every_vary_s': 60,  # ... ± variação
    'break_for_s': 600,        # duração da pausa
    'break_for_vary_s': 60,    # ± variação
    'fight_back': True,        # revida quando atacado durante a coleta
}


def _number(value, default, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def load_policy(options):
    raw = options.get('gather_policy') if isinstance(options, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    p = dict(DEFAULTS)
    limits = {
        'interval_min_s': (0, 60), 'interval_max_s': (0, 60), 'node_rest_s': (0, 7200),
        'drop_after': (1, 20), 'skip_retry_s': (1, 600), 'fail_limit': (1, 100),
        'fail_wait_s': (0, 7200), 'click_again_s': (2, 60), 'travel_max_s': (10, 600),
        'stall_after_s': (60, 7200), 'break_every_s': (300, 86400), 'break_every_vary_s': (0, 3600),
        'break_for_s': (0, 7200), 'break_for_vary_s': (0, 3600),
    }
    for key, (low, high) in limits.items():
        p[key] = _number(raw.get(key, p[key]), p[key], low, high)
    for key in ('break_enabled', 'fight_back'):
        if key in raw:
            p[key] = bool(raw[key])
    if p['interval_max_s'] < p['interval_min_s']:
        p['interval_max_s'] = p['interval_min_s']
    p['drop_after'] = int(p['drop_after'])
    p['fail_limit'] = int(p['fail_limit'])
    return p


class GatherPolicy:
    """Estado de execução das regras; o relógio é injetável para testes."""

    def __init__(self, settings=None, *, clock=time.monotonic, rng=None):
        self.s = dict(DEFAULTS if settings is None else settings)
        self.clock = clock
        self.rng = rng or random.Random()
        self.started = clock()
        self.last_success = self.started
        self.consecutive_failures = 0
        self.breaks_taken = 0
        self.next_break = self._schedule_break(self.started)

    def _vary(self, base, vary):
        return max(0.0, base + self.rng.uniform(-vary, vary))

    def _schedule_break(self, now):
        if not self.s['break_enabled'] or self.s['break_for_s'] <= 0:
            return None
        return now + self._vary(self.s['break_every_s'], self.s['break_every_vary_s'])

    # --- ritmo ---
    def interval(self):
        return self.rng.uniform(self.s['interval_min_s'], self.s['interval_max_s'])

    def break_due(self):
        return self.next_break is not None and self.clock() >= self.next_break

    def break_duration(self):
        return self._vary(self.s['break_for_s'], self.s['break_for_vary_s'])

    def break_finished(self):
        self.breaks_taken += 1
        self.next_break = self._schedule_break(self.clock())
        self.last_success = self.clock()   # a pausa não conta como travamento

    # --- resultados ---
    def success(self):
        self.consecutive_failures = 0
        self.last_success = self.clock()

    def failure(self):
        """Registra uma falha. Devolve True quando atingiu o limite (pausa longa)."""
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.s['fail_limit']:
            self.consecutive_failures = 0
            return True
        return False

    def stalled(self):
        return self.clock() - self.last_success >= self.s['stall_after_s']

    def summary(self, stats):
        minutes = (self.clock() - self.started) / 60
        return (f'Resumo: {minutes:.0f} min, {stats.get("spots", 0)} ponto(s) coletado(s), '
                f'{stats.get("presses", 0)} F, {stats.get("fights", 0)} luta(s), {self.breaks_taken} pausa(s).')
