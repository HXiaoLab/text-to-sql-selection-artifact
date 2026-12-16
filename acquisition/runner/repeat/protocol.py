"""Predeclared repeat of the archived 14B service schedule."""
from design import tasks

MODEL = "14"
MODES = ("single", "dual")
SESSIONS = (1, 2)
ROUNDS = 8
WIDTH = 2
CLIENTS = 8
RATES = {"single": 4.684482972271701, "dual": 3.427217394028075}
REVISION = "aedcc2d42b622764e023cf882b6652e646b95671"
WEIGHTS_DIGEST = "29a63a3ee67336bee6f0c1ceee91639ed0d5b54cb347f851930d16329bc0a777"
ORIGINAL_BILLS = {
    "single": (1129, 651, 871, 609, 918),
    "dual": (2258, 1380, 1824, 1286, 1958),
}


def expected_tasks(session=None):
    return [
        {**cell, "session": number}
        for number in (SESSIONS if session is None else [session])
        for cell in tasks(MODEL, ROUNDS)
    ]


def cell_path(out, task):
    return out / f"session-{task['session']}" / MODEL / "cells" / task["name"]


def plan(manifest_digest):
    return dict(protocol="a100-14b-repeat-v1", fixture=False, model=MODEL,
                model_revision=REVISION, manifest=manifest_digest, questions=132,
                sessions=2, repetitions=ROUNDS, width=WIDTH, max_active_questions=CLIENTS,
                rates=RATES, appointments=expected_tasks(), prompt_seed=20261204,
                clock="scheduled_arrival_to_delivery", per_round_trace_seed_base=20261209)
