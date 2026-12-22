from math import log

import numpy as np
import polars as pl
from BaseClasses.SDPModel import SDPModel
from BaseClasses.SDPPolicy import SDPPolicy


class UcbPolicy(SDPPolicy):
    def __init__(self, model: SDPModel, theta:float, policy_name: str = "UCB"):
        super().__init__(model, policy_name)
        self.theta = theta

    def get_decision(self, state, t, T):
        """
        Returns the decision made by the policy based on the given state.

        Args:
            state (namedtuple): The current state of the system.
            t (float): The current time step.
            T (float): The end of the time horizon / total number of time steps.

        Returns:
            dict: The decision made by the policy.
        """
        total_n_log = log(max(sum(state.n.values()), 1))

        medication = (pl.DataFrame({
            "medication": state.mean.keys(),
            "mean_value": state.mean.values(),
            "n": [state.n[d] for d in state.mean],
        })
        .with_columns(
            pl.when(pl.col("n") == 0)
            .then(float("inf"))
            .otherwise(
                pl.col("mean_value")
                + self.theta * (pl.lit(total_n_log) / pl.col("n")) ** 0.5
            ).alias("decision_value")
        )
        .sort(["decision_value"], descending=True)
        .head(1)
        .item(0, "medication")
        )

        return {"medication": medication}


class IePolicy(SDPPolicy):
    def __init__(self, model: SDPModel, theta:float, policy_name: str = "IE"):
        super().__init__(model, policy_name)
        self.theta = theta

    def get_decision(self, state, t, T):
        """
        Returns the decision made by the policy based on the given state.

        Args:
            state (namedtuple): The current state of the system.
            t (float): The current time step.
            T (float): The end of the time horizon / total number of time steps.

        Returns:
            dict: The decision made by the policy.
        """
        medication = (pl.DataFrame({
            "medication": state.mean.keys(),
            "mean_value": state.mean.values(),
            "n": [state.n[d] for d in state.mean],
            "precision": state.precision.values(),
        })
        .with_columns((pl.col("precision") ** -0.5).alias("sd"))
        .with_columns(
            pl.when(pl.col("n") == 0)
            .then(float("inf"))
            .otherwise(
                pl.col("mean_value")
                + self.theta * pl.col("sd")
            ).alias("decision_value")
        )
        .sort(["decision_value"], descending=True)
        .head(1)
        .item(0, "medication")
        )

        return {"medication": medication}

class TsPolicy(SDPPolicy):
    def __init__(self, model: SDPModel, theta:float, policy_name: str = "TS", seed: float = 42):
        super().__init__(model, policy_name)
        self.theta = theta
        self.prng = np.random.RandomState(seed)

    def get_decision(self, state, t, T):
        """
        Returns the decision made by the policy based on the given state.

        Args:
            state (namedtuple): The current state of the system.
            t (float): The current time step.
            T (float): The end of the time horizon / total number of time steps.

        Returns:
            dict: The decision made by the policy.
        """
        sampled_values = {
            drug: self.prng.normal(
                loc=mean_value,
                scale= self.theta * state.precision[drug] ** -0.5
            )
            for drug, mean_value in state.mean.items()
        }
        
        medication = max(sampled_values, key=sampled_values.get)

        return {"medication": medication}
