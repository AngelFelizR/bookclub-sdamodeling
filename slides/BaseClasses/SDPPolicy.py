from copy import copy
from abc import ABC, abstractmethod
import polars as pl
from . import SDPModel


class SDPPolicy(ABC):
    def __init__(self, model: SDPModel, policy_name: str = ""):
        self.model = model
        self.policy_name = policy_name
        self.results = pl.DataFrame()
        self.performance = None

    @abstractmethod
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
        pass

    def run_policy(self, n_iterations: int = 1):
        """
        Runs the policy over the time horizon [0,T] for a specified number of iterations and return the mean performance.

        Args:
            n_iterations (int): The number of iterations to run the policy. Default is 1.

        Returns:
            None
        """
        result_list = []
        # Note: the random number generator is not reset when calling copy().
        # When calling deepcopy(), it is reset (then all iterations are exactly the same).
        for i in range(n_iterations):
            model_copy = copy(self.model)
            model_copy.episode_counter = i
            model_copy.reset(reset_prng=False)
            state_t_plus_1 = None
            while model_copy.is_finished() is False:
                state_t = model_copy.state
                decision_t = model_copy.build_decision(self.get_decision(state_t, model_copy.t, model_copy.T))

                # Logging
                results_dict = {
                    "N": i,
                    "t": model_copy.t,
                    "C_t sum": model_copy.objective,
                    "is_terminal": False,
                }
                results_dict.update(state_t._asdict())
                results_dict.update(decision_t._asdict())
                result_list.append(results_dict)

                state_t_plus_1 = model_copy.step(decision_t)

            results_dict = {
                "N": i,
                "t": model_copy.t,
                "C_t sum": model_copy.objective,
                "is_terminal": True,
            }
            if state_t_plus_1 is not None:
                results_dict.update(state_t_plus_1._asdict())
                results_dict["medication"] = decision_t.medication
            result_list.append(results_dict)

        # Logging
        self.results = pl.DataFrame(result_list)

        # t_end per iteration
        self.results = self.results.with_columns(
            pl.col("t").max().over("N").alias("t_end")
        )

        # performance of one iteration is the cumulative objective at t_end
        self.performance = (
            self.results
            .filter(pl.col("t") == pl.col("t_end"))
            .select(["N", "C_t sum"])
            .sort("N")
        )

        # For reporting, convert cumulative objective to contribution per time
        self.results = self.results.with_columns(
            pl.col("C_t sum").diff().shift(-1).over("N").alias("C_t")
        )

        n_nulls = self.results["C_t sum"].is_null().sum()
        if n_nulls > 0:
            print(f"Warning! For {n_nulls} rows the performance was null.")

        return self.performance["C_t sum"].mean()
