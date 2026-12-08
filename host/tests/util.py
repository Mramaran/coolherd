MIDNIGHT = 1651343400  # 2022-05-01 00:00 IST


def at(h, m=0, s=0):
    return MIDNIGHT + h * 3600 + m * 60 + s


def feed(ctl, t0, samples):
    outs = []
    for k, smp in enumerate(samples):
        t_c, rh_c = smp[0], smp[1]
        valid = smp[2] if len(smp) > 2 else True
        outs.append(ctl.step(k, t0 + 10 * k, t_c, rh_c, valid))
    return outs


def hold(ctl, t0, t_c, rh_c, count):
    return feed(ctl, t0, [(t_c, rh_c)] * count)
