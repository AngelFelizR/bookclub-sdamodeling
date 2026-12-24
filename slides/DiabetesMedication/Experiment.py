"""Simulation functions for the diabetes medication example.

Every function is pure: the configuration (patient profiles, grids, seeds)
is defined in the slides and passed in explicitly.
"""

import polars as pl

from DiabetesMedication.DiabetesMedicationModel import DiabetesMedicationModel


def typical_precision(medications, typical_sd, scale=1.0):
    """Precision the agent assumes for one observation of the typical patient."""
    return {drug: scale * typical_sd ** -2 for drug in medications}


def make_scenarios(
    medications,
    possible_means,
    possible_precisions,
):
    """Patient profiles with the true means and precisions rotated.

    The number of replicates equals the number of medications, so the design
    scales with the drug set and across all profiles every medication sees
    every (mean, precision) pair exactly once. The agent keeps the same
    population prior in every profile; the heterogeneity is in the patient.
    """
    n_drugs = len(medications)
    if not (len(possible_means) == len(possible_precisions) == n_drugs):
        raise ValueError(
            "medications, possible_means and possible_precisions "
            "must have the same length"
        )
    scenarios = []
    for rotation in range(n_drugs):
        rotated_means = possible_means[rotation:] + possible_means[:rotation]
        true_means = dict(zip(medications, rotated_means))
        for replicate in range(n_drugs):
            rotated_precision = (
                possible_precisions[replicate:] + possible_precisions[:replicate]
            )
            scenarios.append({
                "model_id": rotation * n_drugs + replicate,
                "rotation": rotation,
                "replicate": replicate,
                "true_means": true_means,
                "true_precision": dict(zip(medications, rotated_precision)),
            })
    return scenarios


def run_experiment(
    scenarios,
    policy_grid,
    prior_means,
    prior_precision,
    assumed_precision,
    n_iterations,
    base_seed,
    prior_weight,
    T,
    precision_config="1x",
):
    """Simulate every policy/theta over the patient profiles."""
    run_rows = []
    for scenario in scenarios:
        true_means = scenario["true_means"]
        best_medication = max(true_means, key=true_means.get)

        for policy_name, (policy_class, theta_values) in policy_grid.items():
            for theta in theta_values:
                for iteration in range(n_iterations):
                    run_seed = (
                        base_seed
                        + scenario["model_id"] * n_iterations
                        + iteration
                    )
                    iteration_model = DiabetesMedicationModel(
                        state_names=["mean", "precision"],
                        S0={
                            "mean": dict(prior_means),
                            "precision": dict(prior_precision),
                        },
                        S_real={
                            "mean": dict(true_means),
                            "precision": dict(scenario["true_precision"]),
                        },
                        assumed_precision=assumed_precision,
                        prior_weight=prior_weight,
                        T=T,
                        seed=run_seed,
                    )

                    policy_kwargs = {"model": iteration_model, "theta": theta}
                    if policy_name == "TS":
                        policy_kwargs["seed"] = run_seed

                    iteration_policy = policy_class(**policy_kwargs)
                    performance = iteration_policy.run_policy(n_iterations=1)
                    iteration_results = iteration_policy.results
                    terminal = iteration_results.filter(
                        pl.col("is_terminal")
                    ).row(0, named=True)
                    decisions = iteration_results.filter(
                        ~pl.col("is_terminal")
                    )

                    estimated_best = max(
                        terminal["mean"],
                        key=terminal["mean"].get,
                    )
                    best_choice_rate = decisions.select(
                        (pl.col("medication") == best_medication)
                        .mean()
                        .alias("best_choice_rate")
                    ).item()
                    n_steps = terminal["t"]
                    selected_best = terminal["medication"] == best_medication

                    run_rows.append({
                        "precision_config": precision_config,
                        "model_id": scenario["model_id"],
                        "rotation": scenario["rotation"],
                        "replicate": scenario["replicate"],
                        "iteration": iteration,
                        "policy": policy_name,
                        "theta": theta,
                        "performance": performance,
                        "n_steps": n_steps,
                        "reward_per_step": performance / n_steps,
                        "selected_best": selected_best,
                        "identified_best": estimated_best == best_medication,
                        "best_choice_rate": best_choice_rate,
                    })

    return pl.DataFrame(run_rows)


def aggregate_results(runs):
    """Average iterations within profiles, then summarize across profiles.

    Collapsing the Monte Carlo iterations first makes each patient profile one
    unit, so the shares and the average steps describe profiles rather than
    iteration noise.
    """
    performance_by_theta = (
        runs
        .group_by(
            ["precision_config", "model_id", "rotation", "replicate", "policy", "theta"]
        )
        .agg([
            pl.col("reward_per_step").mean().alias("performance_per_step"),
            pl.col("n_steps").mean(),
            pl.col("identified_best").mean(),
            pl.col("selected_best").mean(),
            pl.col("best_choice_rate").mean(),
        ])
        .group_by(["precision_config", "policy", "theta"])
        .agg([
            pl.col("performance_per_step").mean().alias("mean_performance"),
            (100 * pl.col("identified_best").mean()).alias("best_identification_pct"),
            pl.col("selected_best").mean().alias("correct_medicine_prop"),
            (100 * pl.col("selected_best").mean()).alias("correct_medicine_pct"),
            (100 * pl.col("best_choice_rate").mean()).alias("best_choice_pct"),
            pl.col("n_steps").mean().alias("avg_iterations"),
        ])
    )
    return performance_by_theta


def summarize_policies(performance_by_theta):
    """Best theta per policy/config.

    Reliability comes first: the best theta maximizes the share of profiles
    that settle on the correct medication, then minimizes the average number
    of steps, and finally maximizes the mean performance.
    """
    ranking_by = ["correct_medicine_prop", "avg_iterations", "mean_performance"]
    ranking_descending = [True, False, True]
    best_theta = (
        performance_by_theta
        .sort(ranking_by, descending=ranking_descending)
        .unique(
            subset=["precision_config", "policy"],
            keep="first",
            maintain_order=True,
        )
        .select(["precision_config", "policy", "theta"])
    )

    policy_summary = (
        performance_by_theta
        .join(best_theta, on=["precision_config", "policy", "theta"])
        .sort(ranking_by, descending=ranking_descending)
    )

    return policy_summary


def check_ucb_invariance(performance_by_theta, tolerance=10.0):
    """UCB's bonus ignores β^W, so its metrics should barely move.

    The posterior mean (and the rotated prior precision) still depend on
    β^W, so exact invariance is not expected; a large change would indicate
    that β^W leaked into UCB.
    """
    max_delta = (
        performance_by_theta
        .filter(pl.col("policy") == "UCB")
        .group_by("theta")
        .agg(
            (
                pl.col("best_identification_pct").max()
                - pl.col("best_identification_pct").min()
            ).alias("delta")
        )["delta"]
        .max()
    )
    assert max_delta < tolerance, (
        f"UCB identification moved {max_delta:.1f} pp with β^W "
        f"(tolerance {tolerance})"
    )
    return max_delta
