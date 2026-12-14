"""Experimental two-octave music EQ using standard peaking-filter controls."""
import math
import UserEQ

FREQUENCIES = [37, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]


def quality(hz):
    w = 2 * math.pi * hz / 48000
    return 1 / (2 * math.sinh(math.log(2) * w / math.sin(w)))


def controls(value):
    settings = UserEQ.validate(value)
    result = UserEQ.controls(settings)
    # The music limiter handles transient peaks instead of subtracting the EQ
    # response maximum continuously. Manual preamp attenuation stays effective.
    preamp = 10 ** ((settings['preamp_db'] if settings['enabled'] else 0) / 20)
    for ear in ('L', 'R'):
        result['eqPre' + ear + ':Gain 1'] = preamp
        for i, hz in enumerate(FREQUENCIES):
            result[f'eq{ear}{i}:Freq'] = hz
            result[f'eq{ear}{i}:Q'] = quality(hz)
    return result
