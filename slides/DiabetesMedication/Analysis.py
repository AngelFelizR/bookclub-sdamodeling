"""Plots for the diabetes medication example.

Every function is pure: the data and configuration are passed in explicitly.
"""

import polars as pl
from plotnine import (
    aes,
    element_blank,
    element_rect,
    element_text,
    expand_limits,
    facet_wrap,
    geom_hline,
    geom_line,
    geom_point,
    geom_text,
    ggplot,
    labs,
    scale_x_discrete,
    scale_y_continuous,
    scale_y_log10,
    theme,
    theme_minimal,
)


def show_code(path):
    """Render a source file as a highlighted, scrollable code block.

    The code lives in a single file: what is shown is exactly what is
    imported and executed by the experiment.
    """
    from pathlib import Path

    from IPython.display import Markdown

    return Markdown(
        f"::: {{.code-slide}}\n```python\n{Path(path).read_text()}\n```\n:::"
    )


def dark_theme(background="#191919"):
    """Theme matching the reveal.js dark presentation background."""
    return theme(
        plot_background=element_rect(fill=background, color=background),
        panel_background=element_rect(fill=background),
        panel_grid_major=element_blank(),
        panel_grid_minor=element_blank(),
        axis_text_x=element_text(color="white"),
        axis_title_x=element_text(color="white"),
        axis_text_y=element_text(color="white"),
        axis_title_y=element_text(color="white"),
        strip_background=element_rect(fill=background),
        strip_text=element_text(color="white"),
        legend_text=element_text(color="white"),
        legend_title=element_text(color="white"),
        legend_key=element_rect(fill=background),
        text=element_text(color="white"),
    )


def blank_y_axis():
    """Hide the y axis when the values are printed on the points."""
    return theme(
        axis_text_y=element_blank(),
        axis_ticks_y=element_blank(),
        axis_title_y=element_blank(),
    )


def behavior_data(performance_by_theta, baseline_config):
    """Long format of the behavior metrics for the baseline belief."""
    return (
        performance_by_theta
        .filter(pl.col("precision_config") == baseline_config)
        .unpivot(
            on=["avg_iterations", "correct_medicine_pct", "best_choice_pct"],
            index=["policy", "theta"],
            variable_name="metric",
            value_name="value",
        )
        .with_columns(
            pl.col("theta").cast(pl.Utf8),
            pl.when(pl.col("metric") == "avg_iterations")
            .then(pl.col("value").round(0).cast(pl.Int64).cast(pl.Utf8))
            .otherwise(pl.col("value").round(1).cast(pl.Utf8))
            .alias("label"),
            (
                pl.col("value")
                + 0.08
                * (
                    pl.col("value").max().over(["metric", "policy"])
                    - pl.col("value").min().over(["metric", "policy"])
                )
            ).alias("label_y"),
        )
    )


def make_behavior_plot(performance_by_theta, baseline_config):
    """Steps, identification and best-choice rate as a function of theta."""
    return (
        ggplot(
            behavior_data(performance_by_theta, baseline_config).to_pandas(),
            aes(x="theta", y="value", color="policy", group="policy"),
        )
        + geom_line()
        + geom_point(size=2)
        + geom_text(
            aes(y="label_y", label="label"),
            va="bottom",
            size=9,
            color="white",
            show_legend=False,
        )
        + expand_limits(y=0)
        + facet_wrap(["metric", "policy"], ncol=3, scales="free_x")
        + scale_y_continuous(expand=(0, 0, 0.35, 0))
        + theme_minimal()
        + dark_theme()
        + blank_y_axis()
        + labs(x="Theta", y=None, color="Policy")
    )


def convergence_data(model, n_obs):
    """Running precision estimate for each medication.

    Steps the model with the same transition used in the policy simulation,
    so the sufficient statistics and the estimator are exactly the ones that
    run inside the policies. The model is copied first so the caller's
    instance is not modified.
    """
    from copy import deepcopy

    model = deepcopy(model)
    medications = list(model.patient_distribution.mean)
    true_precision = dict(model.patient_distribution.precision)

    rows = []
    for drug in medications:
        decision = model.Decision(medication=drug)
        for i in range(n_obs):
            model.step(decision)
            n_drug = model.state.n[drug]
            m2 = model.state.obs_m2[drug]
            k0 = model.prior_weight
            sigma0_sq = 1.0 / model.assumed_precision[drug]
            sigma_hat_sq = (k0 * sigma0_sq + m2) / (k0 + n_drug - 1)
            beta_hat = model.assumed_precision[drug] if sigma_hat_sq <= 0 else 1.0 / sigma_hat_sq
            rows.append({"drug": drug, "n": i + 1, "beta_hat": beta_hat})

    return (
        pl.DataFrame(rows)
        .with_columns(
            pl.col("drug").replace_strict(true_precision).alias("true_precision")
        )
    )


def make_convergence_plot(model, n_obs):
    """Estimated observation precision against the true precision."""
    return (
        ggplot(
            convergence_data(model, n_obs).to_pandas(),
            aes(x="n", color="drug"),
        )
        + geom_line(aes(y="beta_hat"))
        + geom_line(aes(y="true_precision"), linetype="dashed", alpha=0.6)
        + geom_hline(
            yintercept=next(iter(model.assumed_precision.values())),
            linetype="dotted",
            color="grey",
        )
        + scale_y_log10()
        + theme_minimal()
        + dark_theme()
        + labs(
            x="Observations of the medication",
            y=r"Estimated precision $\hat{\beta}^W$",
            color="Medication",
        )
    )


def make_sensitivity_plot(policy_summary, config_order):
    """Identification of the best medication as the belief about β^W changes."""
    return (
        ggplot(
            policy_summary.to_pandas(),
            aes(
                x="precision_config",
                y="best_identification_pct",
                color="policy",
                group="policy",
            ),
        )
        + geom_line()
        + geom_point(size=3)
        + scale_x_discrete(limits=config_order)
        + theme_minimal()
        + dark_theme()
        + labs(
            x="Belief about the observation precision",
            y="Identification of the best medication (%)",
            color="Policy",
        )
    )
