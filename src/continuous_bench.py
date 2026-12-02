"""Exp 1. Yao, Liu & Lin (1999), F1–F10, doi:10.1109/4235.771163.

All methods use the same uniformly sampled initial population in the unit cube.
Decode to the stated box only for objective calls. Every candidate evaluation,
including initialization and restart samples, consumes one FE. F7 uses a separate
paired noise stream indexed by FE; the endpoint is the best observed noisy value.
"""
from dataclasses import dataclass

import numpy as np


METHODS = ("PSO", "DE", "SABO", "COA", "SABO-COA")


@dataclass(frozen=True)
class Function:
    name: str
    lower: float
    upper: float
    formula: str


FUNCTIONS = {
    "F1": Function("Sphere", -100, 100, "sum(x_i^2)"),
    "F2": Function("Schwefel 2.22", -10, 10, "sum(|x_i|) + prod(|x_i|)"),
    "F3": Function("Schwefel 1.2", -100, 100, "sum_i (sum_{j<=i} x_j)^2"),
    "F4": Function("Schwefel 2.21", -100, 100, "max_i |x_i|"),
    "F5": Function("Rosenbrock", -30, 30, "sum_{i<D} [100(x_{i+1}-x_i^2)^2+(x_i-1)^2]"),
    "F6": Function("Step", -100, 100, "sum(floor(x_i+0.5)^2)"),
    "F7": Function("Noisy quartic", -1.28, 1.28, "sum_{i=1}^D i*x_i^4 + U[0,1)"),
    "F8": Function("Schwefel 2.26", -500, 500, "-sum(x_i*sin(sqrt(|x_i|)))"),
    "F9": Function("Rastrigin", -5.12, 5.12, "sum(x_i^2-10*cos(2*pi*x_i)+10)"),
    "F10": Function("Ackley", -32, 32,
                    "-20*exp(-0.2*sqrt(mean(x_i^2)))-exp(mean(cos(2*pi*x_i)))+20+e"),
}


def fitness(function_id, x, noise_rng):
    """Return one scalar for each row of physical coordinates."""
    if function_id == "F1":
        return np.sum(x*x, axis=1)
    if function_id == "F2":
        absolute = np.abs(x)
        return absolute.sum(axis=1) + absolute.prod(axis=1)
    if function_id == "F3":
        return np.sum(np.cumsum(x, axis=1)**2, axis=1)
    if function_id == "F4":
        return np.abs(x).max(axis=1)
    if function_id == "F5":
        return np.sum(100*(x[:, 1:] - x[:, :-1]**2)**2 + (x[:, :-1]-1)**2, axis=1)
    if function_id == "F6":
        return np.sum(np.floor(x + 0.5)**2, axis=1)
    if function_id == "F7":
        quartic = np.sum(x**4 * np.arange(1, x.shape[1] + 1), axis=1)
        return quartic + noise_rng.random(len(x))
    if function_id == "F8":
        return -np.sum(x * np.sin(np.sqrt(np.abs(x))), axis=1)
    if function_id == "F9":
        return np.sum(x*x - 10*np.cos(2*np.pi*x) + 10, axis=1)
    if function_id == "F10":
        # expm1 is numerically stable near the minimum.
        return (-20*np.expm1(-0.2*np.sqrt(np.mean(x*x, axis=1)))
                - np.e*np.expm1(np.cos(2*np.pi*x).mean(axis=1)-1))
    raise ValueError(f"unknown continuous function {function_id}")


def _sabo(pop, losses, rng):
    signs = np.sign(losses[:, None] - losses[None, :])
    v = rng.integers(1, 3, size=pop.shape)
    delta = signs.sum(axis=1)[:, None] * pop - v * (signs @ pop)
    return pop + rng.random(pop.shape)*delta/len(pop)


def _de(pop, rng):
    n, d = pop.shape
    order = rng.random((n, n))
    np.fill_diagonal(order, np.inf)
    a, b, c = np.argsort(order, axis=1)[:, :3].T
    mutant = pop[a] + 0.5*(pop[b]-pop[c])
    mask = rng.random(pop.shape) < 0.9
    mask[np.arange(n), rng.integers(d, size=n)] = True
    return np.where(mask, mutant, pop)


def minimize(function_id, method, seed, *, dimension=30, population_size=30, iterations=500):
    """Run a single minimization; return observed fitness and actual FE accounting.

    PSO uses global-best personal memories, inertia 0.9 to 0.4, c1=c2=2 and a
    0.2 velocity cap. DE is generational rand/1/bin, F=0.5 and CR=0.9.
    Continuous SABO uses spec Eq. 4. Continuous COA here denotes the spec's
    contraction x + C_f(t)*U*(best-x), with C_f(t)=2*(1-t/(2*T)).
    SABO and COA accept strict improvements. The hybrid switches after 8
    stagnating SABO and 5 COA generations at absolute epsilon 1e-6. Its restart
    replaces the worst half by uniform samples charged to the next generation.
    """
    if method not in METHODS or dimension < 2 or population_size < 4 or iterations < 0:
        raise ValueError("invalid continuous optimizer configuration")
    fn = FUNCTIONS[function_id]
    initial_seed, search_seed, noise_seed = np.random.SeedSequence(seed).spawn(3)
    rng = np.random.default_rng(search_seed)
    noise_rng = np.random.default_rng(noise_seed)
    pop = np.random.default_rng(initial_seed).random((population_size, dimension))
    evaluations = 0

    def evaluate(z):
        nonlocal evaluations
        evaluations += len(z)
        return fitness(function_id, fn.lower + (fn.upper - fn.lower)*z, noise_rng)

    losses = evaluate(pop)
    best_id = int(np.argmin(losses))
    best, elite = float(losses[best_id]), pop[best_id].copy()
    initial_best = best
    if method == "PSO":
        velocity = rng.uniform(-0.1, 0.1, size=pop.shape)
        personal, personal_loss = pop.copy(), losses.copy()
    phase = "SABO" if method == "SABO-COA" else method
    stagnation = restarts = coa_generations = 0
    pending_restart = False
    for t in range(1, iterations + 1):
        prev_best = best
        active = np.ones(population_size, dtype=bool)
        if pending_restart:
            worst = np.argsort(losses, kind="stable")[-(population_size // 2):]
            pop[worst] = rng.random((len(worst), dimension))
            losses[worst] = evaluate(pop[worst])
            active[worst] = False
            pending_restart = False
            restarts += 1

        if phase == "PSO":
            inertia = 0.9 - 0.5*(t-1)/max(iterations-1, 1)
            velocity = (inertia*velocity + 2*rng.random(pop.shape)*(personal-pop)
                        + 2*rng.random(pop.shape)*(elite-pop))
            velocity = np.clip(velocity, -0.2, 0.2)
            raw = pop + velocity
            velocity[(raw < 0) | (raw > 1)] = 0
            pop = np.clip(raw, 0, 1)
            losses = evaluate(pop)
            better = losses < personal_loss
            personal[better], personal_loss[better] = pop[better], losses[better]
        else:
            if phase == "DE":
                proposals = _de(pop, rng)
            elif phase == "SABO":
                proposals = _sabo(pop, losses, rng)
            else:
                coa_generations += 1
                coefficient = 2*(1 - t/(2*iterations))
                proposals = pop + coefficient*rng.random(pop.shape)*(elite-pop)
            proposals = np.clip(proposals[active], 0, 1)
            evaluated = evaluate(proposals)
            accept = evaluated <= losses[active] if phase == "DE" else evaluated < losses[active]
            target = np.flatnonzero(active)[accept]
            pop[target], losses[target] = proposals[accept], evaluated[accept]

        best_id = int(np.argmin(losses))
        if losses[best_id] < best:
            best, elite = float(losses[best_id]), pop[best_id].copy()
        if method == "SABO-COA":
            stagnation = stagnation + 1 if prev_best - best < 1e-6 else 0
            if phase == "SABO" and stagnation >= 8:
                phase, stagnation = "COA", 0
            elif phase == "COA" and stagnation >= 5:
                phase, stagnation, pending_restart = "SABO", 0, True
    if evaluations != population_size * (1 + iterations) or not np.isfinite(best):
        raise RuntimeError("continuous optimization produced invalid FEs or fitness")
    return {"best_fitness": best, "initial_best": initial_best, "objective_evaluations": evaluations,
            "coa_generations": coa_generations, "executed_restarts": restarts}
